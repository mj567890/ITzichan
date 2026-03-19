"""
审计日志模块（审计管理员）
"""
import json
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file
from modules.helpers import get_db, permission_required, table_response, success_response, error_response, log_action
import config

bp = Blueprint('audit', __name__)


@bp.route('/audit_log')
@permission_required('view_audit_logs')
def page():
    return render_template('audit_log.html')


@bp.route('/api/audit_logs')
@permission_required('view_audit_logs')
def api_list():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    username = request.args.get('username', '')
    action_type = request.args.get('action_type', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    where = ['1=1']
    params = []
    if username:
        where.append('(al.username LIKE ? OR al.real_name LIKE ?)')
        params.extend([f'%{username}%'] * 2)
    if action_type:
        where.append('al.action_type = ?')
        params.append(action_type)
    if date_from:
        where.append('al.created_at >= ?')
        params.append(date_from)
    if date_to:
        where.append('al.created_at <= ?')
        params.append(date_to + ' 23:59:59')
    where_sql = ' AND '.join(where)

    count = db.execute(f'SELECT COUNT(*) FROM audit_logs al WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT al.* FROM audit_logs al
        WHERE {where_sql}
        ORDER BY al.created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()
    return table_response([dict(r) for r in rows], count)


@bp.route('/api/audit_logs/action_types')
@permission_required('view_audit_logs')
def api_action_types():
    db = get_db()
    rows = db.execute('SELECT DISTINCT action_type FROM audit_logs ORDER BY action_type').fetchall()
    return success_response([r['action_type'] for r in rows])


@bp.route('/api/audit_logs/export')
@permission_required('export_audit_logs')
def api_export():
    from openpyxl import Workbook
    db = get_db()
    username = request.args.get('username', '')
    action_type = request.args.get('action_type', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    where = ['1=1']
    params = []
    if username:
        where.append('(username LIKE ? OR real_name LIKE ?)')
        params.extend([f'%{username}%'] * 2)
    if action_type:
        where.append('action_type = ?')
        params.append(action_type)
    if date_from:
        where.append('created_at >= ?')
        params.append(date_from)
    if date_to:
        where.append('created_at <= ?')
        params.append(date_to + ' 23:59:59')
    where_sql = ' AND '.join(where)

    rows = db.execute(f'SELECT * FROM audit_logs WHERE {where_sql} ORDER BY created_at DESC', params).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = '审计日志'
    ws.append(['ID', '操作人账号', '操作人姓名', '操作类型', '操作内容', '目标类型', '目标ID', 'IP地址', '结果', '操作时间'])
    for r in rows:
        ws.append([r['id'], r['username'], r['real_name'], r['action_type'], r['action_detail'],
                   r['target_type'] or '', r['target_id'] or '', r['ip_address'] or '',
                   r['result'], r['created_at']])

    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出审计日志', f'导出 {len(rows)} 条日志', 'audit_log')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'审计日志_{datetime.now().strftime("%Y%m%d")}.xlsx')


# ========== 变更详情 diff ==========
# 字段中文名映射
FIELD_LABELS = {
    'asset_code': '资产编号', 'category_id': '设备分类', 'brand_model': '品牌型号',
    'location': '所在位置', 'status': '状态', 'user_id': '使用人',
    'department_id': '所属部门', 'purchase_date': '购入日期',
    'warranty_expire_date': '保修到期', 'expected_retire_date': '预计退役',
    'remarks': '备注', 'serial_number': '序列号', 'ip_address': 'IP地址',
    'mac_address': 'MAC地址', 'os_info': '操作系统', 'cpu_info': 'CPU',
    'memory_info': '内存', 'disk_info': '硬盘', 'hostname': '主机名',
    'purchase_price': '购入价格', 'supplier_id': '供应商',
    'useful_life_years': '使用年限', 'residual_rate': '残值率',
    'depreciation_method': '折旧方法', 'depreciation_start_date': '折旧起始日',
    'name': '名称', 'contact_person': '联系人', 'contact_phone': '联系电话',
    'contact_email': '邮箱', 'rating': '评级',
}


@bp.route('/api/audit_logs/<int:log_id>/diff')
@permission_required('view_audit_logs')
def api_diff(log_id):
    """获取单条审计日志的变更详情"""
    db = get_db()
    row = db.execute('SELECT * FROM audit_logs WHERE id = ?', (log_id,)).fetchone()
    if not row:
        return error_response('日志不存在')

    old_value = None
    new_value = None
    try:
        if row['old_value']:
            old_value = json.loads(row['old_value'])
        if row['new_value']:
            new_value = json.loads(row['new_value'])
    except (json.JSONDecodeError, TypeError):
        pass

    if not old_value and not new_value:
        return success_response({'has_diff': False, 'changes': []})

    # 合并所有变更的字段
    all_keys = set()
    if old_value:
        all_keys.update(old_value.keys())
    if new_value:
        all_keys.update(new_value.keys())

    changes = []
    for key in sorted(all_keys):
        old_v = old_value.get(key) if old_value else None
        new_v = new_value.get(key) if new_value else None
        changes.append({
            'field': key,
            'label': FIELD_LABELS.get(key, key),
            'old_value': old_v,
            'new_value': new_v,
        })

    return success_response({
        'has_diff': True,
        'changes': changes,
        'action_type': row['action_type'],
        'action_detail': row['action_detail'],
        'username': row['username'],
        'real_name': row['real_name'],
        'created_at': row['created_at'],
    })
