"""
资产盘点模块
支持创建盘点任务、按部门盘点、逐项核查、生成盘点报告
"""
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, session, send_file
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action,
                             send_notification_to_perm)
import config

bp = Blueprint('inventory', __name__)


@bp.route('/inventory')
@permission_required('manage_assets')
def page():
    return render_template('inventory.html')


def _gen_task_code(db):
    today = datetime.now().strftime('%Y%m%d')
    prefix = f'PD-{today}-'
    count = db.execute("SELECT COUNT(*) FROM inventory_tasks WHERE task_code LIKE ?",
                       (f'{prefix}%',)).fetchone()[0]
    return f'{prefix}{count + 1:03d}'


@bp.route('/api/inventory/tasks')
@permission_required('manage_assets')
def api_tasks():
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)

    count = db.execute('SELECT COUNT(*) FROM inventory_tasks').fetchone()[0]
    rows = db.execute('''
        SELECT t.*, u.real_name as creator_name, d.name as scope_dept_name
        FROM inventory_tasks t
        LEFT JOIN users u ON t.created_by = u.id
        LEFT JOIN departments d ON t.scope_dept_id = d.id
        ORDER BY t.started_at DESC
        LIMIT ? OFFSET ?
    ''', (limit, (page_num - 1) * limit)).fetchall()
    return table_response([dict(r) for r in rows], count)


