"""
系统配置模块（系统管理员）：校名配置、全局参数、数据备份恢复
"""
import os
import shutil
import zipfile
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file
from modules.helpers import get_db, permission_required, success_response, error_response, log_action
import config

bp = Blueprint('system_config', __name__)


@bp.route('/system_config')
@permission_required('manage_system_config')
def page():
    return render_template('system_config.html')


@bp.route('/api/config')
@permission_required('manage_system_config')
def api_get():
    db = get_db()
    rows = db.execute('SELECT * FROM system_config ORDER BY id').fetchall()
    result = {}
    for r in rows:
        result[r['config_key']] = {'value': r['config_value'], 'desc': r['description']}
    return success_response(result)


@bp.route('/api/config', methods=['POST'])
@permission_required('manage_system_config')
def api_update():
    data = request.get_json()
    db = get_db()
    for key, value in data.items():
        db.execute('UPDATE system_config SET config_value = ? WHERE config_key = ?', (str(value), key))
    db.commit()
    log_action('修改系统配置', f'修改配置项: {", ".join(data.keys())}', 'config')
    return success_response(msg='配置已保存')


@bp.route('/api/backup', methods=['POST'])
@permission_required('backup_restore')
def api_backup():
    os.makedirs(config.BACKUP_FOLDER, exist_ok=True)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_name = f'backup_{ts}.zip'
    backup_path = os.path.join(config.BACKUP_FOLDER, backup_name)

    try:
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            if os.path.exists(config.DATABASE):
                zf.write(config.DATABASE, 'assets.db')
            if os.path.exists(config.PHOTO_FOLDER):
                for root, dirs, files in os.walk(config.PHOTO_FOLDER):
                    for f in files:
                        fp = os.path.join(root, f)
                        arcname = os.path.relpath(fp, config.BASE_DIR)
                        zf.write(fp, arcname)
            if os.path.exists(config.UPLOAD_FOLDER):
                for root, dirs, files in os.walk(config.UPLOAD_FOLDER):
                    for f in files:
                        fp = os.path.join(root, f)
                        arcname = os.path.relpath(fp, config.BASE_DIR)
                        zf.write(fp, arcname)

        size = os.path.getsize(backup_path)
        log_action('数据备份', f'备份文件: {backup_name}，大小: {size // 1024}KB', 'backup')
        return success_response({'filename': backup_name, 'size': size}, msg='备份成功')
    except Exception as e:
        return error_response(f'备份失败: {e}')


@bp.route('/api/backups')
@permission_required('backup_restore')
def api_list_backups():
    os.makedirs(config.BACKUP_FOLDER, exist_ok=True)
    files = []
    for f in sorted(os.listdir(config.BACKUP_FOLDER), reverse=True):
        if f.endswith('.zip'):
            fp = os.path.join(config.BACKUP_FOLDER, f)
            files.append({
                'filename': f,
                'size': os.path.getsize(fp),
                'created_at': datetime.fromtimestamp(os.path.getmtime(fp)).strftime('%Y-%m-%d %H:%M:%S')
            })
    return success_response(files)


@bp.route('/api/backups/<filename>/download')
@permission_required('backup_restore')
def api_download_backup(filename):
    fp = os.path.join(config.BACKUP_FOLDER, filename)
    if not os.path.exists(fp):
        return error_response('备份文件不存在')
    return send_file(fp, as_attachment=True, download_name=filename)


@bp.route('/api/restore', methods=['POST'])
@permission_required('backup_restore')
def api_restore():
    if 'file' not in request.files:
        return error_response('请选择备份文件')
    file = request.files['file']
    if not file.filename.endswith('.zip'):
        return error_response('仅支持 .zip 备份文件')

    try:
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_zip = os.path.join(tmpdir, 'restore.zip')
            file.save(tmp_zip)
            with zipfile.ZipFile(tmp_zip, 'r') as zf:
                zf.extractall(tmpdir)

            tmp_db = os.path.join(tmpdir, 'assets.db')
            if os.path.exists(tmp_db):
                from flask import g
                db = g.pop('db', None)
                if db:
                    db.close()
                shutil.copy2(tmp_db, config.DATABASE)

            tmp_photos = os.path.join(tmpdir, 'assets_photos')
            if os.path.exists(tmp_photos):
                if os.path.exists(config.PHOTO_FOLDER):
                    shutil.rmtree(config.PHOTO_FOLDER)
                shutil.copytree(tmp_photos, config.PHOTO_FOLDER)

            tmp_uploads = os.path.join(tmpdir, 'uploads')
            if os.path.exists(tmp_uploads):
                if os.path.exists(config.UPLOAD_FOLDER):
                    shutil.rmtree(config.UPLOAD_FOLDER)
                shutil.copytree(tmp_uploads, config.UPLOAD_FOLDER)

        log_action('数据恢复', f'从备份 {file.filename} 恢复数据', 'backup')
        return success_response(msg='恢复成功，请刷新页面')
    except Exception as e:
        return error_response(f'恢复失败: {e}')
