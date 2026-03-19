"""
CAS 单点登录认证模块
对接金智统一身份认证平台，支持 CAS 2.0/3.0 协议
"""
import secrets
import ssl
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from flask import Blueprint, redirect, request, session, flash, url_for, render_template
from werkzeug.security import generate_password_hash
from modules.helpers import (get_db, get_config, get_current_user, log_action,
                              login_required, permission_required, create_user_session,
                              get_user_permissions_list, success_response, error_response)
import config

bp = Blueprint('cas_auth', __name__)


# ============================================================
# CAS 辅助函数
# ============================================================

def _get_cas_config():
    """获取所有 CAS 配置项"""
    return {
        'enabled': get_config('cas_enabled', '0') == '1',
        'server_url': get_config('cas_server_url', '').rstrip('/'),
        'service_url': get_config('cas_service_url', '').rstrip('/'),
        'validate_url': get_config('cas_validate_url', '/serviceValidate'),
        'attr_username': get_config('cas_attr_username', 'uid'),
        'attr_realname': get_config('cas_attr_realname', 'cn'),
        'attr_dept': get_config('cas_attr_dept', 'departmentName'),
        'attr_phone': get_config('cas_attr_phone', 'mobile'),
        'attr_email': get_config('cas_attr_email', 'mail'),
        'default_role': get_config('cas_default_role', 'user'),
        'auto_update': get_config('cas_auto_update_info', '1') == '1',
        'verify_ssl': get_config('cas_verify_ssl', '1') == '1',
    }


def validate_cas_ticket(ticket, cas_cfg):
    """向 CAS 服务器验证 ticket，成功返回用户属性 dict，失败返回 None"""
    callback_url = cas_cfg['service_url'] + '/cas/callback'
    validate_url = (cas_cfg['server_url'] + cas_cfg['validate_url'] +
                    '?' + urllib.parse.urlencode({'ticket': ticket, 'service': callback_url}))
    try:
        ctx = ssl.create_default_context()
        if not cas_cfg['verify_ssl']:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(validate_url)
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            xml_data = resp.read()
    except Exception as e:
        log_action('CAS登录', f'CAS服务器通信失败: {e}', result='失败')
        return None

    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError:
        log_action('CAS登录', 'CAS响应XML解析失败', result='失败')
        return None

    ns = config.CAS_NAMESPACE
    success = root.find('cas:authenticationSuccess', ns)
    if success is None:
        failure = root.find('cas:authenticationFailure', ns)
        reason = failure.text.strip() if failure is not None and failure.text else '未知原因'
        log_action('CAS登录', f'CAS ticket验证失败: {reason}', result='失败')
        return None

    # 提取用户名（必需字段）
    user_elem = success.find('cas:user', ns)
    if user_elem is None or not user_elem.text:
        log_action('CAS登录', 'CAS响应缺少用户名', result='失败')
        return None

    cas_username = user_elem.text.strip()

    # 提取属性
    attrs = {}
    attrs_elem = success.find('cas:attributes', ns)
    if attrs_elem is not None:
        for child in attrs_elem:
            # 去掉命名空间前缀
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            attrs[tag] = (child.text or '').strip()

    return {
        'username': attrs.get(cas_cfg['attr_username'], cas_username) or cas_username,
        'real_name': attrs.get(cas_cfg['attr_realname'], '') or cas_username,
        'dept_name': attrs.get(cas_cfg['attr_dept'], ''),
        'phone': attrs.get(cas_cfg['attr_phone'], ''),
        'email': attrs.get(cas_cfg['attr_email'], ''),
        'cas_uid': cas_username,
    }


def match_department(dept_name):
    """根据部门名称匹配本地 departments 表，返回 department_id 或 None"""
    if not dept_name:
        return None
    db = get_db()
    # 精确匹配
    row = db.execute('SELECT id FROM departments WHERE name = ?', (dept_name,)).fetchone()
    if row:
        return row['id']
    # 模糊匹配
    row = db.execute('SELECT id FROM departments WHERE name LIKE ?', (f'%{dept_name}%',)).fetchone()
    if row:
        return row['id']
    return None


