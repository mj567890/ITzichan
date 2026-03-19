"""
耗材管理模块
支持耗材台账、入库、出库、库存预警、出入库记录查询、导出
"""
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, session, send_file
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action)

bp = Blueprint('consumables', __name__)


# ============================================================
# 页面
# ============================================================
@bp.route('/consumable_manage')
@permission_required('manage_consumables')
def page():
    return render_template('consumables.html')


# ============================================================
# 耗材列表（分页 + 搜索 + 库存计算）
# ============================================================
@bp.route('/api/consumables')
@permission_required('manage_consumables')
def api_list():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    keyword = request.args.get('keyword', '').strip()
    category = request.args.get('category', '').strip()

    where = ['1=1']
    params = []

    if keyword:
        where.append('(c.item_code LIKE ? OR c.item_name LIKE ?)')
        params.extend([f'%{keyword}%', f'%{keyword}%'])
    if category:
        where.append('c.category = ?')
        params.append(category)

    where_sql = ' AND '.join(where)

    count = db.execute(f'SELECT COUNT(*) FROM consumables c WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT c.*,
            (SELECT COALESCE(SUM(quantity),0) FROM consumable_in_records WHERE consumable_id=c.id) as total_in,
            (SELECT COALESCE(SUM(quantity),0) FROM consumable_out_records WHERE consumable_id=c.id) as total_out
        FROM consumables c
        WHERE {where_sql}
        ORDER BY c.id DESC
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()

    data = []
    for r in rows:
        item = dict(r)
        stock = item['total_in'] - item['total_out']
        item['stock'] = stock
        item['is_low_stock'] = (stock <= item['min_stock'] and item['min_stock'] > 0)
        data.append(item)

    return table_response(data, count)


# ============================================================
# 新增耗材
# ============================================================
@bp.route('/api/consumables', methods=['POST'])
@permission_required('manage_consumables')
def api_create():
    data = request.get_json()
    item_code = (data.get('item_code') or '').strip()
    item_name = (data.get('item_name') or '').strip()
    if not item_code:
        return error_response('耗材编号不能为空')
    if not item_name:
        return error_response('耗材名称不能为空')

    db = get_db()
    exists = db.execute('SELECT id FROM consumables WHERE item_code = ?', (item_code,)).fetchone()
    if exists:
        return error_response(f'耗材编号 {item_code} 已存在')

    db.execute('''
        INSERT INTO consumables (item_code, item_name, category, specification, unit, min_stock, location, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        item_code, item_name,
        (data.get('category') or '').strip(),
        (data.get('specification') or '').strip(),
        (data.get('unit') or '个').strip(),
        data.get('min_stock', 0) or 0,
        (data.get('location') or '').strip(),
        (data.get('notes') or '').strip()
    ))
    db.commit()
    log_action('新增耗材', f'新增耗材 {item_code} - {item_name}', 'consumable', item_code)
    return success_response(msg='耗材添加成功')


# ============================================================
# 编辑耗材
# ============================================================
@bp.route('/api/consumables/<int:cid>', methods=['PUT'])
@permission_required('manage_consumables')
def api_update(cid):
    data = request.get_json()
    db = get_db()
    old = db.execute('SELECT * FROM consumables WHERE id = ?', (cid,)).fetchone()
    if not old:
        return error_response('耗材不存在')

    item_code = (data.get('item_code') or '').strip()
    item_name = (data.get('item_name') or '').strip()
    if not item_code:
        return error_response('耗材编号不能为空')
    if not item_name:
        return error_response('耗材名称不能为空')

    dup = db.execute('SELECT id FROM consumables WHERE item_code = ? AND id != ?', (item_code, cid)).fetchone()
    if dup:
        return error_response(f'耗材编号 {item_code} 已被其他耗材使用')

    db.execute('''
        UPDATE consumables SET item_code=?, item_name=?, category=?, specification=?,
               unit=?, min_stock=?, location=?, notes=?
        WHERE id=?
    ''', (
        item_code, item_name,
        (data.get('category') or '').strip(),
        (data.get('specification') or '').strip(),
        (data.get('unit') or '个').strip(),
        data.get('min_stock', 0) or 0,
        (data.get('location') or '').strip(),
        (data.get('notes') or '').strip(),
        cid
    ))
    db.commit()
    log_action('编辑耗材', f'编辑耗材 {item_code} - {item_name}', 'consumable', cid)
    return success_response(msg='耗材更新成功')


# ============================================================
# 删除耗材（有出入库记录时不允许删除）
# ============================================================
@bp.route('/api/consumables/<int:cid>', methods=['DELETE'])
@permission_required('manage_consumables')
def api_delete(cid):
    db = get_db()
    item = db.execute('SELECT * FROM consumables WHERE id = ?', (cid,)).fetchone()
    if not item:
        return error_response('耗材不存在')

    in_count = db.execute('SELECT COUNT(*) FROM consumable_in_records WHERE consumable_id = ?', (cid,)).fetchone()[0]
    out_count = db.execute('SELECT COUNT(*) FROM consumable_out_records WHERE consumable_id = ?', (cid,)).fetchone()[0]
    if in_count > 0 or out_count > 0:
        return error_response('该耗材已有出入库记录，无法删除')

    db.execute('DELETE FROM consumables WHERE id = ?', (cid,))
    db.commit()
    log_action('删除耗材', f'删除耗材 {item["item_code"]} - {item["item_name"]}', 'consumable', cid)
    return success_response(msg='耗材已删除')


# ============================================================
# 入库
# ============================================================
@bp.route('/api/consumables/<int:cid>/in', methods=['POST'])
@permission_required('manage_consumables')
def api_stock_in(cid):
    db = get_db()
    item = db.execute('SELECT * FROM consumables WHERE id = ?', (cid,)).fetchone()
    if not item:
        return error_response('耗材不存在')

    data = request.get_json()
    quantity = data.get('quantity', 0)
    try:
        quantity = int(quantity)
    except (ValueError, TypeError):
        return error_response('数量必须为正整数')
    if quantity <= 0:
        return error_response('入库数量必须大于0')

    unit_price = 0
    try:
        unit_price = float(data.get('unit_price') or 0)
    except (ValueError, TypeError):
        unit_price = 0

    supplier_id = data.get('supplier_id') or None
    batch_no = (data.get('batch_no') or '').strip()
    in_date = (data.get('in_date') or datetime.now().strftime('%Y-%m-%d')).strip()
    notes = (data.get('notes') or '').strip()

    db.execute('''
        INSERT INTO consumable_in_records (consumable_id, quantity, unit_price, supplier_id, batch_no, in_date, operator_id, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (cid, quantity, unit_price, supplier_id, batch_no, in_date, session['user_id'], notes))
    db.commit()
    log_action('耗材入库', f'耗材 {item["item_name"]} 入库 {quantity} {item["unit"]}', 'consumable', cid)
    return success_response(msg=f'入库成功，入库数量：{quantity}')


# ============================================================
# 出库（需校验库存是否充足）
# ============================================================
@bp.route('/api/consumables/<int:cid>/out', methods=['POST'])
@permission_required('manage_consumables')
def api_stock_out(cid):
    db = get_db()
    item = db.execute('SELECT * FROM consumables WHERE id = ?', (cid,)).fetchone()
    if not item:
        return error_response('耗材不存在')

    data = request.get_json()
    quantity = data.get('quantity', 0)
    try:
        quantity = int(quantity)
    except (ValueError, TypeError):
        return error_response('数量必须为正整数')
    if quantity <= 0:
        return error_response('出库数量必须大于0')

    # 计算当前库存
    total_in = db.execute('SELECT COALESCE(SUM(quantity),0) FROM consumable_in_records WHERE consumable_id=?',
                          (cid,)).fetchone()[0]
    total_out = db.execute('SELECT COALESCE(SUM(quantity),0) FROM consumable_out_records WHERE consumable_id=?',
                           (cid,)).fetchone()[0]
    current_stock = total_in - total_out
    if current_stock < quantity:
        return error_response(f'库存不足，当前库存 {current_stock}，申请出库 {quantity}')

    recipient_id = data.get('recipient_id') or None
    department_id = data.get('department_id') or None
    purpose = (data.get('purpose') or '').strip()
    out_date = (data.get('out_date') or datetime.now().strftime('%Y-%m-%d')).strip()
    notes = (data.get('notes') or '').strip()

    db.execute('''
        INSERT INTO consumable_out_records (consumable_id, quantity, recipient_id, department_id, purpose, out_date, operator_id, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (cid, quantity, recipient_id, department_id, purpose, out_date, session['user_id'], notes))
    db.commit()
    log_action('耗材出库', f'耗材 {item["item_name"]} 出库 {quantity} {item["unit"]}', 'consumable', cid)
    return success_response(msg=f'出库成功，出库数量：{quantity}')


# ============================================================
# 出入库记录（合并查询，分页）
# ============================================================
@bp.route('/api/consumables/<int:cid>/records')
@permission_required('manage_consumables')
def api_records(cid):
    db = get_db()
    item = db.execute('SELECT * FROM consumables WHERE id = ?', (cid,)).fetchone()
    if not item:
        return error_response('耗材不存在')

    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)

    # UNION 查询入库和出库记录
    count_sql = '''
        SELECT COUNT(*) FROM (
            SELECT id FROM consumable_in_records WHERE consumable_id = ?
            UNION ALL
            SELECT id FROM consumable_out_records WHERE consumable_id = ?
        )
    '''
    count = db.execute(count_sql, (cid, cid)).fetchone()[0]

    rows = db.execute('''
        SELECT '入库' as record_type, ir.id, ir.quantity, ir.unit_price,
               ir.in_date as record_date, ir.notes, ir.batch_no,
               u.real_name as operator_name,
               s.name as supplier_name,
               NULL as recipient_name, NULL as department_name, NULL as purpose
        FROM consumable_in_records ir
        LEFT JOIN users u ON ir.operator_id = u.id
        LEFT JOIN suppliers s ON ir.supplier_id = s.id
        WHERE ir.consumable_id = ?
        UNION ALL
        SELECT '出库' as record_type, orec.id, orec.quantity, NULL as unit_price,
               orec.out_date as record_date, orec.notes, NULL as batch_no,
               u.real_name as operator_name,
               NULL as supplier_name,
               ru.real_name as recipient_name, d.name as department_name, orec.purpose
        FROM consumable_out_records orec
        LEFT JOIN users u ON orec.operator_id = u.id
        LEFT JOIN users ru ON orec.recipient_id = ru.id
        LEFT JOIN departments d ON orec.department_id = d.id
        WHERE orec.consumable_id = ?
        ORDER BY record_date DESC
        LIMIT ? OFFSET ?
    ''', (cid, cid, limit, (page_num - 1) * limit)).fetchall()

    return table_response([dict(r) for r in rows], count)


# ============================================================
# 全部出入库记录（Tab2 使用，支持筛选）
# ============================================================
@bp.route('/api/consumables/records')
@permission_required('manage_consumables')
def api_all_records():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    keyword = request.args.get('keyword', '').strip()
    record_type = request.args.get('type', '').strip()
    date_from = request.args.get('date_from', '').strip()
    date_to = request.args.get('date_to', '').strip()

    # 构建入库子查询
    in_where = ['1=1']
    in_params = []
    if keyword:
        in_where.append('c.item_name LIKE ?')
        in_params.append(f'%{keyword}%')
    if date_from:
        in_where.append('ir.in_date >= ?')
        in_params.append(date_from)
    if date_to:
        in_where.append('ir.in_date <= ?')
        in_params.append(date_to)
    in_where_sql = ' AND '.join(in_where)

    # 构建出库子查询
    out_where = ['1=1']
    out_params = []
    if keyword:
        out_where.append('c.item_name LIKE ?')
        out_params.append(f'%{keyword}%')
    if date_from:
        out_where.append('orec.out_date >= ?')
        out_params.append(date_from)
    if date_to:
        out_where.append('orec.out_date <= ?')
        out_params.append(date_to)
    out_where_sql = ' AND '.join(out_where)

    if record_type == '入库':
        count = db.execute(f'''
            SELECT COUNT(*) FROM consumable_in_records ir
            JOIN consumables c ON ir.consumable_id = c.id
            WHERE {in_where_sql}
        ''', in_params).fetchone()[0]

        rows = db.execute(f'''
            SELECT '入库' as record_type, ir.id, c.item_name, ir.quantity, ir.unit_price,
                   ir.in_date as record_date, ir.notes, ir.batch_no,
                   u.real_name as operator_name,
                   s.name as supplier_name,
                   NULL as recipient_name, NULL as department_name, NULL as purpose
            FROM consumable_in_records ir
            JOIN consumables c ON ir.consumable_id = c.id
            LEFT JOIN users u ON ir.operator_id = u.id
            LEFT JOIN suppliers s ON ir.supplier_id = s.id
            WHERE {in_where_sql}
            ORDER BY ir.in_date DESC
            LIMIT ? OFFSET ?
        ''', in_params + [limit, (page_num - 1) * limit]).fetchall()

    elif record_type == '出库':
        count = db.execute(f'''
            SELECT COUNT(*) FROM consumable_out_records orec
            JOIN consumables c ON orec.consumable_id = c.id
            WHERE {out_where_sql}
        ''', out_params).fetchone()[0]

        rows = db.execute(f'''
            SELECT '出库' as record_type, orec.id, c.item_name, orec.quantity, NULL as unit_price,
                   orec.out_date as record_date, orec.notes, NULL as batch_no,
                   u.real_name as operator_name,
                   NULL as supplier_name,
                   ru.real_name as recipient_name, d.name as department_name, orec.purpose
            FROM consumable_out_records orec
            JOIN consumables c ON orec.consumable_id = c.id
            LEFT JOIN users u ON orec.operator_id = u.id
            LEFT JOIN users ru ON orec.recipient_id = ru.id
            LEFT JOIN departments d ON orec.department_id = d.id
            WHERE {out_where_sql}
            ORDER BY orec.out_date DESC
            LIMIT ? OFFSET ?
        ''', out_params + [limit, (page_num - 1) * limit]).fetchall()

    else:
        # 全部记录
        count_sql = f'''
            SELECT COUNT(*) FROM (
                SELECT ir.id FROM consumable_in_records ir
                JOIN consumables c ON ir.consumable_id = c.id
                WHERE {in_where_sql}
                UNION ALL
                SELECT orec.id FROM consumable_out_records orec
                JOIN consumables c ON orec.consumable_id = c.id
                WHERE {out_where_sql}
            )
        '''
        count = db.execute(count_sql, in_params + out_params).fetchone()[0]

        rows = db.execute(f'''
            SELECT '入库' as record_type, ir.id, c.item_name, ir.quantity, ir.unit_price,
                   ir.in_date as record_date, ir.notes, ir.batch_no,
                   u.real_name as operator_name,
                   s.name as supplier_name,
                   NULL as recipient_name, NULL as department_name, NULL as purpose
            FROM consumable_in_records ir
            JOIN consumables c ON ir.consumable_id = c.id
            LEFT JOIN users u ON ir.operator_id = u.id
            LEFT JOIN suppliers s ON ir.supplier_id = s.id
            WHERE {in_where_sql}
            UNION ALL
            SELECT '出库' as record_type, orec.id, c.item_name, orec.quantity, NULL as unit_price,
                   orec.out_date as record_date, orec.notes, NULL as batch_no,
                   u.real_name as operator_name,
                   NULL as supplier_name,
                   ru.real_name as recipient_name, d.name as department_name, orec.purpose
            FROM consumable_out_records orec
            JOIN consumables c ON orec.consumable_id = c.id
            LEFT JOIN users u ON orec.operator_id = u.id
            LEFT JOIN users ru ON orec.recipient_id = ru.id
            LEFT JOIN departments d ON orec.department_id = d.id
            WHERE {out_where_sql}
            ORDER BY record_date DESC
            LIMIT ? OFFSET ?
        ''', in_params + out_params + [limit, (page_num - 1) * limit]).fetchall()

    return table_response([dict(r) for r in rows], count)


# ============================================================
# 库存预警
# ============================================================
@bp.route('/api/consumables/alerts')
@permission_required('manage_consumables')
def api_alerts():
    db = get_db()
    rows = db.execute('''
        SELECT c.*,
            (SELECT COALESCE(SUM(quantity),0) FROM consumable_in_records WHERE consumable_id=c.id) as total_in,
            (SELECT COALESCE(SUM(quantity),0) FROM consumable_out_records WHERE consumable_id=c.id) as total_out
        FROM consumables c
        WHERE c.min_stock > 0
        ORDER BY c.id
    ''').fetchall()

    alerts = []
    for r in rows:
        item = dict(r)
        stock = item['total_in'] - item['total_out']
        item['stock'] = stock
        if stock <= item['min_stock']:
            item['is_low_stock'] = True
            alerts.append(item)

    return success_response(alerts, msg=f'共 {len(alerts)} 项库存预警')


# ============================================================
# 导出 Excel
# ============================================================
@bp.route('/api/consumables/export')
@permission_required('manage_consumables')
def api_export():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    db = get_db()
    rows = db.execute('''
        SELECT c.*,
            (SELECT COALESCE(SUM(quantity),0) FROM consumable_in_records WHERE consumable_id=c.id) as total_in,
            (SELECT COALESCE(SUM(quantity),0) FROM consumable_out_records WHERE consumable_id=c.id) as total_out
        FROM consumables c
        ORDER BY c.id
    ''').fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = '耗材台账'

    headers = ['耗材编号', '耗材名称', '类别', '规格', '单位', '当前库存', '预警值', '存放位置', '状态', '备注']
    header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font

    red_font = Font(color='FF0000', bold=True)
    for r in rows:
        stock = r['total_in'] - r['total_out']
        row_data = [
            r['item_code'], r['item_name'], r['category'] or '', r['specification'] or '',
            r['unit'] or '', stock, r['min_stock'] or 0, r['location'] or '',
            r['status'] or '', r['notes'] or ''
        ]
        ws.append(row_data)
        # 低库存标红
        if r['min_stock'] and r['min_stock'] > 0 and stock <= r['min_stock']:
            ws.cell(row=ws.max_row, column=6).font = red_font

    # 调整列宽
    for col in ws.columns:
        max_len = 10
        for cell in col:
            try:
                if cell.value:
                    max_len = max(max_len, len(str(cell.value)) + 4)
            except Exception:
                pass
        ws.column_dimensions[col[0].column_letter].width = min(max_len, 40)

    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出耗材台账', '导出耗材台账Excel', 'consumable')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True,
                     download_name=f'耗材台账_{datetime.now().strftime("%Y%m%d%H%M%S")}.xlsx')


# ============================================================
# 获取耗材类别列表（去重，用于前端下拉）
# ============================================================
@bp.route('/api/consumables/categories')
@permission_required('manage_consumables')
def api_categories():
    db = get_db()
    rows = db.execute("SELECT DISTINCT category FROM consumables WHERE category IS NOT NULL AND category != '' ORDER BY category").fetchall()
    return success_response([r['category'] for r in rows])


# ============================================================
# 供应商列表（简单接口，供入库表单下拉使用）
# ============================================================
@bp.route('/api/suppliers/all')
@permission_required('manage_consumables')
def api_suppliers_all():
    db = get_db()
    rows = db.execute("SELECT id, name FROM suppliers WHERE status = '正常' ORDER BY name").fetchall()
    return success_response([dict(r) for r in rows])
