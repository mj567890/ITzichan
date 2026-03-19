"""
公共辅助模块
包含：数据库操作、权限装饰器、审计日志、响应封装等
"""
import os
import json
import sqlite3
from functools import wraps
from flask import g, session, request, redirect, url_for, jsonify, abort
import config


# ============================================================
# 数据库
# ============================================================
def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(config.DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
    return g.db


def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


# ============================================================
# 系统配置读取
# ============================================================
def get_config(key, default=''):
    try:
        db = get_db()
        row = db.execute('SELECT config_value FROM system_config WHERE config_key = ?', (key,)).fetchone()
        return row['config_value'] if row else default
    except Exception:
        return default


# ============================================================
# 当前用户
# ============================================================
def get_current_user():
    if 'user_id' not in session:
        return None
    try:
        db = get_db()
        return db.execute('''
            SELECT u.*, r.role_code, r.role_name
            FROM users u JOIN roles r ON u.role_id = r.id
            WHERE u.id = ?
        ''', (session['user_id'],)).fetchone()
    except Exception:
        return None


# ============================================================
# 权限检查
# ============================================================
def has_permission(perm_code):
    perms = session.get('permissions', [])
    return perm_code in perms


def get_user_permissions_list(role_id):
    db = get_db()
    rows = db.execute('''
        SELECT p.perm_code FROM permissions p
        JOIN role_permissions rp ON rp.permission_id = p.id
        WHERE rp.role_id = ?
    ''', (role_id,)).fetchall()
    return [r['perm_code'] for r in rows]


# ============================================================
# 部门树辅助
# ============================================================
def get_dept_subtree_ids(dept_id):
    db = get_db()
    ids = [dept_id]
    children = db.execute('SELECT id FROM departments WHERE parent_id = ?', (dept_id,)).fetchall()
    for child in children:
        ids.extend(get_dept_subtree_ids(child['id']))
    return ids


def get_managed_dept_ids(user):
    raw = user['managed_dept_ids']
    if not raw:
        dept_id = user['department_id']
        return get_dept_subtree_ids(dept_id) if dept_id else []
    try:
        dept_ids = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    all_ids = []
    for did in dept_ids:
        all_ids.extend(get_dept_subtree_ids(did))
    return list(set(all_ids))


# ============================================================
# 审计日志
# ============================================================
def log_action(action_type, detail, target_type=None, target_id=None, result='成功',
               old_value=None, new_value=None):
    try:
        db = get_db()
        user = get_current_user()
        old_json = json.dumps(old_value, ensure_ascii=False) if old_value else None
        new_json = json.dumps(new_value, ensure_ascii=False) if new_value else None
        db.execute('''
            INSERT INTO audit_logs (user_id, username, real_name, action_type,
                                    action_detail, target_type, target_id, ip_address, result,
                                    old_value, new_value)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            user['id'] if user else None,
            user['username'] if user else 'anonymous',
            user['real_name'] if user else '未登录',
            action_type, detail, target_type,
            str(target_id) if target_id else None,
            request.remote_addr, result,
            old_json, new_json
        ))
        db.commit()
    except Exception:
        pass


def build_change_snapshot(old_row, new_data, field_list):
    """比较旧记录与新数据，返回 (old_dict, new_dict) 只含有变更的字段"""
    old_dict = {}
    new_dict = {}
    for field in field_list:
        old_val = old_row[field] if old_row and field in old_row.keys() else None
        new_val = new_data.get(field)
        # 统一类型比较
        if str(old_val or '') != str(new_val or ''):
            old_dict[field] = old_val
            new_dict[field] = new_val
    return old_dict, new_dict


# ============================================================
# 权限装饰器
# ============================================================
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json or request.path.startswith('/api/'):
                return error_response('请先登录', 401, 401)
            return redirect(url_for('auth.login'))
        user = get_current_user()
        if not user:
            session.clear()
            return redirect(url_for('auth.login'))
        if user['status'] == 0:
            session.clear()
            if request.is_json:
                return error_response('账号已被禁用', 403, 403)
            return redirect(url_for('auth.login'))
        if user['must_change_password'] and request.endpoint not in ('auth.change_password', 'auth.logout', 'static'):
            return redirect(url_for('auth.change_password'))
        return f(*args, **kwargs)
    return wrapper


def permission_required(*perm_codes):
    """要求拥有指定权限之一"""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if 'user_id' not in session:
                if request.is_json or request.path.startswith('/api/'):
                    return error_response('请先登录', 401, 401)
                return redirect(url_for('auth.login'))
            user = get_current_user()
            if not user:
                session.clear()
                return redirect(url_for('auth.login'))
            if user['status'] == 0:
                session.clear()
                if request.is_json:
                    return error_response('账号已被禁用', 403, 403)
                return redirect(url_for('auth.login'))
            if user['must_change_password'] and request.endpoint not in ('auth.change_password', 'auth.logout', 'static'):
                return redirect(url_for('auth.change_password'))
            user_perms = session.get('permissions', [])
            if not any(p in user_perms for p in perm_codes):
                log_action('越权访问', f'尝试访问 {request.path}，无权限 {perm_codes}', result='失败')
                if request.is_json or request.path.startswith('/api/'):
                    return error_response('权限不足', 403, 403)
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator


# ============================================================
# 响应封装
# ============================================================
def success_response(data=None, msg='操作成功'):
    return jsonify({'code': 0, 'msg': msg, 'data': data})


def error_response(msg='操作失败', code=1, http_status=200):
    return jsonify({'code': code, 'msg': msg}), http_status


def table_response(data, count=None):
    if count is None:
        count = len(data) if isinstance(data, list) else 0
    return jsonify({'code': 0, 'msg': '', 'count': count, 'data': data})


# ============================================================
# 文件工具
# ============================================================
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in config.ALLOWED_EXTENSIONS


# ============================================================
# 站内通知
# ============================================================
def send_notification(user_id, title, content, ntype='info', related_type=None, related_id=None):
    """向指定用户发送站内通知"""
    try:
        db = get_db()
        db.execute('''
            INSERT INTO notifications (user_id, title, content, type, related_type, related_id)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (user_id, title, content, ntype, related_type,
              str(related_id) if related_id else None))
        db.commit()
    except Exception:
        pass


def send_notification_to_role(role_code, title, content, ntype='info', related_type=None, related_id=None):
    """向指定角色的所有用户发送通知"""
    try:
        db = get_db()
        users = db.execute('''
            SELECT u.id FROM users u JOIN roles r ON u.role_id = r.id
            WHERE r.role_code = ? AND u.status = 1
        ''', (role_code,)).fetchall()
        for u in users:
            db.execute('''
                INSERT INTO notifications (user_id, title, content, type, related_type, related_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (u['id'], title, content, ntype, related_type,
                  str(related_id) if related_id else None))
        db.commit()
    except Exception:
        pass


def send_notification_to_perm(perm_code, title, content, ntype='info', related_type=None, related_id=None, dept_ids=None):
    """向拥有指定权限的用户发送通知，可选限定部门范围"""
    try:
        db = get_db()
        sql = '''
            SELECT DISTINCT u.id FROM users u
            JOIN role_permissions rp ON u.role_id = rp.role_id
            JOIN permissions p ON rp.permission_id = p.id
            WHERE p.perm_code = ? AND u.status = 1
        '''
        params = [perm_code]
        if dept_ids:
            placeholders = ','.join('?' * len(dept_ids))
            sql += f' AND u.department_id IN ({placeholders})'
            params.extend(dept_ids)
        users = db.execute(sql, params).fetchall()
        for u in users:
            db.execute('''
                INSERT INTO notifications (user_id, title, content, type, related_type, related_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (u['id'], title, content, ntype, related_type,
                  str(related_id) if related_id else None))
        db.commit()
    except Exception:
        pass


# ============================================================
# 资产生命周期时间线
# ============================================================
def record_timeline(asset_id, event_type, event_title, event_detail=None, operator_id=None):
    """记录资产生命周期事件"""
    try:
        if operator_id is None:
            operator_id = session.get('user_id')
        db = get_db()
        db.execute('''
            INSERT INTO asset_timeline (asset_id, event_type, event_title, event_detail, operator_id)
            VALUES (?, ?, ?, ?, ?)
        ''', (asset_id, event_type, event_title, event_detail, operator_id))
        db.commit()
    except Exception:
        pass


# ============================================================
# 公共 Session 创建
# ============================================================
def create_user_session(user, login_type='local'):
    """创建用户会话（供 auth.py 和 cas_auth.py 共用）"""
    from datetime import datetime
    perms = get_user_permissions_list(user['role_id'])
    session['user_id'] = user['id']
    session['username'] = user['username']
    session['real_name'] = user['real_name']
    session['role_code'] = user['role_code']
    session['role_name'] = user['role_name']
    session['role_id'] = user['role_id']
    session['department_id'] = user['department_id']
    session['permissions'] = perms
    session['login_type'] = login_type
    session.permanent = True

    # 更新最后登录信息
    db = get_db()
    db.execute('UPDATE users SET last_login_at=?, last_login_ip=?, login_fail_count=0, locked_until=NULL WHERE id=?',
               (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), request.remote_addr, user['id']))
    db.commit()
