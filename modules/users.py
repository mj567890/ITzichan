"""
用户管理模块（安全管理员）
"""
import json
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, session, send_file
from werkzeug.security import generate_password_hash
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action, get_config)
import config

bp = Blueprint('users', __name__)


@bp.route('/user_manage')
@permission_required('manage_users')
def page():
    return render_template('user_manage.html')


@bp.route('/api/users')
@permission_required('manage_users')
def api_list():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    keyword = request.args.get('keyword', '')

    where = ['1=1']
    params = []
    if keyword:
        where.append('(u.username LIKE ? OR u.real_name LIKE ?)')
        params.extend([f'%{keyword}%'] * 2)
    where_sql = ' AND '.join(where)

    count = db.execute(f'SELECT COUNT(*) FROM users u WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT u.id, u.username, u.real_name, u.role_id, r.role_code, r.role_name,
               u.phone, u.status, u.department_id, u.managed_dept_ids,
               u.last_login_at, u.last_login_ip, u.created_at,
               d.name as dept_name
        FROM users u
        JOIN roles r ON u.role_id = r.id
        LEFT JOIN departments d ON u.department_id = d.id
        WHERE {where_sql}
        ORDER BY u.created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()
    return table_response([dict(r) for r in rows], count)


@bp.route('/api/users', methods=['POST'])
@permission_required('manage_users')
def api_add():
    data = request.get_json()
    username = data.get('username', '').strip()
    real_name = data.get('real_name', '').strip()
    role_id = data.get('role_id')

    if not username or not real_name or not role_id:
        return error_response('用户名、姓名和角色为必填项')

    db = get_db()
    if db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
        return error_response('用户名已存在')

    # 校验角色是否存在
    role = db.execute('SELECT id, role_name FROM roles WHERE id = ?', (role_id,)).fetchone()
    if not role:
        return error_response('角色不存在')

    default_pwd = get_config('default_password', '123456')
    pwd_hash = generate_password_hash(default_pwd)
    managed = json.dumps(data.get('managed_dept_ids', [])) if data.get('managed_dept_ids') else None

    db.execute('''
        INSERT INTO users (username, real_name, password_hash, role_id, department_id,
                          phone, status, must_change_password, managed_dept_ids)
        VALUES (?, ?, ?, ?, ?, ?, 1, 1, ?)
    ''', (username, real_name, pwd_hash, role_id, data.get('department_id') or None,
          data.get('phone', ''), managed))
    db.commit()
    log_action('新增用户', f'新增用户 {username}（{role["role_name"]}）', 'user', username)
    return success_response(msg=f'用户添加成功，初始密码: {default_pwd}')


@bp.route('/api/users/<int:uid>', methods=['PUT'])
@permission_required('manage_users')
def api_update(uid):
    data = request.get_json()
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id = ?', (uid,)).fetchone()
    if not user:
        return error_response('用户不存在')

    role_id = data.get('role_id', user['role_id'])
    managed = json.dumps(data.get('managed_dept_ids', [])) if data.get('managed_dept_ids') else user['managed_dept_ids']

    db.execute('''
        UPDATE users SET real_name=?, role_id=?, department_id=?, phone=?, managed_dept_ids=?
        WHERE id=?
    ''', (data.get('real_name', user['real_name']),
          role_id,
          data.get('department_id') or None,
          data.get('phone', user['phone']),
          managed, uid))
    db.commit()
    log_action('编辑用户', f'编辑用户 {user["username"]}', 'user', uid)
    return success_response(msg='更新成功')


@bp.route('/api/users/<int:uid>/reset_password', methods=['POST'])
@permission_required('manage_users')
def api_reset_pwd(uid):
    db = get_db()
    user = db.execute('SELECT username FROM users WHERE id = ?', (uid,)).fetchone()
    if not user:
        return error_response('用户不存在')
    default_pwd = get_config('default_password', '123456')
    db.execute('UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?',
               (generate_password_hash(default_pwd), uid))
    db.commit()
    log_action('重置密码', f'重置用户 {user["username"]} 密码', 'user', uid)
    return success_response(msg=f'密码已重置为 {default_pwd}')


@bp.route('/api/users/<int:uid>/toggle_status', methods=['POST'])
@permission_required('manage_users')
def api_toggle_status(uid):
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id = ?', (uid,)).fetchone()
    if not user:
        return error_response('用户不存在')
    new_status = 0 if user['status'] == 1 else 1
    db.execute('UPDATE users SET status=? WHERE id=?', (new_status, uid))
    db.commit()
    action = '启用' if new_status == 1 else '禁用'
    log_action(f'{action}用户', f'{action}用户 {user["username"]}', 'user', uid)
    return success_response(msg=f'用户已{action}')


@bp.route('/api/all_users_simple')
@login_required
def api_simple_list():
    db = get_db()
    rows = db.execute('SELECT id, real_name, username FROM users WHERE status=1 ORDER BY real_name').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/roles_list')
@login_required
def api_roles_list():
    """获取所有角色（供下拉选择）"""
    db = get_db()
    rows = db.execute('SELECT id, role_code, role_name FROM roles ORDER BY id').fetchall()
    return success_response([dict(r) for r in rows])


# ========== 用户导入导出 ==========
@bp.route('/api/users/import', methods=['POST'])
@permission_required('import_users')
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
        default_pwd = get_config('default_password', '123456')
        pwd_hash = generate_password_hash(default_pwd)
        # 列: 登录账号, 真实姓名, 角色名称, 所属部门名称, 联系电话
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            if not row[0] or not row[1]:
                continue
            username = str(row[0]).strip()
            real_name = str(row[1]).strip()
            if db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
                errors.append(f'第{idx}行: 账号"{username}"已存在')
                continue
            role_id = None
            if row[2]:
                r = db.execute('SELECT id FROM roles WHERE role_name = ?', (str(row[2]).strip(),)).fetchone()
                if r:
                    role_id = r['id']
            if not role_id:
                r = db.execute('SELECT id FROM roles WHERE role_code = ?', ('user',)).fetchone()
                role_id = r['id'] if r else 1
            dept_id = None
            if row[3]:
                d = db.execute('SELECT id FROM departments WHERE name = ?', (str(row[3]).strip(),)).fetchone()
                if d:
                    dept_id = d['id']
            try:
                db.execute('''INSERT INTO users (username, real_name, password_hash, role_id,
                              department_id, phone, status, must_change_password)
                              VALUES (?, ?, ?, ?, ?, ?, 1, 1)''',
                           (username, real_name, pwd_hash, role_id, dept_id,
                            str(row[4] or '').strip()))
                ok += 1
            except Exception as e:
                errors.append(f'第{idx}行: {e}')
        db.commit()
        log_action('批量导入用户', f'导入 {ok} 个用户', 'user')
        return success_response({'success': ok, 'errors': errors}, f'成功导入 {ok} 个用户')
    except Exception as e:
        return error_response(f'解析失败: {e}')


@bp.route('/api/users/export')
@permission_required('manage_users')
def api_export():
    from openpyxl import Workbook
    db = get_db()
    rows = db.execute('''
        SELECT u.username, u.real_name, r.role_name, d.name as dept_name,
               u.phone, u.status, u.last_login_at, u.created_at
        FROM users u
        JOIN roles r ON u.role_id = r.id
        LEFT JOIN departments d ON u.department_id = d.id
        ORDER BY u.created_at DESC
    ''').fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = '用户列表'
    ws.append(['登录账号', '真实姓名', '角色', '所属部门', '联系电话', '状态', '最后登录', '创建时间'])
    for r in rows:
        ws.append([r['username'], r['real_name'], r['role_name'], r['dept_name'] or '',
                   r['phone'] or '', '启用' if r['status'] else '禁用',
                   r['last_login_at'] or '', r['created_at']])
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出用户', f'导出 {len(rows)} 个用户', 'user')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'用户列表_{datetime.now().strftime("%Y%m%d")}.xlsx')
