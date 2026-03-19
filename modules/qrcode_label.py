"""
二维码资产标签模块
生成单个/批量二维码标签，支持在线预览和打印
"""
import io
import qrcode
from flask import Blueprint, request, send_file, session
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, log_action)
import config

bp = Blueprint('qrcode_label', __name__)


def _gen_qr_image(data_str, box_size=10, border=2):
    """生成二维码PIL Image"""
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=box_size, border=border)
    qr.add_data(data_str)
    qr.make(fit=True)
    return qr.make_image(fill_color='black', back_color='white')


@bp.route('/api/qrcode/asset/<int:aid>')
@login_required
def api_single(aid):
    """生成单个资产二维码图片"""
    db = get_db()
    asset = db.execute('SELECT asset_code FROM assets WHERE id = ?', (aid,)).fetchone()
    if not asset:
        return error_response('资产不存在')

    # 二维码内容：资产编号
    qr_data = asset['asset_code']
    img = _gen_qr_image(qr_data)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png',
                     download_name=f'QR_{asset["asset_code"]}.png')


@bp.route('/api/qrcode/label/<int:aid>')
@login_required
def api_label(aid):
    """生成带资产信息的标签图（含二维码+文字）"""
    from PIL import Image, ImageDraw, ImageFont
    db = get_db()
    asset = db.execute('''
        SELECT a.*, d.name as dept_name,
               pc.name as category1_name, cc.name as category2_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE a.id = ?
    ''', (aid,)).fetchone()
    if not asset:
        return error_response('资产不存在')

    # 生成二维码
    qr_img = _gen_qr_image(asset['asset_code'], box_size=6, border=1)
    qr_w, qr_h = qr_img.size

    # 标签尺寸: 400 x 200
    label_w, label_h = 400, 200
    label = Image.new('RGB', (label_w, label_h), 'white')
    draw = ImageDraw.Draw(label)

    # 粘贴二维码到左侧
    qr_resized = qr_img.resize((160, 160))
    label.paste(qr_resized, (10, 20))

    # 右侧文字信息
    try:
        font = ImageFont.truetype('simhei.ttf', 14)
        font_small = ImageFont.truetype('simhei.ttf', 12)
        font_title = ImageFont.truetype('simhei.ttf', 16)
    except (OSError, IOError):
        font = ImageFont.load_default()
        font_small = font
        font_title = font

    x_text = 180
    draw.text((x_text, 15), '资产标签', fill='black', font=font_title)
    draw.line([(x_text, 35), (label_w - 10, 35)], fill='#333', width=1)

    cat = (asset['category1_name'] or '') + ('/' + asset['category2_name'] if asset['category2_name'] else '')
    lines = [
        f"编号: {asset['asset_code']}",
        f"分类: {cat or '-'}",
        f"型号: {asset['brand_model'] or '-'}",
        f"部门: {asset['dept_name'] or '-'}",
        f"位置: {asset['location'] or '-'}",
    ]
    y = 42
    for line in lines:
        text = line[:22] + '...' if len(line) > 22 else line
        draw.text((x_text, y), text, fill='black', font=font_small)
        y += 22

    # 底部边框
    draw.rectangle([(0, 0), (label_w - 1, label_h - 1)], outline='#ccc', width=1)

    buf = io.BytesIO()
    label.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png',
                     download_name=f'Label_{asset["asset_code"]}.png')


@bp.route('/api/qrcode/batch', methods=['POST'])
@permission_required('manage_assets')
def api_batch():
    """批量生成二维码标签（返回ZIP包）"""
    import zipfile
    from PIL import Image, ImageDraw, ImageFont

    data = request.get_json()
    asset_ids = data.get('asset_ids', [])
    if not asset_ids:
        return error_response('请选择至少一项资产')
    if len(asset_ids) > 100:
        return error_response('单次最多生成100个标签')

    db = get_db()
    placeholders = ','.join('?' * len(asset_ids))
    assets = db.execute(f'''
        SELECT a.*, d.name as dept_name,
               pc.name as category1_name, cc.name as category2_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE a.id IN ({placeholders})
    ''', asset_ids).fetchall()

    try:
        font = ImageFont.truetype('simhei.ttf', 14)
        font_small = ImageFont.truetype('simhei.ttf', 12)
        font_title = ImageFont.truetype('simhei.ttf', 16)
    except (OSError, IOError):
        font = ImageFont.load_default()
        font_small = font
        font_title = font

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for asset in assets:
            qr_img = _gen_qr_image(asset['asset_code'], box_size=6, border=1)
            label_w, label_h = 400, 200
            label = Image.new('RGB', (label_w, label_h), 'white')
            draw = ImageDraw.Draw(label)
            qr_resized = qr_img.resize((160, 160))
            label.paste(qr_resized, (10, 20))

            x_text = 180
            draw.text((x_text, 15), '资产标签', fill='black', font=font_title)
            draw.line([(x_text, 35), (label_w - 10, 35)], fill='#333', width=1)

            cat = (asset['category1_name'] or '') + ('/' + asset['category2_name'] if asset['category2_name'] else '')
            lines = [
                f"编号: {asset['asset_code']}",
                f"分类: {cat or '-'}",
                f"型号: {asset['brand_model'] or '-'}",
                f"部门: {asset['dept_name'] or '-'}",
                f"位置: {asset['location'] or '-'}",
            ]
            y = 42
            for line in lines:
                text = line[:22] + '...' if len(line) > 22 else line
                draw.text((x_text, y), text, fill='black', font=font_small)
                y += 22
            draw.rectangle([(0, 0), (label_w - 1, label_h - 1)], outline='#ccc', width=1)

            img_buf = io.BytesIO()
            label.save(img_buf, format='PNG')
            zf.writestr(f'{asset["asset_code"]}.png', img_buf.getvalue())

    zip_buf.seek(0)
    log_action('批量生成二维码', f'生成 {len(assets)} 个资产标签', 'asset')
    return send_file(zip_buf, mimetype='application/zip',
                     as_attachment=True, download_name='asset_labels.zip')
