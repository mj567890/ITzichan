"""
XX学校IT资产管理系统 - 主应用入口
"""
import os
import secrets
from datetime import datetime, timedelta
from flask import Flask, render_template_string, session, request, abort, jsonify
from modules.helpers import close_db, get_current_user, get_config, has_permission
import config


def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = config.SECRET_KEY
    app.config['MAX_CONTENT_LENGTH'] = config.MAX_CONTENT_LENGTH
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=config.SESSION_TIMEOUT_MINUTES)
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

    for d in [config.UPLOAD_FOLDER, config.PHOTO_FOLDER, config.BACKUP_FOLDER]:
        os.makedirs(d, exist_ok=True)

    app.teardown_appcontext(close_db)

    # ========== 会话超时检查 + CSRF ==========
    @app.before_request
    def check_session_and_csrf():
        # 静态文件和登录页面跳过
        if request.endpoint and request.endpoint == 'static':
            return
        if request.path in ('/login', '/logout', '/cas/login', '/cas/callback', '/cas/logout'):
            return

        # 会话超时检查
        if 'user_id' in session:
            last_active = session.get('_last_active')
            if last_active:
                try:
                    last_time = datetime.fromisoformat(last_active)
                    if datetime.now() - last_time > timedelta(minutes=config.SESSION_TIMEOUT_MINUTES):
                        session.clear()
                        if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                            return jsonify({'code': 401, 'msg': '会话已过期，请重新登录'}), 401
                        from flask import redirect, url_for, flash
                        flash('会话已过期，请重新登录', 'error')
                        return redirect(url_for('auth.login'))
                except (ValueError, TypeError):
                    pass
            session['_last_active'] = datetime.now().isoformat()

        # CSRF 保护 - 对 POST/PUT/DELETE 请求检查
        if request.method in ('POST', 'PUT', 'DELETE') and 'user_id' in session:
            # 排除文件上传和 API 请求（使用 JSON body 的已有一定保护）
            content_type = request.content_type or ''
            if 'multipart/form-data' in content_type:
                return  # 文件上传跳过
            if 'application/json' in content_type:
                return  # JSON API 请求跳过 (SameSite cookie 保护)
            # 对表单提交检查 CSRF token
            token = request.form.get('_csrf_token') or request.headers.get('X-CSRF-Token')
            if token != session.get('_csrf_token'):
                if request.is_json:
                    return jsonify({'code': 403, 'msg': 'CSRF验证失败'}), 403
                abort(403)

    @app.context_processor
    def inject_globals():
        user = get_current_user()
        try:
            system_name = get_config('system_name', 'XX学校IT资产管理系统')
        except Exception:
            system_name = 'XX学校IT资产管理系统'
        perms = session.get('permissions', [])
        # 生成 CSRF token
        if '_csrf_token' not in session:
            session['_csrf_token'] = secrets.token_hex(16)
        return {
            'system_name': system_name,
            'current_user': user,
            'user_perms': perms,
            'has_perm': lambda p: p in perms,
            'csrf_token': session.get('_csrf_token', ''),
            'cas_enabled': get_config('cas_enabled', '0') == '1',
        }

    @app.errorhandler(403)
    def forbidden(e):
        return render_template_string('''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>权限不足</title>
<link rel="stylesheet" href="/static/css/style.css"></head>
<body style="display:flex;align-items:center;justify-content:center;min-height:100vh;background:#f0f2f5;">
<div style="text-align:center;">
<h1 style="font-size:64px;color:#ff4d4f;margin-bottom:16px;">403</h1>
<p style="font-size:18px;color:#666;margin-bottom:24px;">权限不足，您无权访问此页面</p>
<a href="/" class="btn btn-primary">返回首页</a>
</div></body></html>'''), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template_string('''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>页面不存在</title>
<link rel="stylesheet" href="/static/css/style.css"></head>
<body style="display:flex;align-items:center;justify-content:center;min-height:100vh;background:#f0f2f5;">
<div style="text-align:center;">
<h1 style="font-size:64px;color:#1890ff;margin-bottom:16px;">404</h1>
<p style="font-size:18px;color:#666;margin-bottom:24px;">页面不存在</p>
<a href="/" class="btn btn-primary">返回首页</a>
</div></body></html>'''), 404

    # 注册蓝图
    from modules.auth import bp as auth_bp
    from modules.dashboard import bp as dashboard_bp
    from modules.my_assets import bp as my_assets_bp
    from modules.dept_assets import bp as dept_assets_bp
    from modules.assets import bp as assets_bp
    from modules.repairs import bp as repairs_bp
    from modules.departments import bp as depts_bp
    from modules.categories import bp as cats_bp
    from modules.users import bp as users_bp
    from modules.system_config import bp as sysconf_bp
    from modules.audit import bp as audit_bp
    from modules.dict_config import bp as dict_bp
    from modules.photos import bp as photos_bp
    from modules.roles import bp as roles_bp
    from modules.notifications import bp as notify_bp
    from modules.inventory import bp as inventory_bp
    from modules.alerts import bp as alerts_bp
    from modules.qrcode_label import bp as qrcode_bp
    from modules.cas_auth import bp as cas_bp
    from modules.depreciation import bp as depreciation_bp
    from modules.suppliers import bp as suppliers_bp
    from modules.consumables import bp as consumables_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(my_assets_bp)
    app.register_blueprint(dept_assets_bp)
    app.register_blueprint(assets_bp)
    app.register_blueprint(repairs_bp)
    app.register_blueprint(depts_bp)
    app.register_blueprint(cats_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(sysconf_bp)
    app.register_blueprint(audit_bp)
    app.register_blueprint(dict_bp)
    app.register_blueprint(photos_bp)
    app.register_blueprint(roles_bp)
    app.register_blueprint(notify_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(alerts_bp)
    app.register_blueprint(qrcode_bp)
    app.register_blueprint(cas_bp)
    app.register_blueprint(depreciation_bp)
    app.register_blueprint(suppliers_bp)
    app.register_blueprint(consumables_bp)

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=5000, debug=True)
