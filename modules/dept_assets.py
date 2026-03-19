"""
部门资产模块（部门资产员、部门领导）
"""
import os
import uuid
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, session, send_file
from modules.helpers import (get_db, permission_required, login_required, success_response,
                             error_response, table_response, log_action,
                             get_managed_dept_ids, allowed_file, get_current_user)
import config

bp = Blueprint('dept_assets', __name__)


@bp.route('/dept_assets')
@permission_required('view_dept_assets')
def page():
    return render_template('dept_assets.html')


@bp.route('/api/dept_assets')
@permission_required('view_dept_assets')
def api_list():
    db = get_db()
    user = get_current_user()
    dept_ids = get_managed_dept_ids(user)
    if not dept_ids:
        return table_response([])

    placeholders = ','.join('?' * len(dept_ids))
    rows = db.execute(f'''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as category1_name, cc.name as category2_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE a.department_id IN ({placeholders})
        ORDER BY a.asset_code
    ''', dept_ids).fetchall()
    return table_response([dict(r) for r in rows])


@bp.route('/api/dept_assets/export')
@permission_required('export_dept_assets')
def api_export():
    from openpyxl import Workbook
    db = get_db()
    user = get_current_user()
    dept_ids = get_managed_dept_ids(user)
    if not dept_ids:
        return error_response('无部门数据')
    placeholders = ','.join('?' * len(dept_ids))
    rows = db.execute(f'''
        SELECT a.*, d.name as dept_name, u.real_name as user_name,
               pc.name as cat1, cc.name as cat2
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        LEFT JOIN users u ON a.user_id = u.id
        LEFT JOIN device_categories cc ON a.category_id = cc.id
        LEFT JOIN device_categories pc ON cc.parent_id = pc.id
        WHERE a.department_id IN ({placeholders})
        ORDER BY a.asset_code
    ''', dept_ids).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = '部门资产清单'
    ws.append(['资产编号', '一级分类', '二级分类', '品牌型号', '位置', '状态', '使用人', '部门', '购入日期', '备注'])
    for r in rows:
        ws.append([r['asset_code'], r['cat1'] or '', r['cat2'] or '', r['brand_model'],
                   r['location'], r['status'], r['user_name'] or '', r['dept_name'] or '',
                   r['purchase_date'], r['remarks']])
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    log_action('导出部门资产', f'导出 {len(rows)} 条部门资产', 'asset')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'部门资产_{datetime.now().strftime("%Y%m%d")}.xlsx')
