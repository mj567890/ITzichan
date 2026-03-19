"""
首页看板模块
"""
from datetime import datetime, timedelta
from flask import Blueprint, render_template, session, request
from modules.helpers import get_db, login_required, success_response, has_permission

bp = Blueprint('dashboard', __name__)


def _count_low_stock(db):
    """统计低库存耗材数量"""
    try:
        rows = db.execute('''
            SELECT c.id, c.min_stock,
                (SELECT COALESCE(SUM(quantity),0) FROM consumable_in_records WHERE consumable_id=c.id) -
                (SELECT COALESCE(SUM(quantity),0) FROM consumable_out_records WHERE consumable_id=c.id) as stock
            FROM consumables c WHERE c.min_stock > 0
        ''').fetchall()
        return sum(1 for r in rows if r['stock'] <= r['min_stock'])
    except Exception:
        return 0


def _calc_sla_compliance(db):
    """计算SLA达标率"""
    try:
        total = db.execute("SELECT COUNT(*) FROM repair_requests WHERE sla_level IS NOT NULL").fetchone()[0]
        if total == 0:
            return 100.0
        on_time = db.execute("SELECT COUNT(*) FROM repair_requests WHERE sla_status = '按时完成'").fetchone()[0]
        return round(on_time / total * 100, 1)
    except Exception:
        return 100.0


@bp.route('/')
@login_required
def index():
    return render_template('index.html')


@bp.route('/api/dashboard')
@login_required
def api_stats():
    db = get_db()

    total = db.execute('SELECT COUNT(*) FROM assets').fetchone()[0]

    # 各一级分类数量
    cats = db.execute('''
        SELECT pc.name, COUNT(a.id) as cnt
        FROM assets a
        JOIN device_categories cc ON a.category_id = cc.id
        JOIN device_categories pc ON cc.parent_id = pc.id
        GROUP BY pc.id ORDER BY pc.sort_order
    ''').fetchall()
    category_totals = [{'name': r['name'], 'value': r['cnt']} for r in cats]

    # 各部门资产数
    dept_assets = db.execute('''
        SELECT d.name, COUNT(a.id) as cnt
        FROM assets a
        JOIN departments d ON a.department_id = d.id
        GROUP BY d.id ORDER BY cnt DESC LIMIT 10
    ''').fetchall()

    # 状态分布
    status_dist = db.execute('''
        SELECT status as name, COUNT(*) as cnt FROM assets GROUP BY status
    ''').fetchall()

    # 本月各分类报修
    monthly_repairs = db.execute('''
        SELECT pc.name, COUNT(r.id) as cnt
        FROM repair_requests r
        JOIN assets a ON r.asset_id = a.id
        JOIN device_categories cc ON a.category_id = cc.id
        JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE r.created_at >= date('now', 'start of month')
        GROUP BY pc.id
    ''').fetchall()

    # 故障原因
    fault_reasons = db.execute('''
        SELECT damage_reason as name, COUNT(*) as cnt
        FROM repair_records WHERE damage_reason IS NOT NULL AND damage_reason != ''
        GROUP BY damage_reason
    ''').fetchall()

    # 近12个月报修趋势
    repair_trends = []
    for i in range(11, -1, -1):
        d = datetime.now() - timedelta(days=i * 30)
        month_str = d.strftime('%Y-%m')
        cnt = db.execute("""
            SELECT COUNT(*) FROM repair_requests
            WHERE strftime('%%Y-%%m', created_at) = ?
        """, (month_str,)).fetchone()[0]
        repair_trends.append({'month': month_str, 'count': cnt})

    # 预警统计
    today = datetime.now().strftime('%Y-%m-%d')
    d30 = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
    warranty_alerts = db.execute("""
        SELECT COUNT(*) FROM assets
        WHERE warranty_expire_date IS NOT NULL AND warranty_expire_date != ''
        AND warranty_expire_date <= ? AND status != '报废'
    """, (d30,)).fetchone()[0]
    retire_alerts = db.execute("""
        SELECT COUNT(*) FROM assets
        WHERE expected_retire_date IS NOT NULL AND expected_retire_date != ''
        AND expected_retire_date <= ? AND status != '报废'
    """, (d30,)).fetchone()[0]

    return success_response({
        'total_assets': total,
        'category_totals': category_totals,
        'dept_assets': [{'name': r['name'], 'value': r['cnt']} for r in dept_assets],
        'status_distribution': [{'name': r['name'], 'value': r['cnt']} for r in status_dist],
        'monthly_repairs': [{'name': r['name'], 'value': r['cnt']} for r in monthly_repairs],
        'fault_reasons': [{'name': r['name'], 'value': r['cnt']} for r in fault_reasons],
        'repair_trends': repair_trends,
        'warranty_alerts': warranty_alerts,
        'retire_alerts': retire_alerts,
        'low_stock_alerts': _count_low_stock(db),
        'sla_compliance': _calc_sla_compliance(db),
    })


