"""
维修工单模块
支持多级审批：用户报修 → 部门领导审批 → 信息中心领导审批 → 运维人员处理
运维人员可以直接维修（无需审批）
SLA 时效管理：根据 sla_config 设置响应/解决时限
"""
import os
import uuid
from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, session
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action, allowed_file,
                             get_current_user, get_managed_dept_ids, has_permission,
                             send_notification, send_notification_to_perm, record_timeline)
import config

bp = Blueprint('repairs', __name__)


@bp.route('/repair_orders')
@permission_required('manage_repairs', 'approve_dept_repair', 'approve_center_repair')
def page():
    return render_template('repair_orders.html')


@bp.route('/api/repair_orders')
@permission_required('manage_repairs', 'approve_dept_repair', 'approve_center_repair')
def api_list():
    db = get_db()
    user = get_current_user()
    status = request.args.get('status', '')
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)

    where = ['1=1']
    params = []

    # 部门领导只能看本部门的报修
    user_perms = session.get('permissions', [])
    if 'manage_repairs' not in user_perms and 'approve_center_repair' not in user_perms:
        if 'approve_dept_repair' in user_perms:
            dept_ids = get_managed_dept_ids(user)
            if dept_ids:
                placeholders = ','.join('?' * len(dept_ids))
                where.append(f'a.department_id IN ({placeholders})')
                params.extend(dept_ids)
            else:
                return table_response([], 0)

    if status:
        where.append('r.status = ?')
        params.append(status)
    where_sql = ' AND '.join(where)

    count = db.execute(f'SELECT COUNT(*) FROM repair_requests r JOIN assets a ON r.asset_id = a.id WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT r.*, a.asset_code, a.brand_model,
               pc.name as category1_name, cc.name as category2_name,
               u.real_name as applicant_name, d.name as dept_name,
               da.real_name as dept_approver_name,
               ca.real_name as center_approver_name,
               rec.repair_person, rec.damage_reason, rec.repair_method,
               rec.repair_result as record_result, rec.repair_time, rec.materials_used,
               rec.repair_cost, rec.photo_path as record_photo
        FROM repair_requests r
        JOIN assets a ON r.asset_id = a.id
        JOIN users u ON r.applicant_id = u.id
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        LEFT JOIN users da ON r.dept_approver_id = da.id
        LEFT JOIN users ca ON r.center_approver_id = ca.id
        LEFT JOIN repair_records rec ON rec.repair_request_id = r.id
        WHERE {where_sql}
        ORDER BY r.created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()

    return table_response([dict(r) for r in rows], count)


# ========== 部门领导审批 ==========
@bp.route('/api/repair_orders/<int:oid>/dept_approve', methods=['POST'])
@permission_required('approve_dept_repair')
def api_dept_approve(oid):
    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')
    if req['status'] != '待部门审批':
        return error_response(f'当前状态为"{req["status"]}"，无法进行部门审批')

    db.execute('''UPDATE repair_requests
                  SET status='待信息中心审批', dept_approver_id=?, dept_approved_at=CURRENT_TIMESTAMP
                  WHERE id=?''', (session['user_id'], oid))
    db.commit()
    log_action('部门审批通过', f'工单 {req["repair_code"]} 部门审批通过', 'repair', oid)
    send_notification(req['applicant_id'], '报修单部门审批通过',
                      f'您的报修单 {req["repair_code"]} 已通过部门审批，等待信息中心审批',
                      'info', 'repair', oid)
    send_notification_to_perm('approve_center_repair', '新报修待审批',
                              f'报修单 {req["repair_code"]} 已通过部门审批，请进行信息中心审批',
                              'todo', 'repair', oid)
    return success_response(msg='部门审批通过，已提交信息中心审批')


@bp.route('/api/repair_orders/<int:oid>/dept_reject', methods=['POST'])
@permission_required('approve_dept_repair')
def api_dept_reject(oid):
    data = request.get_json()
    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')
    if req['status'] != '待部门审批':
        return error_response(f'当前状态为"{req["status"]}"，无法驳回')

    db.execute('''UPDATE repair_requests
                  SET status='已驳回', reject_reason=?, dept_approver_id=?, dept_approved_at=CURRENT_TIMESTAMP
                  WHERE id=?''', (data.get('reason', ''), session['user_id'], oid))
    db.commit()
    log_action('部门审批驳回', f'工单 {req["repair_code"]} 部门驳回', 'repair', oid)
    send_notification(req['applicant_id'], '报修单被部门驳回',
                      f'您的报修单 {req["repair_code"]} 已被部门驳回，原因：{data.get("reason", "无")}',
                      'warning', 'repair', oid)
    return success_response(msg='已驳回')


# ========== 信息中心领导审批 ==========
@bp.route('/api/repair_orders/<int:oid>/center_approve', methods=['POST'])
@permission_required('approve_center_repair')
def api_center_approve(oid):
    data = request.get_json() or {}
    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')
    if req['status'] != '待信息中心审批':
        return error_response(f'当前状态为"{req["status"]}"，无法进行信息中心审批')

    now = datetime.now()
    now_str = now.strftime('%Y-%m-%d %H:%M:%S')

    # SLA 时效计算
    sla_level = data.get('sla_level', req.get('sla_level') or '中')
    sla_cfg = db.execute('SELECT * FROM sla_config WHERE level = ? AND is_enabled = 1',
                         (sla_level,)).fetchone()
    response_deadline = None
    resolve_deadline = None
    if sla_cfg:
        response_deadline = (now + timedelta(hours=sla_cfg['response_hours'])).strftime('%Y-%m-%d %H:%M:%S')
        resolve_deadline = (now + timedelta(hours=sla_cfg['resolve_hours'])).strftime('%Y-%m-%d %H:%M:%S')

    db.execute('''UPDATE repair_requests
                  SET status='待维修', center_approver_id=?, center_approved_at=?,
                      sla_level=?, response_deadline=?, resolve_deadline=?, sla_status='正常'
                  WHERE id=?''',
               (session['user_id'], now_str, sla_level, response_deadline, resolve_deadline, oid))
    db.commit()
    log_action('信息中心审批通过', f'工单 {req["repair_code"]} 信息中心审批通过，SLA等级: {sla_level}', 'repair', oid)
    send_notification(req['applicant_id'], '报修单信息中心审批通过',
                      f'您的报修单 {req["repair_code"]} 已通过信息中心审批，等待运维人员处理',
                      'info', 'repair', oid)
    send_notification_to_perm('manage_repairs', '新维修工单待处理',
                              f'报修单 {req["repair_code"]} 已通过全部审批，请安排维修',
                              'todo', 'repair', oid)
    return success_response(msg='信息中心审批通过，等待运维人员处理')


@bp.route('/api/repair_orders/<int:oid>/center_reject', methods=['POST'])
@permission_required('approve_center_repair')
def api_center_reject(oid):
    data = request.get_json()
    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')
    if req['status'] != '待信息中心审批':
        return error_response(f'当前状态为"{req["status"]}"，无法驳回')

    db.execute('''UPDATE repair_requests
                  SET status='已驳回', reject_reason=?, center_approver_id=?, center_approved_at=CURRENT_TIMESTAMP
                  WHERE id=?''', (data.get('reason', ''), session['user_id'], oid))
    db.commit()
    log_action('信息中心审批驳回', f'工单 {req["repair_code"]} 信息中心驳回', 'repair', oid)
    send_notification(req['applicant_id'], '报修单被信息中心驳回',
                      f'您的报修单 {req["repair_code"]} 已被信息中心驳回，原因：{data.get("reason", "无")}',
                      'warning', 'repair', oid)
    return success_response(msg='已驳回')


# ========== 运维人员受理（直接维修或受理待维修工单） ==========
@bp.route('/api/repair_orders/<int:oid>/accept', methods=['POST'])
@permission_required('manage_repairs', 'direct_repair')
def api_accept(oid):
    data = request.get_json()
    assigned_to = data.get('assigned_to', '')
    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')
    user_perms = session.get('permissions', [])
    # direct_repair 权限可以跳过审批直接受理任何待处理工单
    if 'direct_repair' in user_perms:
        if req['status'] not in ('待维修', '待部门审批', '待信息中心审批'):
            return error_response(f'当前状态为"{req["status"]}"，无法受理')
    else:
        # 普通 manage_repairs 只能受理"待维修"状态的工单
        if req['status'] != '待维修':
            return error_response(f'当前状态为"{req["status"]}"，需先完成审批流程')

    # 受理时记录 responded_at 并检查 SLA 响应是否超时
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    sla_status = req.get('sla_status') or '正常'
    if req.get('response_deadline') and now_str > req['response_deadline']:
        sla_status = '响应超时'

    db.execute('''UPDATE repair_requests SET status='维修中', assigned_to=?, processed_at=CURRENT_TIMESTAMP,
                  responded_at=?, sla_status=? WHERE id=?''',
               (assigned_to, now_str, sla_status, oid))
    db.execute("UPDATE assets SET status='维修中' WHERE id=?", (req['asset_id'],))
    db.commit()
    log_action('受理工单', f'工单 {req["repair_code"]} 已受理，分配给 {assigned_to}', 'repair', oid)
    record_timeline(req['asset_id'], '维修', '维修工单受理', f'工单 {req["repair_code"]}，维修人员：{assigned_to}')
    send_notification(req['applicant_id'], '报修单已受理',
                      f'您的报修单 {req["repair_code"]} 已被受理，维修人员：{assigned_to}',
                      'info', 'repair', oid)
    return success_response(msg='工单已受理')


@bp.route('/api/repair_orders/<int:oid>/reject', methods=['POST'])
@permission_required('manage_repairs')
def api_reject(oid):
    data = request.get_json()
    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')
    db.execute("UPDATE repair_requests SET status='已驳回', reject_reason=?, processed_at=CURRENT_TIMESTAMP WHERE id=?",
               (data.get('reason', ''), oid))
    db.commit()
    log_action('驳回工单', f'工单 #{oid} 已驳回', 'repair', oid)
    send_notification(req['applicant_id'], '报修单已驳回',
                      f'您的报修单 {req["repair_code"]} 已被驳回，原因：{data.get("reason", "无")}',
                      'warning', 'repair', oid)
    return success_response(msg='已驳回')


# ========== 填写维修记录 ==========
@bp.route('/api/repair_orders/<int:oid>/record', methods=['POST'])
@permission_required('manage_repairs', 'direct_repair')
def api_record(oid):
    repair_person = request.form.get('repair_person', '')
    damage_reason = request.form.get('damage_reason', '')
    repair_method = request.form.get('repair_method', '')
    repair_result = request.form.get('repair_result', '')
    repair_time = request.form.get('repair_time', '')
    materials_used = request.form.get('materials_used', '')
    repair_cost = request.form.get('repair_cost', 0, type=float)

    photo_path = ''
    if 'photo' in request.files:
        f = request.files['photo']
        if f and f.filename and allowed_file(f.filename):
            ext = f.filename.rsplit('.', 1)[1].lower()
            fname = f"{uuid.uuid4().hex}.{ext}"
            os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
            f.save(os.path.join(config.UPLOAD_FOLDER, fname))
            photo_path = fname

    db = get_db()
    req = db.execute('SELECT * FROM repair_requests WHERE id = ?', (oid,)).fetchone()
    if not req:
        return error_response('工单不存在')

    db.execute('''
        INSERT INTO repair_records (repair_request_id, asset_id, repair_person, damage_reason,
                                    repair_method, repair_result, repair_time, materials_used,
                                    repair_cost, photo_path, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (oid, req['asset_id'], repair_person, damage_reason, repair_method,
          repair_result, repair_time, materials_used, repair_cost, photo_path, session['user_id']))

    db.execute("UPDATE repair_requests SET status='已完成', processed_at=CURRENT_TIMESTAMP WHERE id=?", (oid,))

    # 完成时检查 SLA 解决是否超时
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    sla_status = req.get('sla_status') or '正常'
    if req.get('resolve_deadline') and now_str > req['resolve_deadline']:
        sla_status = '解决超时'
    elif sla_status == '响应超时':
        pass  # 保持响应超时状态
    else:
        sla_status = '按时完成'
    db.execute('UPDATE repair_requests SET sla_status=? WHERE id=?', (sla_status, oid))

    status_map = {'修复完成': '在用', '无法修复-转入闲置': '闲置', '报废': '报废'}
    new_status = status_map.get(repair_result)
    if new_status:
        db.execute('UPDATE assets SET status=? WHERE id=?', (new_status, req['asset_id']))

    db.commit()
    log_action('填写维修记录', f'工单 {req["repair_code"]} 维修完成，结果: {repair_result}', 'repair', oid)
    send_notification(req['applicant_id'], '报修单已完成',
                      f'您的报修单 {req["repair_code"]} 维修已完成，结果：{repair_result}',
                      'success', 'repair', oid)
    return success_response(msg='维修记录提交成功')


# ========== 维修费用统计 ==========
@bp.route('/api/repair_orders/cost_stats')
@permission_required('manage_repairs')
def api_cost_stats():
    db = get_db()
    # 总费用
    total_cost = db.execute('SELECT COALESCE(SUM(repair_cost), 0) FROM repair_records').fetchone()[0]
    # 本年费用
    year_cost = db.execute("""
        SELECT COALESCE(SUM(repair_cost), 0) FROM repair_records
        WHERE strftime('%Y', created_at) = strftime('%Y', 'now')
    """).fetchone()[0]
    # 本月费用
    month_cost = db.execute("""
        SELECT COALESCE(SUM(repair_cost), 0) FROM repair_records
        WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
    """).fetchone()[0]
    # 按部门统计
    by_dept = db.execute('''
        SELECT d.name as dept_name, COUNT(rec.id) as cnt, COALESCE(SUM(rec.repair_cost), 0) as cost
        FROM repair_records rec
        JOIN assets a ON rec.asset_id = a.id
        LEFT JOIN departments d ON a.department_id = d.id
        GROUP BY d.id ORDER BY cost DESC
    ''').fetchall()
    # 按分类统计
    by_cat = db.execute('''
        SELECT pc.name as cat_name, COUNT(rec.id) as cnt, COALESCE(SUM(rec.repair_cost), 0) as cost
        FROM repair_records rec
        JOIN assets a ON rec.asset_id = a.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        GROUP BY pc.id ORDER BY cost DESC
    ''').fetchall()
    # 近12月趋势
    trends = []
    for i in range(11, -1, -1):
        d = datetime.now() - timedelta(days=i * 30)
        month_str = d.strftime('%Y-%m')
        row = db.execute("""
            SELECT COUNT(*) as cnt, COALESCE(SUM(repair_cost), 0) as cost
            FROM repair_records WHERE strftime('%%Y-%%m', created_at) = ?
        """, (month_str,)).fetchone()
        trends.append({'month': month_str, 'count': row['cnt'], 'cost': row['cost']})

    return success_response({
        'total_cost': total_cost,
        'year_cost': year_cost,
        'month_cost': month_cost,
        'by_dept': [{'name': r['dept_name'] or '未知', 'count': r['cnt'], 'cost': r['cost']} for r in by_dept],
        'by_category': [{'name': r['cat_name'] or '未知', 'count': r['cnt'], 'cost': r['cost']} for r in by_cat],
        'trends': trends,
    })


# ========== SLA 配置管理 ==========
@bp.route('/api/sla/config')
@permission_required('manage_sla', 'view_sla_dashboard')
def api_sla_config_list():
    db = get_db()
    rows = db.execute('SELECT * FROM sla_config ORDER BY sort_order, id').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/sla/config', methods=['POST'])
@permission_required('manage_sla')
def api_sla_config_save():
    data = request.get_json()
    level = data.get('level', '').strip()
    if not level:
        return error_response('SLA等级名称不能为空')
    response_hours = data.get('response_hours', 4)
    resolve_hours = data.get('resolve_hours', 24)
    color = data.get('color', '#1890ff')
    sort_order = data.get('sort_order', 0)
    is_enabled = data.get('is_enabled', 1)

    db = get_db()
    existing = db.execute('SELECT id FROM sla_config WHERE level = ?', (level,)).fetchone()
    if existing:
        db.execute('''UPDATE sla_config SET response_hours=?, resolve_hours=?, color=?,
                      sort_order=?, is_enabled=? WHERE id=?''',
                   (response_hours, resolve_hours, color, sort_order, is_enabled, existing['id']))
    else:
        db.execute('''INSERT INTO sla_config (level, response_hours, resolve_hours, color, sort_order, is_enabled)
                      VALUES (?, ?, ?, ?, ?, ?)''',
                   (level, response_hours, resolve_hours, color, sort_order, is_enabled))
    db.commit()
    log_action('SLA配置', f'SLA等级 {level} 已保存', 'sla_config')
    return success_response(msg='SLA配置已保存')


@bp.route('/api/sla/config/<int:sid>', methods=['DELETE'])
@permission_required('manage_sla')
def api_sla_config_delete(sid):
    db = get_db()
    cfg = db.execute('SELECT level FROM sla_config WHERE id = ?', (sid,)).fetchone()
    if not cfg:
        return error_response('SLA配置不存在')
    db.execute('DELETE FROM sla_config WHERE id = ?', (sid,))
    db.commit()
    log_action('删除SLA配置', f'SLA等级 {cfg["level"]} 已删除', 'sla_config', sid)
    return success_response(msg='已删除')


# ========== SLA 仪表板 ==========
@bp.route('/sla_dashboard')
@permission_required('view_sla_dashboard', 'manage_sla')
def sla_dashboard_page():
    return render_template('sla_dashboard.html')


@bp.route('/api/sla/dashboard')
@permission_required('view_sla_dashboard', 'manage_sla')
def api_sla_dashboard():
    db = get_db()
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    # 总体统计
    total = db.execute("SELECT COUNT(*) FROM repair_requests WHERE sla_level IS NOT NULL").fetchone()[0]
    on_time = db.execute("SELECT COUNT(*) FROM repair_requests WHERE sla_status = '按时完成'").fetchone()[0]
    resp_timeout = db.execute("SELECT COUNT(*) FROM repair_requests WHERE sla_status = '响应超时'").fetchone()[0]
    resolve_timeout = db.execute("SELECT COUNT(*) FROM repair_requests WHERE sla_status = '解决超时'").fetchone()[0]

    # 当前活跃工单中即将超时的（24h 内到期）
    upcoming_deadline = (datetime.now() + timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S')
    at_risk = db.execute('''
        SELECT r.*, a.asset_code, a.brand_model, u.real_name as applicant_name
        FROM repair_requests r
        JOIN assets a ON r.asset_id = a.id
        JOIN users u ON r.applicant_id = u.id
        WHERE r.status IN ('待维修', '维修中')
          AND r.sla_status = '正常'
          AND (r.response_deadline <= ? OR r.resolve_deadline <= ?)
        ORDER BY COALESCE(r.response_deadline, r.resolve_deadline) ASC
        LIMIT 20
    ''', (upcoming_deadline, upcoming_deadline)).fetchall()

    # 已超时的活跃工单
    overdue = db.execute('''
        SELECT r.*, a.asset_code, a.brand_model, u.real_name as applicant_name
        FROM repair_requests r
        JOIN assets a ON r.asset_id = a.id
        JOIN users u ON r.applicant_id = u.id
        WHERE r.status IN ('待维修', '维修中')
          AND ((r.response_deadline IS NOT NULL AND r.response_deadline < ? AND r.responded_at IS NULL)
               OR (r.resolve_deadline IS NOT NULL AND r.resolve_deadline < ?))
        ORDER BY r.created_at ASC
        LIMIT 20
    ''', (now_str, now_str)).fetchall()

    # 按SLA等级统计
    by_level = db.execute('''
        SELECT sla_level, COUNT(*) as total,
               SUM(CASE WHEN sla_status = '按时完成' THEN 1 ELSE 0 END) as on_time,
               SUM(CASE WHEN sla_status IN ('响应超时', '解决超时') THEN 1 ELSE 0 END) as timeout
        FROM repair_requests
        WHERE sla_level IS NOT NULL
        GROUP BY sla_level
    ''').fetchall()

    compliance_rate = round(on_time / total * 100, 1) if total > 0 else 100

    return success_response({
        'total': total,
        'on_time': on_time,
        'resp_timeout': resp_timeout,
        'resolve_timeout': resolve_timeout,
        'compliance_rate': compliance_rate,
        'at_risk': [dict(r) for r in at_risk],
        'overdue': [dict(r) for r in overdue],
        'by_level': [dict(r) for r in by_level],
    })
