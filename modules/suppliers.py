"""
供应商管理模块
"""
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file
from modules.helpers import (get_db, permission_required, login_required,
                             success_response, error_response, table_response, log_action)

bp = Blueprint('suppliers', __name__)


@bp.route('/supplier_manage')
@permission_required('manage_suppliers')
def page():
    return render_template('suppliers.html')


# ========== 供应商列表（分页+搜索+筛选） ==========
@bp.route('/api/suppliers')
@permission_required('manage_suppliers')
def api_list():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    keyword = request.args.get('keyword', '')
    status = request.args.get('status', '')

    where = ['1=1']
    params = []
    if keyword:
        where.append('name LIKE ?')
        params.append(f'%{keyword}%')
    if status:
        where.append('status = ?')
        params.append(status)
    where_sql = ' AND '.join(where)

    count = db.execute(f'SELECT COUNT(*) FROM suppliers WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT * FROM suppliers
        WHERE {where_sql}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()
    return table_response([dict(r) for r in rows], count)


# ========== 供应商下拉列表（仅正常状态） ==========
@bp.route('/api/suppliers/all')
@permission_required('manage_assets')
def api_all():
    db = get_db()
    rows = db.execute("SELECT id, name FROM suppliers WHERE status='正常' ORDER BY name").fetchall()
    return success_response([dict(r) for r in rows])


# ========== 新增供应商 ==========
@bp.route('/api/suppliers', methods=['POST'])
@permission_required('manage_suppliers')
def api_add():
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return error_response('供应商名称不能为空')

    db = get_db()
    # 检查名称是否重复
    existing = db.execute('SELECT id FROM suppliers WHERE name = ?', (name,)).fetchone()
    if existing:
        return error_response('供应商名称已存在')

    rating = data.get('rating', 0)
    if not isinstance(rating, int) or rating < 0 or rating > 5:
        rating = 0

    db.execute('''
        INSERT INTO suppliers (name, contact_person, contact_phone, contact_email,
                              address, bank_name, bank_account, tax_id,
                              rating, contract_info, notes, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (name,
          data.get('contact_person', ''),
          data.get('contact_phone', ''),
          data.get('contact_email', ''),
          data.get('address', ''),
          data.get('bank_name', ''),
          data.get('bank_account', ''),
          data.get('tax_id', ''),
          rating,
          data.get('contract_info', ''),
          data.get('notes', ''),
          data.get('status', '正常')))
    db.commit()
    new_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    log_action('新增供应商', f'新增供应商 {name}', '供应商', new_id)
    return success_response(msg='供应商添加成功')


# ========== 编辑供应商 ==========
@bp.route('/api/suppliers/<int:sid>', methods=['PUT'])
@permission_required('manage_suppliers')
def api_update(sid):
    data = request.get_json()
    db = get_db()
    supplier = db.execute('SELECT * FROM suppliers WHERE id = ?', (sid,)).fetchone()
    if not supplier:
        return error_response('供应商不存在')

    name = data.get('name', '').strip()
    if not name:
        return error_response('供应商名称不能为空')

    # 检查名称是否与其他供应商重复
    existing = db.execute('SELECT id FROM suppliers WHERE name = ? AND id != ?', (name, sid)).fetchone()
    if existing:
        return error_response('供应商名称已存在')

    rating = data.get('rating', supplier['rating'])
    if not isinstance(rating, int) or rating < 0 or rating > 5:
        rating = supplier['rating']

    db.execute('''
        UPDATE suppliers SET name=?, contact_person=?, contact_phone=?, contact_email=?,
               address=?, bank_name=?, bank_account=?, tax_id=?,
               rating=?, contract_info=?, notes=?, status=?
        WHERE id=?
    ''', (name,
          data.get('contact_person', supplier['contact_person']),
          data.get('contact_phone', supplier['contact_phone']),
          data.get('contact_email', supplier['contact_email']),
          data.get('address', supplier['address']),
          data.get('bank_name', supplier['bank_name']),
          data.get('bank_account', supplier['bank_account']),
          data.get('tax_id', supplier['tax_id']),
          rating,
          data.get('contract_info', supplier['contract_info']),
          data.get('notes', supplier['notes']),
          data.get('status', supplier['status']),
          sid))
    db.commit()
    log_action('编辑供应商', f'编辑供应商 {name}', '供应商', sid)
    return success_response(msg='更新成功')


# ========== 删除供应商 ==========
@bp.route('/api/suppliers/<int:sid>', methods=['DELETE'])
@permission_required('manage_suppliers')
def api_delete(sid):
    db = get_db()
    supplier = db.execute('SELECT name FROM suppliers WHERE id = ?', (sid,)).fetchone()
    if not supplier:
        return error_response('供应商不存在')

    # 检查是否有资产引用该供应商
    asset = db.execute('SELECT id FROM assets WHERE supplier_id = ?', (sid,)).fetchone()
    if asset:
        return error_response('该供应商下有关联资产，无法删除')

    db.execute('DELETE FROM suppliers WHERE id = ?', (sid,))
    db.commit()
    log_action('删除供应商', f'删除供应商 {supplier["name"]}', '供应商', sid)
    return success_response(msg='已删除')


# ========== 供应商导入 ==========
@bp.route('/api/suppliers/import', methods=['POST'])
@permission_required('manage_suppliers')
def api_import():
    if 'file' not in request.files:
        return error_response('请选择文件')
    file = request.files['file']
    if not file.filename.endswith(('.xlsx', '.xls')):
        return error_response('仅支持 Excel 文件')

    try:
        from openpyxl import load_workbook
        wb = load_workbook(file)
        ws = wb.active
        db = get_db()
        ok = 0
        errors = []
        # 列: 供应商名称, 联系人, 联系电话, 联系邮箱, 地址, 开户银行, 银行账号, 税号, 备注
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            if not row[0]:
                continue
            name = str(row[0]).strip()
            # 检查名称是否已存在
            existing = db.execute('SELECT id FROM suppliers WHERE name = ?', (name,)).fetchone()
            if existing:
                errors.append(f'第{idx}行: 供应商"{name}"已存在')
                continue
            try:
                db.execute('''
                    INSERT INTO suppliers (name, contact_person, contact_phone, contact_email,
                                          address, bank_name, bank_account, tax_id, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (name,
                      str(row[1] or '').strip() if len(row) > 1 else '',
                      str(row[2] or '').strip() if len(row) > 2 else '',
                      str(row[3] or '').strip() if len(row) > 3 else '',
                      str(row[4] or '').strip() if len(row) > 4 else '',
                      str(row[5] or '').strip() if len(row) > 5 else '',
                      str(row[6] or '').strip() if len(row) > 6 else '',
                      str(row[7] or '').strip() if len(row) > 7 else '',
                      str(row[8] or '').strip() if len(row) > 8 else ''))
                ok += 1
            except Exception as e:
                errors.append(f'第{idx}行: {e}')
        db.commit()
        log_action('批量导入供应商', f'导入 {ok} 个供应商', '供应商')
        return success_response({'success': ok, 'errors': errors}, f'成功导入 {ok} 个供应商')
    except Exception as e:
        return error_response(f'解析失败: {e}')


# ========== 供应商导出 ==========
@bp.route('/api/suppliers/export')
@permission_required('manage_suppliers')
def api_export():
    from openpyxl import Workbook
    db = get_db()

    # 获取筛选参数（与列表保持一致）
    keyword = request.args.get('keyword', '')
    status = request.args.get('status', '')

    where = ['1=1']
    params = []
    if keyword:
        where.append('name LIKE ?')
        params.append(f'%{keyword}%')
    if status:
        where.append('status = ?')
        params.append(status)
    where_sql = ' AND '.join(where)

    rows = db.execute(f'''
        SELECT * FROM suppliers WHERE {where_sql} ORDER BY created_at DESC
    ''', params).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = '供应商列表'
    ws.append(['供应商名称', '联系人', '联系电话', '联系邮箱', '地址',
               '开户银行', '银行账号', '税号', '评级', '合同信息', '备注', '状态', '创建时间'])
    for r in rows:
        ws.append([r['name'], r['contact_person'] or '', r['contact_phone'] or '',
                   r['contact_email'] or '', r['address'] or '',
                   r['bank_name'] or '', r['bank_account'] or '', r['tax_id'] or '',
                   r['rating'] or 0, r['contract_info'] or '', r['notes'] or '',
                   r['status'] or '', r['created_at'] or ''])
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出供应商', f'导出 {len(rows)} 个供应商', '供应商')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'供应商列表_{datetime.now().strftime("%Y%m%d")}.xlsx')