@bp.route('/api/dashboard/todos')
@login_required
def api_todos():
    """当前用户的待办事项"""
    db = get_db()
    user_id = session['user_id']
    perms = session.get('permissions', [])
    todos = []

    # 我的未读通知
    unread = db.execute('SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0',
                        (user_id,)).fetchone()[0]
    if unread > 0:
        todos.append({'type': 'notification', 'title': '未读通知', 'count': unread,
                      'url': '/notifications', 'icon': 'layui-icon-notice'})

    # 待我审批的报修（部门领导）
    if 'approve_dept_repair' in perms:
        cnt = db.execute("SELECT COUNT(*) FROM repair_requests WHERE status = '待部门审批'").fetchone()[0]
        if cnt > 0:
            todos.append({'type': 'repair_dept', 'title': '待部门审批工单', 'count': cnt,
                          'url': '/repair_orders', 'icon': 'layui-icon-engine'})

    # 待信息中心审批的报修
    if 'approve_center_repair' in perms:
        cnt = db.execute("SELECT COUNT(*) FROM repair_requests WHERE status = '待信息中心审批'").fetchone()[0]
        if cnt > 0:
            todos.append({'type': 'repair_center', 'title': '待信息中心审批', 'count': cnt,
                          'url': '/repair_orders', 'icon': 'layui-icon-engine'})

    # 待处理维修
    if 'manage_repairs' in perms:
        cnt = db.execute("SELECT COUNT(*) FROM repair_requests WHERE status = '待维修'").fetchone()[0]
        if cnt > 0:
            todos.append({'type': 'repair_pending', 'title': '待维修工单', 'count': cnt,
                          'url': '/repair_orders', 'icon': 'layui-icon-engine'})

    # 待审批变动申请
    if 'manage_assets' in perms:
        cnt = db.execute("SELECT COUNT(*) FROM change_requests WHERE status = '待审批'").fetchone()[0]
        if cnt > 0:
            todos.append({'type': 'change_request', 'title': '待审批变动申请', 'count': cnt,
                          'url': '/asset_manage', 'icon': 'layui-icon-app'})

    # 进行中的盘点任务
    if 'manage_assets' in perms:
        cnt = db.execute("SELECT COUNT(*) FROM inventory_tasks WHERE status = '进行中'").fetchone()[0]
        if cnt > 0:
            todos.append({'type': 'inventory', 'title': '进行中盘点任务', 'count': cnt,
                          'url': '/inventory', 'icon': 'layui-icon-survey'})

    # 耗材低库存预警
    if 'manage_consumables' in perms:
        cnt = _count_low_stock(db)
        if cnt > 0:
            todos.append({'type': 'low_stock', 'title': '耗材低库存预警', 'count': cnt,
                          'url': '/consumable_manage', 'icon': 'layui-icon-cart-simple'})

    # SLA 超时工单
    if 'view_sla_dashboard' in perms or 'manage_sla' in perms:
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        sla_overdue = db.execute('''
            SELECT COUNT(*) FROM repair_requests
            WHERE status IN ('待维修', '维修中')
              AND ((response_deadline IS NOT NULL AND response_deadline < ? AND responded_at IS NULL)
                   OR (resolve_deadline IS NOT NULL AND resolve_deadline < ?))
        ''', (now_str, now_str)).fetchone()[0]
        if sla_overdue > 0:
            todos.append({'type': 'sla_overdue', 'title': 'SLA超时工单', 'count': sla_overdue,
                          'url': '/sla_dashboard', 'icon': 'layui-icon-timer'})

    return success_response(todos)


# ========== 全局搜索 ==========
@bp.route('/api/search')
@login_required
def api_search():
    keyword = request.args.get('q', '').strip()
    if not keyword or len(keyword) < 1:
        return success_response([])
    db = get_db()
    results = []
    kw = f'%{keyword}%'

    # 搜索资产
    assets = db.execute('''
        SELECT a.id, a.asset_code, a.brand_model, a.status, d.name as dept_name
        FROM assets a LEFT JOIN departments d ON a.department_id = d.id
        WHERE a.asset_code LIKE ? OR a.brand_model LIKE ? OR a.location LIKE ?
              OR a.ip_address LIKE ? OR a.hostname LIKE ? OR a.serial_number LIKE ?
        LIMIT 8
    ''', (kw, kw, kw, kw, kw, kw)).fetchall()
    for a in assets:
        results.append({
            'type': 'asset', 'icon': 'layui-icon-app',
            'title': f'{a["asset_code"]} - {a["brand_model"] or ""}',
            'desc': f'{a["status"]} | {a["dept_name"] or ""}',
            'url': '/asset_manage'
        })

    # 搜索维修工单
    repairs = db.execute('''
        SELECT r.id, r.repair_code, r.fault_description, r.status
        FROM repair_requests r
        WHERE r.repair_code LIKE ? OR r.fault_description LIKE ?
        LIMIT 5
    ''', (kw, kw)).fetchall()
    for r in repairs:
        results.append({
            'type': 'repair', 'icon': 'layui-icon-engine',
            'title': f'{r["repair_code"]}',
            'desc': f'{r["status"]} | {(r["fault_description"] or "")[:30]}',
            'url': '/repair_orders'
        })

    # 搜索用户
    users = db.execute('''
        SELECT u.id, u.username, u.real_name, r.role_name
        FROM users u JOIN roles r ON u.role_id = r.id
        WHERE u.username LIKE ? OR u.real_name LIKE ?
        LIMIT 5
    ''', (kw, kw)).fetchall()
    for u in users:
        results.append({
            'type': 'user', 'icon': 'layui-icon-user',
            'title': f'{u["real_name"]}({u["username"]})',
            'desc': u['role_name'],
            'url': '/user_manage'
        })

    return success_response(results)
