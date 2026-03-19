"""
资产预警模块
监测资产保修到期和预计淘汰，定期检查并发送告警通知
"""
from datetime import datetime, timedelta
from flask import Blueprint, request, session
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action,
                             send_notification, send_notification_to_perm)

bp = Blueprint('alerts', __name__)


@bp.route('/api/alerts/expiring')
@permission_required('manage_assets')
def api_expiring():
    """查询即将到期/已过期的资产"""
    db = get_db()
    alert_type = request.args.get('type', '')  # warranty / retire / all
    days = request.args.get('days', 30, type=int)
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)

    today = datetime.now().strftime('%Y-%m-%d')
    future = (datetime.now() + timedelta(days=days)).strftime('%Y-%m-%d')

    where = ["a.status NOT IN ('报废')"]
    params = []

    if alert_type == 'warranty':
        where.append("a.warranty_expire_date IS NOT NULL AND a.warranty_expire_date != '' AND a.warranty_expire_date <= ?")
        params.append(future)
    elif alert_type == 'retire':
        where.append("a.expected_retire_date IS NOT NULL AND a.expected_retire_date != '' AND a.expected_retire_date <= ?")
        params.append(future)
    else:
        where.append("""(
            (a.warranty_expire_date IS NOT NULL AND a.warranty_expire_date != '' AND a.warranty_expire_date <= ?)
            OR
            (a.expected_retire_date IS NOT NULL AND a.expected_retire_date != '' AND a.expected_retire_date <= ?)
        )""")
        params.extend([future, future])

    where_sql = ' AND '.join(where)
    count = db.execute(f'SELECT COUNT(*) FROM assets a WHERE {where_sql}', params).fetchone()[0]

    rows = db.execute(f'''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as category1_name, cc.name as category2_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE {where_sql}
        ORDER BY
            CASE
                WHEN a.warranty_expire_date <= '{today}' THEN 0
                WHEN a.expected_retire_date <= '{today}' THEN 0
                ELSE 1
            END,
            COALESCE(a.warranty_expire_date, a.expected_retire_date)
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()

    result = []
    for r in rows:
        item = dict(r)
        alerts = []
        if r['warranty_expire_date']:
            if r['warranty_expire_date'] <= today:
                alerts.append({'type': 'warranty', 'level': 'danger', 'msg': '保修已过期'})
            elif r['warranty_expire_date'] <= future:
                alerts.append({'type': 'warranty', 'level': 'warning', 'msg': f'保修将于 {r["warranty_expire_date"]} 到期'})
        if r['expected_retire_date']:
            if r['expected_retire_date'] <= today:
                alerts.append({'type': 'retire', 'level': 'danger', 'msg': '已到淘汰日期'})
            elif r['expected_retire_date'] <= future:
                alerts.append({'type': 'retire', 'level': 'warning', 'msg': f'预计 {r["expected_retire_date"]} 淘汰'})
        item['alerts'] = alerts
        result.append(item)

    return table_response(result, count)


@bp.route('/api/alerts/summary')
@permission_required('manage_assets')
def api_summary():
    """预警概览统计"""
    db = get_db()
    today = datetime.now().strftime('%Y-%m-%d')
    d30 = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
    d90 = (datetime.now() + timedelta(days=90)).strftime('%Y-%m-%d')

    warranty_expired = db.execute("""
        SELECT COUNT(*) FROM assets
        WHERE warranty_expire_date IS NOT NULL AND warranty_expire_date != ''
        AND warranty_expire_date <= ? AND status != '报废'
    """, (today,)).fetchone()[0]

    warranty_soon = db.execute("""
        SELECT COUNT(*) FROM assets
        WHERE warranty_expire_date IS NOT NULL AND warranty_expire_date != ''
        AND warranty_expire_date > ? AND warranty_expire_date <= ? AND status != '报废'
    """, (today, d30)).fetchone()[0]

    retire_expired = db.execute("""
        SELECT COUNT(*) FROM assets
        WHERE expected_retire_date IS NOT NULL AND expected_retire_date != ''
        AND expected_retire_date <= ? AND status != '报废'
    """, (today,)).fetchone()[0]

    retire_soon = db.execute("""
        SELECT COUNT(*) FROM assets
        WHERE expected_retire_date IS NOT NULL AND expected_retire_date != ''
        AND expected_retire_date > ? AND expected_retire_date <= ? AND status != '报废'
    """, (today, d90)).fetchone()[0]

    return success_response({
        'warranty_expired': warranty_expired,
        'warranty_soon_30': warranty_soon,
        'retire_expired': retire_expired,
        'retire_soon_90': retire_soon,
        'total_alerts': warranty_expired + warranty_soon + retire_expired + retire_soon
    })


@bp.route('/api/alerts/check', methods=['POST'])
@permission_required('manage_assets')
def api_check_alerts():
    """手动触发预警检查，向管理员发送汇总通知"""
    db = get_db()
    today = datetime.now().strftime('%Y-%m-%d')
    d30 = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')

    warranty_items = db.execute("""
        SELECT asset_code FROM assets
        WHERE warranty_expire_date IS NOT NULL AND warranty_expire_date != ''
        AND warranty_expire_date <= ? AND status != '报废'
        LIMIT 5
    """, (d30,)).fetchall()

    retire_items = db.execute("""
        SELECT asset_code FROM assets
        WHERE expected_retire_date IS NOT NULL AND expected_retire_date != ''
        AND expected_retire_date <= ? AND status != '报废'
        LIMIT 5
    """, (d30,)).fetchall()

    parts = []
    if warranty_items:
        codes = ', '.join(r['asset_code'] for r in warranty_items)
        parts.append(f'保修到期/即将到期: {codes}等')
    if retire_items:
        codes = ', '.join(r['asset_code'] for r in retire_items)
        parts.append(f'到达淘汰期限: {codes}等')

    if parts:
        content = '；'.join(parts)
        send_notification_to_perm('manage_assets', '资产预警提醒',
                                  content, 'warning', 'alert', None)
        log_action('执行预警检查', f'发现 {len(warranty_items)+len(retire_items)} 项需关注', 'alert')
        return success_response(msg=f'检查完毕，发现 {len(warranty_items)+len(retire_items)} 项资产需关注')
    else:
        return success_response(msg='检查完毕，暂无需要关注的资产')
