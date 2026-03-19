"""
资产管理模块（信息化运维人员）
"""
import os
import uuid
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file, session
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action, allowed_file,
                             get_dept_subtree_ids, send_notification, record_timeline,
                             build_change_snapshot)
import config

# CMDB 扩展字段列表
CMDB_FIELDS = [
    'serial_number', 'ip_address', 'mac_address', 'os_info', 'cpu_info',
    'memory_info', 'disk_info', 'hostname', 'purchase_price', 'supplier_id',
    'useful_life_years', 'residual_rate', 'depreciation_method', 'depreciation_start_date'
]
# 用于变更快照对比的所有可编辑字段
TRACKABLE_FIELDS = [
    'asset_code', 'category_id', 'brand_model', 'location', 'status',
    'user_id', 'department_id', 'purchase_date', 'warranty_expire_date',
    'expected_retire_date', 'remarks'
] + CMDB_FIELDS

bp = Blueprint('assets', __name__)


@bp.route('/asset_manage')
@permission_required('manage_assets')
def page():
    return render_template('asset_manage.html')


@bp.route('/api/assets')
@permission_required('manage_assets')
def api_list():
    db = get_db()
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    dept_id = request.args.get('department_id', '')
    cat1_id = request.args.get('category1_id', '')
    cat2_id = request.args.get('category2_id', '')
    status = request.args.get('status', '')
    keyword = request.args.get('keyword', '')

    where = ['1=1']
    params = []

    if dept_id:
        ids = get_dept_subtree_ids(int(dept_id))
        placeholders = ','.join('?' * len(ids))
        where.append(f'a.department_id IN ({placeholders})')
        params.extend(ids)
    if cat2_id:
        where.append('a.category_id = ?')
        params.append(cat2_id)
    elif cat1_id:
        where.append('cc.parent_id = ?')
        params.append(cat1_id)
    if status:
        where.append('a.status = ?')
        params.append(status)
    if keyword:
        where.append('''(a.asset_code LIKE ? OR u.real_name LIKE ? OR a.brand_model LIKE ?
                         OR a.serial_number LIKE ? OR a.ip_address LIKE ? OR a.hostname LIKE ?)''')
        params.extend([f'%{keyword}%'] * 6)

    where_sql = ' AND '.join(where)

    count = db.execute(f'''
        SELECT COUNT(*) FROM assets a
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        WHERE {where_sql}
    ''', params).fetchone()[0]

    rows = db.execute(f'''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as category1_name, cc.name as category2_name,
               s.name as supplier_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        LEFT JOIN suppliers s ON a.supplier_id = s.id
        WHERE {where_sql}
        ORDER BY a.created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [limit, (page - 1) * limit]).fetchall()

    return table_response([dict(r) for r in rows], count)


@bp.route('/api/assets', methods=['POST'])
@permission_required('manage_assets')
def api_add():
    data = request.get_json()
    code = data.get('asset_code', '').strip()
    cat_id = data.get('category_id')
    if not code or not cat_id:
        return error_response('资产编号和设备分类为必填项')

    db = get_db()
    if db.execute('SELECT id FROM assets WHERE asset_code = ?', (code,)).fetchone():
        return error_response('资产编号已存在')

    db.execute('''
        INSERT INTO assets (asset_code, category_id, brand_model, location, status,
                           user_id, department_id, purchase_date,
                           warranty_expire_date, expected_retire_date, remarks,
                           serial_number, ip_address, mac_address, os_info,
                           cpu_info, memory_info, disk_info, hostname,
                           purchase_price, supplier_id, useful_life_years,
                           residual_rate, depreciation_method, depreciation_start_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (code, cat_id, data.get('brand_model', ''), data.get('location', ''),
          data.get('status', '在用'), data.get('user_id') or None,
          data.get('department_id') or None, data.get('purchase_date', ''),
          data.get('warranty_expire_date', ''), data.get('expected_retire_date', ''),
          data.get('remarks', ''),
          data.get('serial_number', ''), data.get('ip_address', ''),
          data.get('mac_address', ''), data.get('os_info', ''),
          data.get('cpu_info', ''), data.get('memory_info', ''),
          data.get('disk_info', ''), data.get('hostname', ''),
          data.get('purchase_price', 0) or 0,
          data.get('supplier_id') or None,
          data.get('useful_life_years') or None,
          data.get('residual_rate', 0.05) or 0.05,
          data.get('depreciation_method', '直线法'),
          data.get('depreciation_start_date', '')))
    db.commit()
    aid = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    log_action('新增资产', f'新增资产 {code}', 'asset', code)
    record_timeline(aid, '入库', '资产入库登记', f'资产编号 {code}')
    return success_response(msg='资产添加成功')


@bp.route('/api/assets/<int:aid>', methods=['PUT'])
@permission_required('manage_assets')
def api_update(aid):
    data = request.get_json()
    db = get_db()
    old = db.execute('SELECT * FROM assets WHERE id = ?', (aid,)).fetchone()
    if not old:
        return error_response('资产不存在')

    # 构建变更快照
    old_snap, new_snap = build_change_snapshot(old, data, TRACKABLE_FIELDS)

    db.execute('''
        UPDATE assets SET asset_code=?, category_id=?, brand_model=?, location=?,
                         status=?, user_id=?, department_id=?, purchase_date=?,
                         warranty_expire_date=?, expected_retire_date=?, remarks=?,
                         serial_number=?, ip_address=?, mac_address=?, os_info=?,
                         cpu_info=?, memory_info=?, disk_info=?, hostname=?,
                         purchase_price=?, supplier_id=?, useful_life_years=?,
                         residual_rate=?, depreciation_method=?, depreciation_start_date=?
        WHERE id=?
    ''', (data.get('asset_code', old['asset_code']),
          data.get('category_id', old['category_id']),
          data.get('brand_model', old['brand_model']),
          data.get('location', old['location']),
          data.get('status', old['status']),
          data.get('user_id') or None,
          data.get('department_id') or None,
          data.get('purchase_date', old['purchase_date']),
          data.get('warranty_expire_date', old.get('warranty_expire_date', '')),
          data.get('expected_retire_date', old.get('expected_retire_date', '')),
          data.get('remarks', old['remarks']),
          data.get('serial_number', old.get('serial_number', '')),
          data.get('ip_address', old.get('ip_address', '')),
          data.get('mac_address', old.get('mac_address', '')),
          data.get('os_info', old.get('os_info', '')),
          data.get('cpu_info', old.get('cpu_info', '')),
          data.get('memory_info', old.get('memory_info', '')),
          data.get('disk_info', old.get('disk_info', '')),
          data.get('hostname', old.get('hostname', '')),
          data.get('purchase_price', old.get('purchase_price', 0)) or 0,
          data.get('supplier_id') or old.get('supplier_id') or None,
          data.get('useful_life_years') or old.get('useful_life_years') or None,
          data.get('residual_rate', old.get('residual_rate', 0.05)) or 0.05,
          data.get('depreciation_method', old.get('depreciation_method', '直线法')),
          data.get('depreciation_start_date', old.get('depreciation_start_date', '')),
          aid))
    db.commit()
    # 记录变更的时间线
    changes = []
    if data.get('status') and data.get('status') != old['status']:
        changes.append(f'状态: {old["status"]} → {data["status"]}')
    if data.get('user_id') and str(data.get('user_id')) != str(old.get('user_id', '')):
        changes.append('使用人变更')
    if data.get('department_id') and str(data.get('department_id')) != str(old.get('department_id', '')):
        changes.append('部门变更')
    if data.get('location') and data.get('location') != (old.get('location') or ''):
        changes.append(f'位置变更为 {data["location"]}')
    log_action('编辑资产', f'编辑资产 {old["asset_code"]}', 'asset', aid,
               old_value=old_snap if old_snap else None,
               new_value=new_snap if new_snap else None)
    if changes:
        record_timeline(aid, '编辑', '资产信息变更', '；'.join(changes))
    return success_response(msg='更新成功')


@bp.route('/api/assets/<int:aid>', methods=['DELETE'])
@permission_required('manage_assets')
def api_delete(aid):
    db = get_db()
    asset = db.execute('SELECT asset_code FROM assets WHERE id = ?', (aid,)).fetchone()
    if not asset:
        return error_response('资产不存在')
    db.execute('DELETE FROM assets WHERE id = ?', (aid,))
    db.commit()
    log_action('删除资产', f'删除资产 {asset["asset_code"]}', 'asset', aid)
    return success_response(msg='已删除')


# ========== 批量操作 ==========
@bp.route('/api/assets/batch_status', methods=['POST'])
@permission_required('manage_assets')
def api_batch_status():
    data = request.get_json()
    ids = data.get('ids', [])
    new_status = data.get('status', '')
    if not ids or not new_status:
        return error_response('请选择资产并指定目标状态')
    if new_status not in ('在用', '闲置', '维修中', '报废'):
        return error_response('无效的状态值')
    db = get_db()
    placeholders = ','.join('?' * len(ids))
    assets = db.execute(f'SELECT id, asset_code, status FROM assets WHERE id IN ({placeholders})', ids).fetchall()
    count = 0
    for a in assets:
        if a['status'] != new_status:
            db.execute('UPDATE assets SET status=? WHERE id=?', (new_status, a['id']))
            record_timeline(a['id'], '状态变更', f'批量状态变更为{new_status}',
                            f'原状态: {a["status"]} → {new_status}')
            count += 1
    db.commit()
    log_action('批量状态变更', f'批量将 {count} 个资产状态变更为 {new_status}', 'asset')
    return success_response(msg=f'已成功变更 {count} 个资产的状态')


@bp.route('/api/assets/batch_transfer', methods=['POST'])
@permission_required('manage_assets')
def api_batch_transfer():
    data = request.get_json()
    ids = data.get('ids', [])
    dept_id = data.get('department_id')
    user_id = data.get('user_id')
    location = data.get('location', '')
    if not ids:
        return error_response('请选择资产')
    if not dept_id and not user_id and not location:
        return error_response('请指定调拨目标（部门/使用人/位置）')
    db = get_db()
    placeholders = ','.join('?' * len(ids))
    assets = db.execute(f'SELECT id, asset_code FROM assets WHERE id IN ({placeholders})', ids).fetchall()
    updates = []
    params_list = []
    if dept_id:
        updates.append('department_id=?')
        params_list.append(dept_id)
    if user_id:
        updates.append('user_id=?')
        params_list.append(user_id)
    if location:
        updates.append('location=?')
        params_list.append(location)
    set_sql = ', '.join(updates)
    for a in assets:
        db.execute(f'UPDATE assets SET {set_sql} WHERE id=?', params_list + [a['id']])
        detail_parts = []
        if dept_id:
            detail_parts.append(f'部门→{dept_id}')
        if user_id:
            detail_parts.append(f'使用人→{user_id}')
        if location:
            detail_parts.append(f'位置→{location}')
        record_timeline(a['id'], '调拨', '批量调拨', '；'.join(detail_parts))
    db.commit()
    log_action('批量调拨', f'批量调拨 {len(assets)} 个资产', 'asset')
    return success_response(msg=f'已成功调拨 {len(assets)} 个资产')


@bp.route('/api/assets/batch_delete', methods=['POST'])
@permission_required('manage_assets')
def api_batch_delete():
    data = request.get_json()
    ids = data.get('ids', [])
    if not ids:
        return error_response('请选择资产')
    db = get_db()
    placeholders = ','.join('?' * len(ids))
    assets = db.execute(f'SELECT id, asset_code FROM assets WHERE id IN ({placeholders})', ids).fetchall()
    codes = [a['asset_code'] for a in assets]
    db.execute(f'DELETE FROM assets WHERE id IN ({placeholders})', ids)
    db.commit()
    log_action('批量删除', f'批量删除 {len(codes)} 个资产: {", ".join(codes[:5])}', 'asset')
    return success_response(msg=f'已删除 {len(codes)} 个资产')


@bp.route('/api/assets/import', methods=['POST'])
@permission_required('import_assets')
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
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            if not row[0]:
                continue
            code = str(row[0]).strip()
            if db.execute('SELECT id FROM assets WHERE asset_code = ?', (code,)).fetchone():
                errors.append(f'第{idx}行: {code} 已存在')
                continue
            cat_id = None
            if row[1] and row[2]:
                cat = db.execute('''
                    SELECT cc.id FROM device_categories cc
                    JOIN device_categories pc ON cc.parent_id = pc.id
                    WHERE pc.name = ? AND cc.name = ?
                ''', (str(row[1]).strip(), str(row[2]).strip())).fetchone()
                if cat:
                    cat_id = cat['id']
            if not cat_id:
                errors.append(f'第{idx}行: 分类未找到')
                continue
            user_id = None
            if row[6]:
                u = db.execute('SELECT id FROM users WHERE real_name = ?', (str(row[6]).strip(),)).fetchone()
                if u:
                    user_id = u['id']
            dept_id = None
            if row[7]:
                d = db.execute('SELECT id FROM departments WHERE name = ?', (str(row[7]).strip(),)).fetchone()
                if d:
                    dept_id = d['id']
            try:
                # 安全读取扩展列 (col index 10~17: serial_number, ip_address, mac_address, hostname, purchase_price, os_info, cpu_info, memory_info)
                def cell(i):
                    return str(row[i]).strip() if len(row) > i and row[i] else ''
                supplier_id = None
                supplier_name = cell(18)
                if supplier_name:
                    sup = db.execute('SELECT id FROM suppliers WHERE name = ?', (supplier_name,)).fetchone()
                    if sup:
                        supplier_id = sup['id']
                db.execute('''
                    INSERT INTO assets (asset_code, category_id, brand_model, location, status,
                                       user_id, department_id, purchase_date, remarks,
                                       serial_number, ip_address, mac_address, hostname,
                                       purchase_price, os_info, cpu_info, memory_info,
                                       disk_info, supplier_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (code, cat_id, str(row[3] or '').strip(), str(row[4] or '').strip(),
                      str(row[5] or '在用').strip(), user_id, dept_id,
                      str(row[8] or '').strip(), str(row[9] or '').strip(),
                      cell(10), cell(11), cell(12), cell(13),
                      float(cell(14) or 0), cell(15), cell(16), cell(17),
                      cell(19), supplier_id))
                ok += 1
            except Exception as e:
                errors.append(f'第{idx}行: {e}')
        db.commit()
        log_action('批量导入', f'导入 {ok} 条资产', 'asset')
        return success_response({'success': ok, 'errors': errors}, f'成功导入 {ok} 条')
    except Exception as e:
        return error_response(f'解析失败: {e}')


@bp.route('/api/assets/export')
@permission_required('export_assets')
def api_export():
    from openpyxl import Workbook
    db = get_db()
    rows = db.execute('''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as cat1, cc.name as cat2, s.name as supplier_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        LEFT JOIN suppliers s ON a.supplier_id = s.id
        ORDER BY a.asset_code
    ''').fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = '资产列表'
    ws.append(['资产编号', '一级分类', '二级分类', '品牌型号', '所在位置',
               '状态', '使用人', '所属部门', '购入日期', '备注',
               '序列号', 'IP地址', 'MAC地址', '主机名', '购入价格',
               '操作系统', 'CPU', '内存', '硬盘', '供应商'])
    for r in rows:
        ws.append([r['asset_code'], r['cat1'] or '', r['cat2'] or '', r['brand_model'],
                   r['location'], r['status'], r['user_name'] or '', r['dept_name'] or '',
                   r['purchase_date'], r['remarks'],
                   r['serial_number'] or '', r['ip_address'] or '', r['mac_address'] or '',
                   r['hostname'] or '', r['purchase_price'] or 0,
                   r['os_info'] or '', r['cpu_info'] or '', r['memory_info'] or '',
                   r['disk_info'] or '', r['supplier_name'] or ''])
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出资产', f'导出 {len(rows)} 条资产', 'asset')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'资产列表_{datetime.now().strftime("%Y%m%d")}.xlsx')


@bp.route('/api/assets/export_pdf')
@permission_required('export_assets')
def api_export_pdf():
    from fpdf import FPDF
    db = get_db()

    # 获取筛选参数
    dept_id = request.args.get('department_id', '')
    status = request.args.get('status', '')

    where = ['1=1']
    params = []
    if dept_id:
        ids = get_dept_subtree_ids(int(dept_id))
        placeholders = ','.join('?' * len(ids))
        where.append(f'a.department_id IN ({placeholders})')
        params.extend(ids)
    if status:
        where.append('a.status = ?')
        params.append(status)
    where_sql = ' AND '.join(where)

    rows = db.execute(f'''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as cat1, cc.name as cat2
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE {where_sql}
        ORDER BY a.asset_code
    ''', params).fetchall()

    pdf = FPDF(orientation='L', format='A4')
    pdf.add_page()
    # 使用内置字体的方式处理中文 - 用 simhei 字体
    font_path = os.path.join(os.path.dirname(__file__), '..', 'static', 'fonts', 'simhei.ttf')
    if os.path.exists(font_path):
        pdf.add_font('simhei', '', font_path, uni=True)
        pdf.set_font('simhei', size=14)
    else:
        pdf.add_font('noto', '', os.path.join(os.path.dirname(__file__), '..', 'static', 'fonts', 'NotoSansSC-Regular.ttf'), uni=True)
        pdf.set_font('noto', size=14)

    pdf.cell(0, 12, 'IT资产清单', ln=True, align='C')
    pdf.set_font_size(8)
    pdf.cell(0, 6, f'导出时间: {datetime.now().strftime("%Y-%m-%d %H:%M")}  共 {len(rows)} 条', ln=True, align='R')
    pdf.ln(4)

    # 表头
    col_widths = [30, 25, 25, 40, 35, 15, 25, 30, 25, 30]
    headers = ['资产编号', '一级分类', '二级分类', '品牌型号', '位置', '状态', '使用人', '部门', '购入日期', '备注']
    pdf.set_font_size(7)
    pdf.set_fill_color(240, 240, 240)
    for i, h in enumerate(headers):
        pdf.cell(col_widths[i], 7, h, 1, 0, 'C', True)
    pdf.ln()

    pdf.set_font_size(6.5)
    for r in rows:
        vals = [r['asset_code'] or '', r['cat1'] or '', r['cat2'] or '', r['brand_model'] or '',
                r['location'] or '', r['status'] or '', r['user_name'] or '', r['dept_name'] or '',
                r['purchase_date'] or '', (r['remarks'] or '')[:15]]
        for i, v in enumerate(vals):
            pdf.cell(col_widths[i], 6, str(v)[:18], 1, 0, 'C')
        pdf.ln()

    out = BytesIO()
    pdf.output(out)
    out.seek(0)
    log_action('PDF导出', f'PDF导出 {len(rows)} 条资产', 'asset')
    return send_file(out, mimetype='application/pdf',
                     as_attachment=True, download_name=f'资产清单_{datetime.now().strftime("%Y%m%d")}.pdf')


# ========== 变动审批 ==========
@bp.route('/api/change_requests')
@permission_required('manage_assets')
def api_change_requests():
    db = get_db()
    status = request.args.get('status', '')
    sql = '''SELECT cr.*, a.asset_code, a.brand_model, u.real_name as applicant_name,
                    d.name as dept_name, ru.real_name as receiver_real_name,
                    nd.name as new_dept_name
             FROM change_requests cr
             JOIN assets a ON cr.asset_id = a.id
             JOIN users u ON cr.applicant_id = u.id
             LEFT JOIN departments d ON a.department_id = d.id
             LEFT JOIN users ru ON cr.receiver_id = ru.id
             LEFT JOIN departments nd ON cr.new_department_id = nd.id'''
    params = []
    if status:
        sql += ' WHERE cr.status = ?'
        params.append(status)
    sql += ' ORDER BY cr.created_at DESC'
    return table_response([dict(r) for r in db.execute(sql, params).fetchall()])


@bp.route('/api/change_requests/<int:rid>/approve', methods=['POST'])
@permission_required('manage_assets')
def api_approve_change(rid):
    db = get_db()
    req = db.execute('SELECT * FROM change_requests WHERE id = ?', (rid,)).fetchone()
    if not req:
        return error_response('申请不存在')
    db.execute("UPDATE change_requests SET status='已通过', processed_at=CURRENT_TIMESTAMP WHERE id=?", (rid,))
    if req['change_type'] == '报废':
        db.execute("UPDATE assets SET status='报废' WHERE id=?", (req['asset_id'],))
    elif req['change_type'] == '归还':
        db.execute("UPDATE assets SET user_id=NULL, status='闲置' WHERE id=?", (req['asset_id'],))
    elif req['change_type'] == '转移':
        updates = {}
        if req['receiver_id']:
            updates['user_id'] = req['receiver_id']
        if req['new_department_id']:
            updates['department_id'] = req['new_department_id']
        if req['new_location']:
            updates['location'] = req['new_location']
        if updates:
            set_clause = ', '.join(f'{k}=?' for k in updates)
            db.execute(f'UPDATE assets SET {set_clause} WHERE id=?',
                       list(updates.values()) + [req['asset_id']])
    db.commit()
    log_action('审批通过', f'变动申请 #{rid} 通过', 'change_request', rid)
    record_timeline(req['asset_id'], req['change_type'], f'资产{req["change_type"]}审批通过',
                    f'变动申请 #{rid} 已通过')
    send_notification(req['applicant_id'], '变动申请已通过',
                      f'您的资产{req["change_type"]}申请已通过',
                      'success', 'change_request', rid)
    return success_response(msg='已通过')


@bp.route('/api/assets/<int:aid>/timeline')
@permission_required('manage_assets')
def api_timeline(aid):
    db = get_db()
    rows = db.execute('''
        SELECT t.*, u.real_name as operator_name
        FROM asset_timeline t
        LEFT JOIN users u ON t.operator_id = u.id
        WHERE t.asset_id = ?
        ORDER BY t.created_at DESC
    ''', (aid,)).fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/change_requests/<int:rid>/reject', methods=['POST'])
@permission_required('manage_assets')
def api_reject_change(rid):
    data = request.get_json()
    db = get_db()
    req = db.execute('SELECT * FROM change_requests WHERE id = ?', (rid,)).fetchone()
    db.execute("UPDATE change_requests SET status='已驳回', reject_reason=?, processed_at=CURRENT_TIMESTAMP WHERE id=?",
               (data.get('reason', ''), rid))
    db.commit()
    log_action('审批驳回', f'变动申请 #{rid} 驳回', 'change_request', rid)
    if req:
        send_notification(req['applicant_id'], '变动申请已驳回',
                          f'您的资产{req["change_type"]}申请已被驳回，原因：{data.get("reason", "无")}',
                          'warning', 'change_request', rid)
    return success_response(msg='已驳回')


# ========== 资产详情（含供应商） ==========
@bp.route('/api/assets/<int:aid>')
@permission_required('manage_assets')
def api_detail(aid):
    db = get_db()
    row = db.execute('''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as category1_name, cc.name as category2_name,
               s.name as supplier_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        LEFT JOIN suppliers s ON a.supplier_id = s.id
        WHERE a.id = ?
    ''', (aid,)).fetchone()
    if not row:
        return error_response('资产不存在')
    return success_response(dict(row))


# ========== EAV 扩展属性 ==========
@bp.route('/api/assets/<int:aid>/ext_attrs')
@permission_required('manage_assets')
def api_ext_attrs(aid):
    """获取资产的扩展属性"""
    db = get_db()
    asset = db.execute('SELECT id, category_id FROM assets WHERE id = ?', (aid,)).fetchone()
    if not asset:
        return error_response('资产不存在')
    # 获取该分类下的属性模板
    templates = db.execute('''
        SELECT * FROM category_attr_templates WHERE category_id = ?
        ORDER BY sort_order, id
    ''', (asset['category_id'],)).fetchall()
    # 获取已有的属性值
    values = db.execute('''
        SELECT * FROM asset_ext_attrs WHERE asset_id = ?
    ''', (aid,)).fetchall()
    val_map = {v['attr_name']: v['attr_value'] for v in values}
    result = []
    for t in templates:
        result.append({
            'template_id': t['id'],
            'attr_name': t['attr_name'],
            'attr_label': t['attr_label'],
            'attr_type': t['attr_type'],
            'is_required': t['is_required'],
            'options': t['options'],
            'value': val_map.get(t['attr_name'], '')
        })
    return success_response(result)


@bp.route('/api/assets/<int:aid>/ext_attrs', methods=['POST'])
@permission_required('manage_assets')
def api_save_ext_attrs(aid):
    """保存资产的扩展属性"""
    data = request.get_json()
    attrs = data.get('attrs', [])
    db = get_db()
    asset = db.execute('SELECT id FROM assets WHERE id = ?', (aid,)).fetchone()
    if not asset:
        return error_response('资产不存在')
    for attr in attrs:
        name = attr.get('attr_name', '').strip()
        value = attr.get('value', '').strip()
        if not name:
            continue
        existing = db.execute(
            'SELECT id FROM asset_ext_attrs WHERE asset_id = ? AND attr_name = ?',
            (aid, name)).fetchone()
        if existing:
            db.execute('UPDATE asset_ext_attrs SET attr_value = ? WHERE id = ?',
                       (value, existing['id']))
        else:
            db.execute('''INSERT INTO asset_ext_attrs (asset_id, attr_name, attr_value)
                          VALUES (?, ?, ?)''', (aid, name, value))
    db.commit()
    log_action('编辑扩展属性', f'资产 #{aid} 扩展属性已更新', 'asset', aid)
    return success_response(msg='扩展属性已保存')


# ========== 分类属性模板管理 ==========
@bp.route('/api/category_attr_templates/<int:cat_id>')
@permission_required('manage_assets')
def api_get_attr_templates(cat_id):
    db = get_db()
    rows = db.execute('''
        SELECT * FROM category_attr_templates WHERE category_id = ?
        ORDER BY sort_order, id
    ''', (cat_id,)).fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/category_attr_templates/<int:cat_id>', methods=['POST'])
@permission_required('manage_assets')
def api_save_attr_templates(cat_id):
    """批量保存分类属性模板（全量替换）"""
    data = request.get_json()
    templates = data.get('templates', [])
    db = get_db()
    db.execute('DELETE FROM category_attr_templates WHERE category_id = ?', (cat_id,))
    for i, t in enumerate(templates):
        db.execute('''
            INSERT INTO category_attr_templates
                (category_id, attr_name, attr_label, attr_type, is_required, options, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (cat_id, t.get('attr_name', ''), t.get('attr_label', ''),
              t.get('attr_type', 'text'), t.get('is_required', 0),
              t.get('options', ''), i))
    db.commit()
    log_action('更新属性模板', f'分类 #{cat_id} 属性模板已更新', 'category', cat_id)
    return success_response(msg='属性模板已保存')
