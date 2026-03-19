"""
认证模块：登录、登出、修改密码
"""
from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, session, redirect, url_for, flash
from werkzeug.security import generate_password_hash, check_password_hash
import re
from modules.helpers import (get_db, get_current_user, log_action, login_required,
                              get_config, get_user_permissions_list, create_user_session)
import config

bp = Blueprint('auth', __name__)


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        if 'user_id' in session:
            return redirect(url_for('dashboard.index'))

        # CAS 启用时的处理
        cas_enabled = get_config('cas_enabled', '0') == '1'
        if cas_enabled and not request.args.get('local'):
            # SSO 优先：自动跳转 CAS 登录
            return redirect(url_for('cas_auth.cas_login'))

        return render_template('login.html', local_mode=request.args.get('local'))

    # --- POST: 本地密码登录 ---
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    remember = request.form.get('remember')

    if not username or not password:
        flash('请输入账号和密码', 'error')
        return render_template('login.html', local_mode=True)

    db = get_db()
    user = db.execute('''
        SELECT u.*, r.role_code, r.role_name
        FROM users u JOIN roles r ON u.role_id = r.id
        WHERE u.username = ?
    ''', (username,)).fetchone()

    # 登录失败锁定检查
    if user:
        fail_count = (user['login_fail_count'] or 0) if 'login_fail_count' in user.keys() else 0
        locked_until = user['locked_until'] if 'locked_until' in user.keys() else None
        if locked_until:
            try:
                lock_time = datetime.strptime(locked_until, '%Y-%m-%d %H:%M:%S')
                if datetime.now() < lock_time:
                    remaining = int((lock_time - datetime.now()).total_seconds() / 60) + 1
                    flash(f'账号已锁定，请 {remaining} 分钟后再试', 'error')
                    return render_template('login.html', local_mode=True)
                else:
                    db.execute('UPDATE users SET login_fail_count=0, locked_until=NULL WHERE id=?', (user['id'],))
                    db.commit()
                    fail_count = 0
            except (ValueError, TypeError):
                pass

    if not user or not check_password_hash(user['password_hash'], password):
        log_action('登录', f'账号 {username} 登录失败（密码错误或用户不存在）', result='失败')
        if user:
            current_fail = (user['login_fail_count'] or 0) if 'login_fail_count' in user.keys() else 0
            new_count = current_fail + 1
            if new_count >= config.LOGIN_MAX_ATTEMPTS:
                lock_until = (datetime.now() + timedelta(minutes=config.LOGIN_LOCK_MINUTES)).strftime('%Y-%m-%d %H:%M:%S')
                db.execute('UPDATE users SET login_fail_count=?, locked_until=? WHERE id=?',
                           (new_count, lock_until, user['id']))
                db.commit()
                flash(f'登录失败次数过多，账号已锁定 {config.LOGIN_LOCK_MINUTES} 分钟', 'error')
                return render_template('login.html', local_mode=True)
            else:
                db.execute('UPDATE users SET login_fail_count=? WHERE id=?', (new_count, user['id']))
                db.commit()
                remaining = config.LOGIN_MAX_ATTEMPTS - new_count
                flash(f'账号或密码错误，还有 {remaining} 次尝试机会', 'error')
                return render_template('login.html', local_mode=True)
        flash('账号或密码错误', 'error')
        return render_template('login.html', local_mode=True)

    if user['status'] == 0:
        flash('账号已被禁用，请联系安全管理员', 'error')
        return render_template('login.html', local_mode=True)

    # CAS 启用时，非三员用户不允许本地登录
    cas_enabled = get_config('cas_enabled', '0') == '1'
    if cas_enabled and user['role_code'] not in config.THREE_ADMIN_CODES:
        flash('CAS 已启用，普通用户请使用统一身份认证登录', 'error')
        return render_template('login.html', local_mode=True)

    # 登录成功
    create_user_session(user, login_type='local')
    if remember:
        session.permanent = True
    log_action('登录', f'用户 {user["real_name"]} 登录成功')

    if user['must_change_password']:
        return redirect(url_for('auth.change_password'))
    return redirect(url_for('dashboard.index'))


@bp.route('/logout')
def logout():
    login_type = session.get('login_type', 'local')
    if 'user_id' in session:
        log_action('登出', f'用户 {session.get("real_name", "")} 退出登录')
    session.clear()

    # CAS 登录的用户跳转 CAS 登出
    if login_type == 'cas':
        cas_server = get_config('cas_server_url', '').rstrip('/')
        cas_service = get_config('cas_service_url', '').rstrip('/')
        if cas_server:
            import urllib.parse
            login_url = cas_service + '/login'
            cas_logout_url = cas_server + '/logout?' + urllib.parse.urlencode({'service': login_url})
            return redirect(cas_logout_url)

    return redirect(url_for('auth.login'))


@bp.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'GET':
        return render_template('change_password.html')

    old_password = request.form.get('old_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')

    if not all([old_password, new_password, confirm_password]):
        flash('请填写所有字段', 'error')
        return render_template('change_password.html')

    if new_password != confirm_password:
        flash('两次输入的新密码不一致', 'error')
        return render_template('change_password.html')

    if len(new_password) < 8 or not re.search(r'[a-zA-Z]', new_password) or not re.search(r'\d', new_password):
        flash('新密码至少8位，且必须包含字母和数字', 'error')
        return render_template('change_password.html')

    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    if not check_password_hash(user['password_hash'], old_password):
        flash('原密码错误', 'error')
        return render_template('change_password.html')

    db.execute('UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?',
               (generate_password_hash(new_password), session['user_id']))
    db.commit()
    log_action('修改密码', '用户修改了登录密码', 'user', session['user_id'])
    flash('密码修改成功', 'success')
    return redirect(url_for('dashboard.index'))