def determine_role_by_dept(dept_name):
    """根据 dept_role_mapping 表确定角色 ID"""
    db = get_db()
    if dept_name:
        mappings = db.execute('''
            SELECT dept_name_pattern, role_id FROM dept_role_mapping
            WHERE is_enabled = 1 ORDER BY priority DESC
        ''').fetchall()
        for m in mappings:
            pattern = m['dept_name_pattern']
            # 支持精确匹配和 LIKE 模糊匹配
            if pattern == dept_name:
                return m['role_id']
            if '%' in pattern:
                row = db.execute('SELECT 1 WHERE ? LIKE ?', (dept_name, pattern)).fetchone()
                if row:
                    return m['role_id']
            elif pattern in dept_name or dept_name in pattern:
                return m['role_id']

    # 无匹配，使用默认角色
    default_code = get_config('cas_default_role', 'user')
    row = db.execute('SELECT id FROM roles WHERE role_code = ?', (default_code,)).fetchone()
    return row['id'] if row else db.execute("SELECT id FROM roles WHERE role_code = 'user'").fetchone()['id']


def find_or_create_cas_user(cas_attrs):
    """查找或创建 CAS 用户，返回完整用户 Row 对象"""
    db = get_db()
    username = cas_attrs['username']

    # 查找已有用户
    user = db.execute('''
        SELECT u.*, r.role_code, r.role_name
        FROM users u JOIN roles r ON u.role_id = r.id
        WHERE u.username = ?
    ''', (username,)).fetchone()

    department_id = match_department(cas_attrs['dept_name'])

    if user:
        # 已有用户 → 绑定 CAS 并可选更新信息
        updates = ['login_type = ?', 'cas_uid = ?']
        params = ['cas', cas_attrs['cas_uid']]

        cas_cfg = _get_cas_config()
        if cas_cfg['auto_update']:
            if cas_attrs['real_name']:
                updates.append('real_name = ?')
                params.append(cas_attrs['real_name'])
            if cas_attrs['phone']:
                updates.append('phone = ?')
                params.append(cas_attrs['phone'])
            if cas_attrs['email']:
                updates.append('email = ?')
                params.append(cas_attrs['email'])
            if department_id is not None:
                updates.append('department_id = ?')
                params.append(department_id)

        params.append(user['id'])
        db.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
        db.commit()

        # 重新查询获取最新数据
        user = db.execute('''
            SELECT u.*, r.role_code, r.role_name
            FROM users u JOIN roles r ON u.role_id = r.id
            WHERE u.id = ?
        ''', (user['id'],)).fetchone()
        return user

    # 新用户 → 创建
    role_id = determine_role_by_dept(cas_attrs['dept_name'])

    # 安全检查：CAS 用户不可自动分配三员角色
    role_row = db.execute('SELECT role_code FROM roles WHERE id = ?', (role_id,)).fetchone()
    if role_row and role_row['role_code'] in config.THREE_ADMIN_CODES:
        default_row = db.execute("SELECT id FROM roles WHERE role_code = 'user'").fetchone()
        role_id = default_row['id']

    # 生成不可登录的随机密码哈希
    random_password_hash = generate_password_hash(secrets.token_hex(32))

    try:
        db.execute('''
            INSERT INTO users (username, real_name, password_hash, role_id, department_id,
                               phone, email, status, must_change_password, login_type, cas_uid)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0, 'cas', ?)
        ''', (username, cas_attrs['real_name'] or username, random_password_hash,
              role_id, department_id,
              cas_attrs['phone'], cas_attrs['email'], cas_attrs['cas_uid']))
        db.commit()
    except Exception:
        # 并发竞态：用户已被创建，查询返回
        db.rollback()
        user = db.execute('''
            SELECT u.*, r.role_code, r.role_name
            FROM users u JOIN roles r ON u.role_id = r.id
            WHERE u.username = ?
        ''', (username,)).fetchone()
        return user

    user = db.execute('''
        SELECT u.*, r.role_code, r.role_name
        FROM users u JOIN roles r ON u.role_id = r.id
        WHERE u.username = ?
    ''', (username,)).fetchone()
    return user


# ============================================================
# CAS 路由
# ============================================================

@bp.route('/cas/login')
def cas_login():
    """CAS 登录入口 → 重定向到 CAS 服务器"""
    cas_cfg = _get_cas_config()
    if not cas_cfg['enabled'] or not cas_cfg['server_url']:
        flash('CAS 单点登录未启用', 'error')
        return redirect(url_for('auth.login', local=1))

    callback_url = cas_cfg['service_url'] + '/cas/callback'
    cas_login_url = cas_cfg['server_url'] + '/login?' + urllib.parse.urlencode({'service': callback_url})
    return redirect(cas_login_url)


