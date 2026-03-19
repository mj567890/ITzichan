"""
个人资产 / 个人报修模块
"""
import os
import uuid
from datetime import datetime
from flask import Blueprint, render_template, request, session
from modules.helpers import (get_db, login_required, success_response, error_response,
                             table_response, log_action, allowed_file, get_config,
                             send_notification_to_perm, get_current_user)
import config

bp = Blueprint('my_assets', __name__)


@bp.route('/my_assets')
@login_required
def page():
    return render_template('my_assets.html')


@bp.route('/api/my_assets')
@login_required
def api_list():
    db = get_db()
    rows = db.execute('''
        SELECT a.*, d.name as dept_name,
               pc.name as category1_name, cc.name as category2_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE a.user_id = ?
        ORDER BY a.created_at DESC
    ''', (session['user_id'],)).fetchall()
    return table_response([dict(r) for r in rows])


@bp.route('/api/my_repairs')
@login_required
def api_my_repairs():
    db = get_db()
    rows = db.execute('''
        SELECT r.*, a.asset_code, 
               pc.name as category1_name, cc.name as category2_name,
               rec.repair_result, rec.repair_person, rec.damage_reason
        FROM repair_requests r
        JOIN assets a ON r.asset_id = a.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        LEFT JOIN repair_records rec ON rec.repair_request_id = r.id
        WHERE r.applicant_id = ?
        ORDER BY r.created_at DESC
    ''', (session['user_id'],)).fetchall()
    return table_response([dict(r) for r in rows])


@bp.route('/api/change_request', methods=['POST'])
@login_required
def api_change_request():
    data = request.get_json()
    asset_id = data.get('asset_id')
    change_type = data.get('change_type', '')
    if not asset_id or not change_type:
        return error_response('请填写完整信息')

    db = get_db()
    asset = db.execute('SELECT * FROM assets WHERE id = ? AND user_id = ?',
                       (asset_id, session['user_id'])).fetchone()
    if not asset:
        return error_response('资产不存在或不属于您')

    db.execute('''
        INSERT INTO change_requests (asset_id, applicant_id, change_type,
                                     receiver_name, receiver_id, new_department_id,
                                     new_location, remarks)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (asset_id, session['user_id'], change_type,
          data.get('receiver_name', ''), data.get('receiver_id') or None,
          data.get('new_department_id') or None,
          data.get('new_location', ''), data.get('remarks', '')))
    db.commit()
    log_action('提交变动申请', f'资产 {asset["asset_code"]} 申请{change_type}', 'asset', asset_id)
    user = get_current_user()
    send_notification_to_perm('manage_assets', '新资产变动申请',
                              f'{user["real_name"]} 申请{change_type}资产 {asset["asset_code"]}，请审批',
                              'todo', 'change_request', asset_id)
    return success_response(msg='申请提交成功')


def _generate_repair_code(db):
    today = datetime.now().strftime('%Y%m%d')
    prefix = f'BX-{today}-'
    count = db.execute("SELECT COUNT(*) FROM repair_requests WHERE repair_code LIKE ?",
                       (f'{prefix}%',)).fetchone()[0]
    return f'{prefix}{count + 1:03d}'


@bp.route('/api/repair_request', methods=['POST'])
@login_required
def api_repair_request():
    asset_id = request.form.get('asset_id')
    fault_description = request.form.get('fault_description', '').strip()
    if not asset_id or not fault_description:
        return error_response('请选择资产并填写故障描述')

    # 处理照片
    photo_path = ''
    if 'photo' in request.files:
        f = request.files['photo']
        if f and f.filename and allowed_file(f.filename):
            ext = f.filename.rsplit('.', 1)[1].lower()
            fname = f"{uuid.uuid4().hex}.{ext}"
            os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
            f.save(os.path.join(config.UPLOAD_FOLDER, fname))
            photo_path = fname

    db = get_db()
    code = _generate_repair_code(db)
    db.execute('''
        INSERT INTO repair_requests (repair_code, asset_id, applicant_id,
                                     fault_description, fault_time, photo_path, contact_phone)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (code, asset_id, session['user_id'], fault_description,
          request.form.get('fault_time', ''), photo_path, request.form.get('contact_phone', '')))
    db.commit()
    log_action('提交报修', f'报修单号 {code}', 'repair', code)
    user = get_current_user()
    asset = db.execute('SELECT * FROM assets WHERE id = ?', (asset_id,)).fetchone()
    dept_ids = [asset['department_id']] if asset and asset['department_id'] else None
    send_notification_to_perm('approve_dept_repair', '新报修单待审批',
                              f'{user["real_name"]} 提交了报修单 {code}，请进行部门审批',
                              'todo', 'repair', code, dept_ids=dept_ids)
    return success_response({'repair_code': code}, msg='报修提交成功')
