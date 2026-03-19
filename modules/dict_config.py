"""
字典配置模块（系统管理员）：故障类型、维修办法等可自定义字典
"""
from flask import Blueprint, render_template, request
from modules.helpers import get_db, permission_required, login_required, success_response, error_response, log_action
import config

bp = Blueprint('dict_config', __name__)


@bp.route('/dict_manage')
@permission_required('manage_dict')
def page():
    return render_template('dict_manage.html')


@bp.route('/api/dict_types')
@login_required
def api_types():
    db = get_db()
    rows = db.execute('SELECT * FROM dict_types ORDER BY id').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/dict_types', methods=['POST'])
@permission_required('manage_dict')
def api_add_type():
    data = request.get_json()
    code = data.get('type_code', '').strip()
    name = data.get('type_name', '').strip()
    if not code or not name:
        return error_response('编码和名称为必填项')
    db = get_db()
    if db.execute('SELECT id FROM dict_types WHERE type_code = ?', (code,)).fetchone():
        return error_response('字典编码已存在')
    db.execute('INSERT INTO dict_types (type_code, type_name, description) VALUES (?, ?, ?)',
               (code, name, data.get('description', '')))
    db.commit()
    log_action('新增字典类型', f'新增字典 {name}({code})', 'dict_type')
    return success_response(msg='添加成功')


@bp.route('/api/dict_items/<int:type_id>')
@login_required
def api_items(type_id):
    db = get_db()
    rows = db.execute('SELECT * FROM dict_items WHERE type_id = ? ORDER BY sort_order, id', (type_id,)).fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/dict_by_code/<code>')
@login_required
def api_items_by_code(code):
    db = get_db()
    dtype = db.execute('SELECT id FROM dict_types WHERE type_code = ?', (code,)).fetchone()
    if not dtype:
        return success_response([])
    rows = db.execute('SELECT * FROM dict_items WHERE type_id = ? AND enabled = 1 ORDER BY sort_order, id',
                      (dtype['id'],)).fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/dict_items', methods=['POST'])
@permission_required('manage_dict')
def api_add_item():
    data = request.get_json()
    type_id = data.get('type_id')
    value = data.get('item_value', '').strip()
    if not type_id or not value:
        return error_response('类型和值为必填项')
    db = get_db()
    db.execute('INSERT INTO dict_items (type_id, item_value, sort_order, enabled) VALUES (?, ?, ?, 1)',
               (type_id, value, data.get('sort_order', 0)))
    db.commit()
    log_action('新增字典项', f'字典类型#{type_id} 新增项: {value}', 'dict_item')
    return success_response(msg='添加成功')


@bp.route('/api/dict_items/<int:iid>', methods=['PUT'])
@permission_required('manage_dict')
def api_update_item(iid):
    data = request.get_json()
    db = get_db()
    db.execute('UPDATE dict_items SET item_value=?, sort_order=?, enabled=? WHERE id=?',
               (data.get('item_value', ''), data.get('sort_order', 0), data.get('enabled', 1), iid))
    db.commit()
    log_action('编辑字典项', f'编辑字典项 #{iid}', 'dict_item', iid)
    return success_response(msg='更新成功')


@bp.route('/api/dict_items/<int:iid>', methods=['DELETE'])
@permission_required('manage_dict')
def api_delete_item(iid):
    db = get_db()
    db.execute('DELETE FROM dict_items WHERE id = ?', (iid,))
    db.commit()
    log_action('删除字典项', f'删除字典项 #{iid}', 'dict_item', iid)
    return success_response(msg='已删除')
