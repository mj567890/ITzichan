"""
角色权限管理模块（系统管理员）
"""
from flask import Blueprint, render_template, request
from modules.helpers import (get_db, permission_required, success_response,
                             error_response, log_action)
import config

bp = Blueprint('roles', __name__)


@bp.route('/role_manage')
@permission_required('manage_roles')
def page():
    return render_template('role_manage.html')


@bp.route('/api/roles')
@permission_required('manage_roles')
def api_list():
    db = get_db()
    roles = db.execute('SELECT * FROM roles ORDER BY id').fetchall()
    result = []
    for r in roles:
        perms = db.execute('''
            SELECT p.perm_code, p.perm_name, p.perm_group
            FROM permissions p
            JOIN role_permissions rp ON rp.permission_id = p.id
            WHERE rp.role_id = ?
        ''', (r['id'],)).fetchall()
        role_data = dict(r)
        role_data['permissions'] = [dict(p) for p in perms]
        role_data['perm_codes'] = [p['perm_code'] for p in perms]
        result.append(role_data)
    return success_response(result)


@bp.route('/api/permissions')
@permission_required('manage_roles')
def api_permissions():
    db = get_db()
    rows = db.execute('SELECT * FROM permissions ORDER BY id').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/roles', methods=['POST'])
@permission_required('manage_roles')
def api_add():
    data = request.get_json()
    role_code = data.get('role_code', '').strip()
    role_name = data.get('role_name', '').strip()
    perm_codes = data.get('perm_codes', [])

    if not role_code or not role_name:
        return error_response('角色编码和名称为必填项')

    db = get_db()
    if db.execute('SELECT id FROM roles WHERE role_code = ?', (role_code,)).fetchone():
        return error_response('角色编码已存在')

    db.execute('INSERT INTO roles (role_code, role_name, description, is_system) VALUES (?, ?, ?, 0)',
               (role_code, role_name, data.get('description', '')))
    role_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]

    for pc in perm_codes:
        perm = db.execute('SELECT id FROM permissions WHERE perm_code = ?', (pc,)).fetchone()
        if perm:
            db.execute('INSERT INTO role_permissions (role_id, permission_id) VALUES (?, ?)',
                       (role_id, perm['id']))
    db.commit()
    log_action('新增角色', f'新增角色 {role_name}({role_code})，权限数: {len(perm_codes)}', 'role', role_code)
    return success_response(msg='角色添加成功')


@bp.route('/api/roles/<int:rid>', methods=['PUT'])
@permission_required('manage_roles')
def api_update(rid):
    data = request.get_json()
    db = get_db()
    role = db.execute('SELECT * FROM roles WHERE id = ?', (rid,)).fetchone()
    if not role:
        return error_response('角色不存在')

    role_name = data.get('role_name', role['role_name'])
    description = data.get('description', role['description'])
    perm_codes = data.get('perm_codes', [])

    db.execute('UPDATE roles SET role_name=?, description=? WHERE id=?',
               (role_name, description, rid))

    # 重新分配权限
    db.execute('DELETE FROM role_permissions WHERE role_id = ?', (rid,))
    for pc in perm_codes:
        perm = db.execute('SELECT id FROM permissions WHERE perm_code = ?', (pc,)).fetchone()
        if perm:
            db.execute('INSERT INTO role_permissions (role_id, permission_id) VALUES (?, ?)',
                       (rid, perm['id']))
    db.commit()
    log_action('编辑角色', f'编辑角色 {role["role_code"]}，权限数: {len(perm_codes)}', 'role', rid)
    return success_response(msg='更新成功')


@bp.route('/api/roles/<int:rid>', methods=['DELETE'])
@permission_required('manage_roles')
def api_delete(rid):
    db = get_db()
    role = db.execute('SELECT * FROM roles WHERE id = ?', (rid,)).fetchone()
    if not role:
        return error_response('角色不存在')
    if role['is_system'] == 1:
        return error_response('系统内置角色不可删除')

    # 检查是否有用户使用该角色
    user_count = db.execute('SELECT COUNT(*) FROM users WHERE role_id = ?', (rid,)).fetchone()[0]
    if user_count > 0:
        return error_response(f'该角色下有 {user_count} 个用户，无法删除')

    db.execute('DELETE FROM role_permissions WHERE role_id = ?', (rid,))
    db.execute('DELETE FROM roles WHERE id = ?', (rid,))
    db.commit()
    log_action('删除角色', f'删除角色 {role["role_name"]}({role["role_code"]})', 'role', rid)
    return success_response(msg='已删除')
