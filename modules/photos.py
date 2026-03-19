"""
资产照片管理模块
"""
import os
import uuid
from flask import Blueprint, request, send_from_directory, session
from modules.helpers import (get_db, login_required, success_response,
                             error_response, log_action, allowed_file, get_config)
import config

bp = Blueprint('photos', __name__)


@bp.route('/api/photos/<int:asset_id>')
@login_required
def api_list(asset_id):
    db = get_db()
    rows = db.execute('''
        SELECT p.*, u.real_name as uploader_name
        FROM asset_photos p
        LEFT JOIN users u ON p.uploaded_by = u.id
        WHERE p.asset_id = ?
        ORDER BY p.created_at
    ''', (asset_id,)).fetchall()
    return success_response([dict(r) for r in rows])


@bp.route('/api/photos/upload', methods=['POST'])
@login_required
def api_upload():
    asset_id = request.form.get('asset_id')
    photo_type = request.form.get('photo_type', '其他')
    if not asset_id:
        return error_response('缺少资产ID')

    db = get_db()
    asset = db.execute('SELECT asset_code FROM assets WHERE id = ?', (asset_id,)).fetchone()
    if not asset:
        return error_response('资产不存在')

    max_photos = int(get_config('max_photos', '5'))
    current = db.execute('SELECT COUNT(*) FROM asset_photos WHERE asset_id = ?', (asset_id,)).fetchone()[0]
    if current >= max_photos:
        return error_response(f'最多上传 {max_photos} 张照片')

    if 'file' not in request.files:
        return error_response('请选择照片')
    f = request.files['file']
    if not f or not f.filename or not allowed_file(f.filename):
        return error_response('不支持的文件格式')

    max_size = int(get_config('max_photo_size_mb', '5')) * 1024 * 1024
    f.seek(0, 2)
    size = f.tell()
    f.seek(0)
    if size > max_size:
        return error_response(f'文件大小超过限制（最大 {get_config("max_photo_size_mb", "5")}MB）')

    asset_code = asset['asset_code']
    photo_dir = os.path.join(config.PHOTO_FOLDER, asset_code)
    os.makedirs(photo_dir, exist_ok=True)

    existing = os.listdir(photo_dir) if os.path.exists(photo_dir) else []
    next_num = len(existing) + 1
    ext = f.filename.rsplit('.', 1)[1].lower()
    filename = f'{next_num}.{ext}'
    filepath = os.path.join(photo_dir, filename)
    f.save(filepath)

    rel_path = f'{asset_code}/{filename}'
    db.execute('''
        INSERT INTO asset_photos (asset_id, photo_type, file_path, file_name, uploaded_by)
        VALUES (?, ?, ?, ?, ?)
    ''', (asset_id, photo_type, rel_path, filename, session.get('user_id')))
    db.commit()
    log_action('上传照片', f'资产 {asset_code} 上传照片 {filename}', 'photo', asset_id)
    return success_response({'path': rel_path}, msg='上传成功')


@bp.route('/api/photos/<int:photo_id>', methods=['DELETE'])
@login_required
def api_delete(photo_id):
    db = get_db()
    photo = db.execute('SELECT * FROM asset_photos WHERE id = ?', (photo_id,)).fetchone()
    if not photo:
        return error_response('照片不存在')

    filepath = os.path.join(config.PHOTO_FOLDER, photo['file_path'])
    if os.path.exists(filepath):
        os.remove(filepath)

    db.execute('DELETE FROM asset_photos WHERE id = ?', (photo_id,))
    db.commit()
    log_action('删除照片', f'删除照片 {photo["file_path"]}', 'photo', photo_id)
    return success_response(msg='已删除')


@bp.route('/assets_photos/<path:filename>')
def serve_photo(filename):
    return send_from_directory(config.PHOTO_FOLDER, filename)


@bp.route('/uploads/<filename>')
def serve_upload(filename):
    return send_from_directory(config.UPLOAD_FOLDER, filename)
