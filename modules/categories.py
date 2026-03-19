"""
设备分类管理模块（系统管理员）
"""
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file
from modules.helpers import (get_db, permission_required, login_required,
                             success_response, error_response, log_action)
import config

bp = Blueprint('categories', __name__)


@bp.route('/category_manage')
@permission_required('manage_categories')
def page():
    return render_template('category_manage.html')


def _build_cat_tree(rows, parent_id=0):
    nodes = []
    for r in rows:
        if r['parent_id'] == parent_id:
            node = {'id': r['id'], 'title': r['name'], 'parent_id': r['parent_id'],
                    'children': _build_cat_tree(rows, r['id'])}
            nodes.append(node)
    return nodes


@bp.route('/api/categories/tree')
@login_required
def api_tree():
    db = get_db()
    rows = db.execute('SELECT * FROM device_categories ORDER BY sort_order, id').fetchall()
    return success_response(_build_cat_tree([dict(r) for r in rows]))


@bp.route('/api/categories')
@login_required
def api_flat():
    db = get_db()
    rows = db.execute('SELECT * FROM device_categories ORDER BY sort_order, id').fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/categories', methods=['POST'])
@permission_required('manage_categories')
def api_add():
    data = request.get_json()
    name = data.get('name', '').strip()
    if not name:
        return error_response('分类名称不能为空')
    db = get_db()
    db.execute('INSERT INTO device_categories (name, parent_id, sort_order) VALUES (?, ?, ?)',
               (name, data.get('parent_id', 0), data.get('sort_order', 0)))
    db.commit()
    log_action('新增设备分类', f'新增分类 {name}', 'category')
    return success_response(msg='添加成功')


@bp.route('/api/categories/<int:cid>', methods=['PUT'])
@permission_required('manage_categories')
def api_update(cid):
    data = request.get_json()
    db = get_db()
    db.execute('UPDATE device_categories SET name=?, sort_order=? WHERE id=?',
               (data.get('name', ''), data.get('sort_order', 0), cid))
    db.commit()
    log_action('编辑设备分类', f'编辑分类 #{cid}', 'category', cid)
    return success_response(msg='更新成功')


@bp.route('/api/categories/<int:cid>', methods=['DELETE'])
@permission_required('manage_categories')
def api_delete(cid):
    db = get_db()
    child = db.execute('SELECT id FROM device_categories WHERE parent_id = ?', (cid,)).fetchone()
    if child:
        return error_response('该分类下有子分类，无法删除')
    asset = db.execute('SELECT id FROM assets WHERE category_id = ?', (cid,)).fetchone()
    if asset:
        return error_response('该分类下有关联资产，无法删除')
    cat = db.execute('SELECT name FROM device_categories WHERE id = ?', (cid,)).fetchone()
    db.execute('DELETE FROM device_categories WHERE id = ?', (cid,))
    db.commit()
    log_action('删除设备分类', f'删除分类 {cat["name"] if cat else cid}', 'category', cid)
    return success_response(msg='已删除')


# ========== 分类导入导出 ==========
@bp.route('/api/categories/import', methods=['POST'])
@permission_required('import_categories')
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
        # 列: 分类名称, 上级分类名称, 排序
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            if not row[0]:
                continue
            name = str(row[0]).strip()
            parent_id = 0
            if row[1]:
                parent = db.execute('SELECT id FROM device_categories WHERE name = ?',
                                    (str(row[1]).strip(),)).fetchone()
                if parent:
                    parent_id = parent['id']
                else:
                    errors.append(f'第{idx}行: 上级分类"{row[1]}"不存在')
                    continue
            try:
                db.execute('INSERT INTO device_categories (name, parent_id, sort_order) VALUES (?, ?, ?)',
                           (name, parent_id, int(row[2] or 0)))
                ok += 1
            except Exception as e:
                errors.append(f'第{idx}行: {e}')
        db.commit()
        log_action('批量导入分类', f'导入 {ok} 个分类', 'category')
        return success_response({'success': ok, 'errors': errors}, f'成功导入 {ok} 个分类')
    except Exception as e:
        return error_response(f'解析失败: {e}')


@bp.route('/api/categories/export')
@permission_required('manage_categories')
def api_export():
    from openpyxl import Workbook
    db = get_db()
    rows = db.execute('''
        SELECT c.*, pc.name as parent_name
        FROM device_categories c
        LEFT JOIN device_categories pc ON c.parent_id = pc.id
        ORDER BY c.sort_order, c.id
    ''').fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = '设备分类'
    ws.append(['分类名称', '上级分类', '排序'])
    for r in rows:
        ws.append([r['name'], r['parent_name'] or '', r['sort_order']])
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出分类', f'导出 {len(rows)} 个分类', 'category')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'设备分类_{datetime.now().strftime("%Y%m%d")}.xlsx')
