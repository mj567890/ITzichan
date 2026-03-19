"""
部门管理模块（系统管理员）
"""
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action)
import config

bp = Blueprint('departments', __name__)


@bp.route('/dept_manage')
@permission_required('manage_departments')
def page():
    return render_template('dept_manage.html')


# ========== 部门 CRUD ==========
def _build_dept_tree(rows, parent_id=0):
    nodes = []
    for r in rows:
        if r['parent_id'] == parent_id:
            node = {
                'id': r['id'], 'title': r['name'],
                'parent_id': r['parent_id'],
                'dept_type': r['type_name'] or '',
                'contact_person': r['contact_person'] or '',
                'contact_phone': r['contact_phone'] or '',
                'children': _build_dept_tree(rows, r['id'])
            }
            nodes.append(node)
    return nodes


@bp.route('/api/departments/tree')
@login_required
def api_tree():
    db = get_db()
    rows = db.execute('''
        SELECT d.*, dt.name as type_name
        FROM departments d
        LEFT JOIN department_types dt ON d.dept_type_id = dt.id
        ORDER BY d.sort_order, d.id
    ''').fetchall()
    tree = _build_dept_tree([dict(r) for r in rows])
    return success_response(tree)


@bp.route('/api/departments')
@login_required
def api_flat_list():
    db = get_db()
    rows = db.execute('''
        SELECT d.*, dt.name as type_name
        FROM departments d
        LEFT JOIN department_types dt ON d.dept_type_id = dt.id
        ORDER BY d.sort_order, d.id
    ''').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/departments', methods=['POST'])
@permission_required('manage_departments')
def api_add():
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return error_response('部门名称不能为空')
    db = get_db()
    db.execute('''
        INSERT INTO departments (name, parent_id, dept_type_id, contact_person, contact_phone, sort_order)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (name, data.get('parent_id', 0), data.get('dept_type_id') or None,
          data.get('contact_person', ''), data.get('contact_phone', ''), data.get('sort_order', 0)))
    db.commit()
    log_action('新增部门', f'新增部门 {name}', 'department')
    return success_response(msg='部门添加成功')


@bp.route('/api/departments/<int:did>', methods=['PUT'])
@permission_required('manage_departments')
def api_update(did):
    data = request.get_json()
    db = get_db()
    db.execute('''
        UPDATE departments SET name=?, parent_id=?, dept_type_id=?,
               contact_person=?, contact_phone=?, sort_order=?
        WHERE id=?
    ''', (data.get('name', ''), data.get('parent_id', 0), data.get('dept_type_id') or None,
          data.get('contact_person', ''), data.get('contact_phone', ''), data.get('sort_order', 0), did))
    db.commit()
    log_action('编辑部门', f'编辑部门 #{did}', 'department', did)
    return success_response(msg='更新成功')


@bp.route('/api/departments/<int:did>', methods=['DELETE'])
@permission_required('manage_departments')
def api_delete(did):
    db = get_db()
    child = db.execute('SELECT id FROM departments WHERE parent_id = ?', (did,)).fetchone()
    if child:
        return error_response('该部门下有子部门，无法删除')
    asset = db.execute('SELECT id FROM assets WHERE department_id = ?', (did,)).fetchone()
    if asset:
        return error_response('该部门下有关联资产，无法删除')
    dept = db.execute('SELECT name FROM departments WHERE id = ?', (did,)).fetchone()
    db.execute('DELETE FROM departments WHERE id = ?', (did,))
    db.commit()
    log_action('删除部门', f'删除部门 {dept["name"] if dept else did}', 'department', did)
    return success_response(msg='已删除')


# ========== 部门类型 ==========
@bp.route('/api/department_types')
@login_required
def api_types():
    db = get_db()
    rows = db.execute('SELECT * FROM department_types ORDER BY sort_order, id').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/department_types', methods=['POST'])
@permission_required('manage_departments')
def api_add_type():
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return error_response('类型名称不能为空')
    db = get_db()
    db.execute('INSERT INTO department_types (name, sort_order) VALUES (?, ?)',
               (name, data.get('sort_order', 0)))
    db.commit()
    log_action('新增部门类型', f'新增类型 {name}', 'department_type')
    return success_response(msg='添加成功')


@bp.route('/api/department_types/<int:tid>', methods=['DELETE'])
@permission_required('manage_departments')
def api_delete_type(tid):
    db = get_db()
    used = db.execute('SELECT id FROM departments WHERE dept_type_id = ?', (tid,)).fetchone()
    if used:
        return error_response('该类型已被使用，无法删除')
    db.execute('DELETE FROM department_types WHERE id = ?', (tid,))
    db.commit()
    log_action('删除部门类型', f'删除部门类型 #{tid}', 'department_type', tid)
    return success_response(msg='已删除')


# ========== 部门导入导出 ==========
@bp.route('/api/departments/import', methods=['POST'])
@permission_required('import_departments')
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
        # 列: 部门名称, 上级部门名称, 部门类型, 联系人, 联系电话, 排序
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            if not row[0]:
                continue
            name = str(row[0]).strip()
            parent_id = 0
            if row[1]:
                parent = db.execute('SELECT id FROM departments WHERE name = ?',
                                    (str(row[1]).strip(),)).fetchone()
                if parent:
                    parent_id = parent['id']
                else:
                    errors.append(f'第{idx}行: 上级部门"{row[1]}"不存在')
                    continue
            dept_type_id = None
            if row[2]:
                dt = db.execute('SELECT id FROM department_types WHERE name = ?',
                                (str(row[2]).strip(),)).fetchone()
                if dt:
                    dept_type_id = dt['id']
            try:
                db.execute('''INSERT INTO departments (name, parent_id, dept_type_id,
                              contact_person, contact_phone, sort_order)
                              VALUES (?, ?, ?, ?, ?, ?)''',
                           (name, parent_id, dept_type_id,
                            str(row[3] or '').strip(), str(row[4] or '').strip(),
                            int(row[5] or 0)))
                ok += 1
            except Exception as e:
                errors.append(f'第{idx}行: {e}')
        db.commit()
        log_action('批量导入部门', f'导入 {ok} 个部门', 'department')
        return success_response({'success': ok, 'errors': errors}, f'成功导入 {ok} 个部门')
    except Exception as e:
        return error_response(f'解析失败: {e}')


@bp.route('/api/departments/export')
@permission_required('manage_departments')
def api_export():
    from openpyxl import Workbook
    db = get_db()
    rows = db.execute('''
        SELECT d.*, dt.name as type_name,
               pd.name as parent_name
        FROM departments d
        LEFT JOIN department_types dt ON d.dept_type_id = dt.id
        LEFT JOIN departments pd ON d.parent_id = pd.id
        ORDER BY d.sort_order, d.id
    ''').fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = '部门列表'
    ws.append(['部门名称', '上级部门', '部门类型', '联系人', '联系电话', '排序'])
    for r in rows:
        ws.append([r['name'], r['parent_name'] or '', r['type_name'] or '',
                   r['contact_person'] or '', r['contact_phone'] or '', r['sort_order']])
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出部门', f'导出 {len(rows)} 个部门', 'department')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'部门列表_{datetime.now().strftime("%Y%m%d")}.xlsx')