@bp.route('/cas/callback')
def cas_callback():
    """CAS 回调 → 验证 ticket → 创建/更新用户 → 建立 session"""
    ticket = request.args.get('ticket', '')
    if not ticket:
        flash('CAS 认证失败：未收到有效凭据', 'error')
        return redirect(url_for('auth.login', local=1))

    cas_cfg = _get_cas_config()
    if not cas_cfg['enabled']:
        flash('CAS 单点登录未启用', 'error')
        return redirect(url_for('auth.login', local=1))

    # 验证 ticket
    cas_attrs = validate_cas_ticket(ticket, cas_cfg)
    if cas_attrs is None:
        flash('统一身份认证验证失败，请重试或联系管理员', 'error')
        return redirect(url_for('auth.login', local=1))

    # 查找/创建用户
    user = find_or_create_cas_user(cas_attrs)
    if user is None:
        flash('用户创建失败，请联系管理员', 'error')
        return redirect(url_for('auth.login', local=1))

    # 检查用户状态
    if user['status'] == 0:
        flash('账号已被禁用，请联系安全管理员', 'error')
        log_action('CAS登录', f'CAS用户 {user["username"]} 登录失败（账号已禁用）', result='失败')
        return redirect(url_for('auth.login', local=1))

    # 创建 session
    create_user_session(user, login_type='cas')
    log_action('CAS登录', f'CAS用户 {user["username"]}({user["real_name"]}) 登录成功')

    return redirect('/')


@bp.route('/cas/logout')
def cas_logout():
    """CAS 登出 → 清除本地 session → 跳转 CAS 登出"""
    cas_cfg = _get_cas_config()
    username = session.get('username', '')
    log_action('登出', f'CAS用户 {username} 登出')
    session.clear()

    if cas_cfg['enabled'] and cas_cfg['server_url']:
        login_url = cas_cfg['service_url'] + '/login'
        cas_logout_url = cas_cfg['server_url'] + '/logout?' + urllib.parse.urlencode({'service': login_url})
        return redirect(cas_logout_url)

    return redirect(url_for('auth.login'))


# ============================================================
# 部门-角色映射管理 API
# ============================================================

@bp.route('/api/dept_role_mapping')
@permission_required('manage_system_config')
def api_mapping_list():
    """获取部门-角色映射规则列表"""
    db = get_db()
    rows = db.execute('''
        SELECT m.*, r.role_name FROM dept_role_mapping m
        JOIN roles r ON m.role_id = r.id
        ORDER BY m.priority DESC
    ''').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/dept_role_mapping', methods=['POST'])
@permission_required('manage_system_config')
def api_mapping_add():
    """新增映射规则"""
    data = request.get_json()
    pattern = (data.get('dept_name_pattern') or '').strip()
    role_id = data.get('role_id')
    priority = data.get('priority', 0)
    if not pattern or not role_id:
        return error_response('部门名匹配模式和角色不能为空')

    # 不允许映射到三员角色
    db = get_db()
    role = db.execute('SELECT role_code FROM roles WHERE id = ?', (role_id,)).fetchone()
    if role and role['role_code'] in config.THREE_ADMIN_CODES:
        return error_response('不允许将CAS用户自动映射到管理员角色')

    db.execute('INSERT INTO dept_role_mapping (dept_name_pattern, role_id, priority) VALUES (?, ?, ?)',
               (pattern, role_id, priority))
    db.commit()
    log_action('CAS配置', f'新增部门-角色映射: {pattern}')
    return success_response(msg='添加成功')


@bp.route('/api/dept_role_mapping/<int:mid>', methods=['PUT'])
@permission_required('manage_system_config')
def api_mapping_edit(mid):
    """编辑映射规则"""
    data = request.get_json()
    pattern = (data.get('dept_name_pattern') or '').strip()
    role_id = data.get('role_id')
    priority = data.get('priority', 0)
    is_enabled = data.get('is_enabled', 1)
    if not pattern or not role_id:
        return error_response('部门名匹配模式和角色不能为空')

    db = get_db()
    role = db.execute('SELECT role_code FROM roles WHERE id = ?', (role_id,)).fetchone()
    if role and role['role_code'] in config.THREE_ADMIN_CODES:
        return error_response('不允许将CAS用户自动映射到管理员角色')

    db.execute('UPDATE dept_role_mapping SET dept_name_pattern=?, role_id=?, priority=?, is_enabled=? WHERE id=?',
               (pattern, role_id, priority, is_enabled, mid))
    db.commit()
    log_action('CAS配置', f'编辑部门-角色映射 #{mid}')
    return success_response(msg='修改成功')


@bp.route('/api/dept_role_mapping/<int:mid>', methods=['DELETE'])
@permission_required('manage_system_config')
def api_mapping_delete(mid):
    """删除映射规则"""
    db = get_db()
    db.execute('DELETE FROM dept_role_mapping WHERE id = ?', (mid,))
    db.commit()
    log_action('CAS配置', f'删除部门-角色映射 #{mid}')
    return success_response(msg='已删除')