@bp.route('/api/inventory/tasks', methods=['POST'])
@permission_required('manage_assets')
def api_create_task():
    data = request.get_json()
    task_name = data.get('task_name', '').strip()
    if not task_name:
        return error_response('请填写盘点任务名称')

    scope_type = data.get('scope_type', 'all')
    scope_dept_id = data.get('scope_dept_id') or None

    db = get_db()
    code = _gen_task_code(db)

    db.execute('''
        INSERT INTO inventory_tasks (task_name, task_code, scope_type, scope_dept_id, created_by, remarks)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (task_name, code, scope_type, scope_dept_id, session['user_id'], data.get('remarks', '')))

    task_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]

    # 根据范围生成盘点记录
    if scope_type == 'department' and scope_dept_id:
        assets = db.execute("SELECT id, status FROM assets WHERE department_id = ? AND status != '报废'",
                            (scope_dept_id,)).fetchall()
    else:
        assets = db.execute("SELECT id, status FROM assets WHERE status != '报废'").fetchall()

    for a in assets:
        db.execute('''
            INSERT INTO inventory_records (task_id, asset_id, expected_status)
            VALUES (?, ?, ?)
        ''', (task_id, a['id'], a['status']))

    db.commit()
    log_action('创建盘点任务', f'盘点任务 {code}，共 {len(assets)} 项资产', 'inventory', task_id)
    send_notification_to_perm('manage_assets', '新盘点任务',
                              f'盘点任务 {code} 已创建，共 {len(assets)} 项资产待盘点',
                              'todo', 'inventory', task_id)
    return success_response({'task_id': task_id, 'task_code': code, 'asset_count': len(assets)},
                            msg=f'盘点任务创建成功，共 {len(assets)} 项资产')


@bp.route('/api/inventory/tasks/<int:tid>')
@permission_required('manage_assets')
def api_task_detail(tid):
    db = get_db()
    task = db.execute('''
        SELECT t.*, u.real_name as creator_name, d.name as scope_dept_name
        FROM inventory_tasks t
        LEFT JOIN users u ON t.created_by = u.id
        LEFT JOIN departments d ON t.scope_dept_id = d.id
        WHERE t.id = ?
    ''', (tid,)).fetchone()
    if not task:
        return error_response('任务不存在')

    # 统计
    total = db.execute('SELECT COUNT(*) FROM inventory_records WHERE task_id = ?', (tid,)).fetchone()[0]
    checked = db.execute("SELECT COUNT(*) FROM inventory_records WHERE task_id = ? AND check_result != '未盘'",
                         (tid,)).fetchone()[0]
    normal = db.execute("SELECT COUNT(*) FROM inventory_records WHERE task_id = ? AND check_result = '正常'",
                        (tid,)).fetchone()[0]
    abnormal = db.execute("SELECT COUNT(*) FROM inventory_records WHERE task_id = ? AND check_result = '异常'",
                          (tid,)).fetchone()[0]
    lost = db.execute("SELECT COUNT(*) FROM inventory_records WHERE task_id = ? AND check_result = '盘亏'",
                      (tid,)).fetchone()[0]

    result = dict(task)
    result['stats'] = {
        'total': total, 'checked': checked, 'unchecked': total - checked,
        'normal': normal, 'abnormal': abnormal, 'lost': lost,
        'progress': round(checked / total * 100, 1) if total > 0 else 0
    }
    return success_response(result)


@bp.route('/api/inventory/tasks/<int:tid>/records')
@permission_required('manage_assets')
def api_task_records(tid):
    db = get_db()
    page_num = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    result_filter = request.args.get('check_result', '')

    where = ['ir.task_id = ?']
    params = [tid]
    if result_filter:
        where.append('ir.check_result = ?')
        params.append(result_filter)

    where_sql = ' AND '.join(where)
    count = db.execute(f'SELECT COUNT(*) FROM inventory_records ir WHERE {where_sql}', params).fetchone()[0]
    rows = db.execute(f'''
        SELECT ir.*, a.asset_code, a.brand_model, a.location, a.status as current_status,
               d.name as dept_name, u.real_name as user_name,
               cu.real_name as checker_name,
               pc.name as category1_name, cc.name as category2_name
        FROM inventory_records ir
        JOIN assets a ON ir.asset_id = a.id
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN users cu ON ir.checked_by = cu.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE {where_sql}
        ORDER BY ir.check_result = '未盘' DESC, a.asset_code
        LIMIT ? OFFSET ?
    ''', params + [limit, (page_num - 1) * limit]).fetchall()
    return table_response([dict(r) for r in rows], count)


@bp.route('/api/inventory/records/<int:rid>/check', methods=['POST'])
@permission_required('manage_assets')
def api_check_record(rid):
    data = request.get_json()
    check_result = data.get('check_result', '')
    if check_result not in ('正常', '异常', '盘亏'):
        return error_response('无效的盘点结果')

    db = get_db()
    record = db.execute('SELECT * FROM inventory_records WHERE id = ?', (rid,)).fetchone()
    if not record:
        return error_response('记录不存在')

    db.execute('''
        UPDATE inventory_records
        SET check_result = ?, actual_status = ?, checked_by = ?,
            checked_at = CURRENT_TIMESTAMP, remarks = ?
        WHERE id = ?
    ''', (check_result, data.get('actual_status', ''), session['user_id'],
          data.get('remarks', ''), rid))
    db.commit()
    return success_response(msg='盘点结果已提交')


@bp.route('/api/inventory/records/batch_check', methods=['POST'])
@permission_required('manage_assets')
def api_batch_check():
    data = request.get_json()
    record_ids = data.get('record_ids', [])
    check_result = data.get('check_result', '')
    if not record_ids or check_result not in ('正常', '异常', '盘亏'):
        return error_response('参数不完整')

    db = get_db()
    placeholders = ','.join('?' * len(record_ids))
    db.execute(f'''
        UPDATE inventory_records
        SET check_result = ?, checked_by = ?, checked_at = CURRENT_TIMESTAMP
        WHERE id IN ({placeholders})
    ''', [check_result, session['user_id']] + record_ids)
    db.commit()
    return success_response(msg=f'已批量标记 {len(record_ids)} 项为{check_result}')


@bp.route('/api/inventory/tasks/<int:tid>/finish', methods=['POST'])
@permission_required('manage_assets')
def api_finish_task(tid):
    db = get_db()
    task = db.execute('SELECT * FROM inventory_tasks WHERE id = ?', (tid,)).fetchone()
    if not task:
        return error_response('任务不存在')
    if task['status'] != '进行中':
        return error_response('该任务已结束')

    db.execute("UPDATE inventory_tasks SET status = '已完成', finished_at = CURRENT_TIMESTAMP WHERE id = ?", (tid,))
    db.commit()
    log_action('结束盘点任务', f'盘点任务 {task["task_code"]} 已完成', 'inventory', tid)
    return success_response(msg='盘点任务已结束')


@bp.route('/api/inventory/tasks/<int:tid>/export')
@permission_required('manage_assets')
def api_export(tid):
    from openpyxl import Workbook
    db = get_db()
    task = db.execute('SELECT * FROM inventory_tasks WHERE id = ?', (tid,)).fetchone()
    if not task:
        return error_response('任务不存在')

    rows = db.execute('''
        SELECT ir.*, a.asset_code, a.brand_model, a.location, a.status as current_status,
               d.name as dept_name, u.real_name as user_name,
               cu.real_name as checker_name,
               pc.name as category1_name, cc.name as category2_name
        FROM inventory_records ir
        JOIN assets a ON ir.asset_id = a.id
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN users cu ON ir.checked_by = cu.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE ir.task_id = ?
        ORDER BY a.asset_code
    ''', (tid,)).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = '盘点报告'
    ws.append(['资产编号', '设备分类', '品牌型号', '存放位置', '使用人', '所属部门',
               '账面状态', '实际状态', '盘点结果', '盘点人', '盘点时间', '备注'])
    for r in rows:
        cat = (r['category1_name'] or '') + (' / ' + r['category2_name'] if r['category2_name'] else '')
        ws.append([r['asset_code'], cat, r['brand_model'] or '', r['location'] or '',
                   r['user_name'] or '', r['dept_name'] or '',
                   r['expected_status'] or '', r['actual_status'] or '',
                   r['check_result'], r['checker_name'] or '', r['checked_at'] or '',
                   r['remarks'] or ''])

    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出盘点报告', f'导出盘点任务 {task["task_code"]} 报告', 'inventory', tid)
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True,
                     download_name=f'盘点报告_{task["task_code"]}_{datetime.now().strftime("%Y%m%d")}.xlsx')
