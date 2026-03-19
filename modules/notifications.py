"""
站内消息通知模块
"""
from flask import Blueprint, request, session
from modules.helpers import (get_db, login_required, success_response,
                             error_response, table_response)

bp = Blueprint('notifications', __name__)


@bp.route('/api/notifications')
@login_required
def api_list():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    is_read = request.args.get('is_read', '')

    where = ['user_id = ?']
    params = [session['user_id']]
    if is_read != '':
        where.append('is_read = ?')
        params.append(int(is_read))

    where_sql = ' AND '.join(where)
    count = db.execute(f'SELECT COUNT(*) FROM notifications WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT * FROM notifications WHERE {where_sql}
        ORDER BY created_at DESC LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()

    return table_response([dict(r) for r in rows], count)


@bp.route('/api/notifications/unread_count')
@login_required
def api_unread_count():
    db = get_db()
    count = db.execute('SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0',
                       (session['user_id'],)).fetchone()[0]
    return success_response({'count': count})


@bp.route('/api/notifications/<int:nid>/read', methods=['POST'])
@login_required
def api_read(nid):
    db = get_db()
    db.execute('UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?',
               (nid, session['user_id']))
    db.commit()
    return success_response(msg='已读')


@bp.route('/api/notifications/read_all', methods=['POST'])
@login_required
def api_read_all():
    db = get_db()
    db.execute('UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0',
               (session['user_id'],))
    db.commit()
    return success_response(msg='已全部标为已读')


@bp.route('/notifications')
@login_required
def page():
    from flask import render_template
    return render_template('notifications.html')
