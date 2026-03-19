"""
折旧管理模块
计算资产折旧计划、批量计算折旧、部门汇总、折旧明细导出
"""
import math
from datetime import datetime
from io import BytesIO
from flask import Blueprint, render_template, request, send_file
from modules.helpers import (get_db, permission_required, success_response,
                             error_response, table_response, log_action)

bp = Blueprint('depreciation', __name__)


# ============================================================
# 折旧计算核心函数
# ============================================================
def calc_straight_line(purchase_price, residual_rate, useful_life_years):
    """直线法：每年折旧额 = (原值 - 残值) / 使用年限"""
    depreciable_base = purchase_price * (1 - residual_rate)
    annual = depreciable_base / useful_life_years if useful_life_years > 0 else 0
    residual_value = purchase_price * residual_rate
    schedule = []
    accumulated = 0.0
    for year in range(1, useful_life_years + 1):
        accumulated += annual
        # 确保净值不低于残值
        net_value = purchase_price - accumulated
        if net_value < residual_value:
            # 最后一年调整折旧额
            annual_adj = annual - (residual_value - net_value)
            accumulated = purchase_price - residual_value
            net_value = residual_value
            schedule.append({
                'year': year,
                'depreciation_amount': round(annual_adj, 2),
                'accumulated_depreciation': round(accumulated, 2),
                'net_value': round(net_value, 2)
            })
        else:
            schedule.append({
                'year': year,
                'depreciation_amount': round(annual, 2),
                'accumulated_depreciation': round(accumulated, 2),
                'net_value': round(net_value, 2)
            })
    return schedule


def calc_sum_of_years(purchase_price, residual_rate, useful_life_years):
    """年数总和法：第N年折旧额 = 可折旧基数 * 剩余年限 / 年数总和"""
    depreciable_base = purchase_price * (1 - residual_rate)
    residual_value = purchase_price * residual_rate
    sum_of_years = useful_life_years * (useful_life_years + 1) / 2
    schedule = []
    accumulated = 0.0
    for year in range(1, useful_life_years + 1):
        remaining = useful_life_years - year + 1
        annual = depreciable_base * remaining / sum_of_years
        accumulated += annual
        net_value = purchase_price - accumulated
        if net_value < residual_value:
            annual_adj = annual - (residual_value - net_value)
            accumulated = purchase_price - residual_value
            net_value = residual_value
            schedule.append({
                'year': year,
                'depreciation_amount': round(annual_adj, 2),
                'accumulated_depreciation': round(accumulated, 2),
                'net_value': round(net_value, 2)
            })
        else:
            schedule.append({
                'year': year,
                'depreciation_amount': round(annual, 2),
                'accumulated_depreciation': round(accumulated, 2),
                'net_value': round(net_value, 2)
            })
    return schedule


def calc_period_depreciation(purchase_price, residual_rate, useful_life_years,
                             depreciation_method, start_date_str, period_year, period_month=None):
    """
    计算指定期间的折旧额、累计折旧和净值。
    period_month 为 None 时按年计算，否则按月计算。
    返回 (depreciation_amount, accumulated_depreciation, net_value)
    """
    if not start_date_str:
        return 0, 0, purchase_price

    depreciable_base = purchase_price * (1 - residual_rate)
    residual_value = purchase_price * residual_rate

    # 解析折旧开始日期
    try:
        start_date = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
    except (ValueError, TypeError):
        try:
            start_date = datetime.strptime(start_date_str[:7], '%Y-%m')
        except (ValueError, TypeError):
            return 0, 0, purchase_price

    start_year = start_date.year
    start_month = start_date.month

    if depreciation_method == '年数总和法':
        schedule = calc_sum_of_years(purchase_price, residual_rate, useful_life_years)
    else:
        schedule = calc_straight_line(purchase_price, residual_rate, useful_life_years)

    if period_month:
        # 按月：计算从折旧开始到指定年月共经过了多少个月
        months_elapsed = (period_year - start_year) * 12 + (period_month - start_month) + 1
        if months_elapsed <= 0:
            return 0, 0, purchase_price

        total_months = useful_life_years * 12
        if months_elapsed > total_months:
            months_elapsed = total_months

        # 按月分摊：在年数总和法和直线法中，逐年分配到月
        accumulated = 0.0
        current_period_amount = 0.0
        month_counter = 0
        for entry in schedule:
            monthly = entry['depreciation_amount'] / 12
            for m in range(12):
                month_counter += 1
                if month_counter > months_elapsed:
                    break
                accumulated += monthly
                if month_counter == months_elapsed:
                    current_period_amount = monthly
            if month_counter >= months_elapsed:
                break

        net_value = purchase_price - accumulated
        if net_value < residual_value:
            accumulated = purchase_price - residual_value
            net_value = residual_value
        return (round(current_period_amount, 2),
                round(accumulated, 2),
                round(net_value, 2))
    else:
        # 按年：计算到该年末的累计折旧
        year_index = period_year - start_year
        if start_month > 1:
            # 如果不是1月开始，第一年不算完整，年份从下一年算起
            year_index = period_year - start_year
        if year_index < 0:
            return 0, 0, purchase_price
        if year_index >= len(schedule):
            year_index = len(schedule) - 1

        entry = schedule[year_index]
        return (entry['depreciation_amount'],
                entry['accumulated_depreciation'],
                entry['net_value'])


# ============================================================
# 页面路由
# ============================================================
@bp.route('/depreciation')
@permission_required('view_depreciation')
def page():
    return render_template('depreciation.html')


# ============================================================
# API: 单资产折旧计划表
# ============================================================
@bp.route('/api/depreciation/schedule/<int:asset_id>')
@permission_required('view_depreciation')
def api_schedule(asset_id):
    db = get_db()
    asset = db.execute('''
        SELECT a.id, a.asset_code, a.brand_model, a.purchase_price,
               a.useful_life_years, a.residual_rate, a.depreciation_method,
               a.depreciation_start_date, d.name as dept_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        WHERE a.id = ?
    ''', (asset_id,)).fetchone()
    if not asset:
        return error_response('资产不存在')

    price = asset['purchase_price'] or 0
    years = asset['useful_life_years'] or 0
    rate = asset['residual_rate'] if asset['residual_rate'] is not None else 0.05
    method = asset['depreciation_method'] or '直线法'

    if price <= 0 or years <= 0:
        return error_response('该资产未设置购入价格或使用年限，无法计算折旧')

    if method == '年数总和法':
        schedule = calc_sum_of_years(price, rate, years)
    else:
        schedule = calc_straight_line(price, rate, years)

    return success_response({
        'asset': {
            'id': asset['id'],
            'asset_code': asset['asset_code'],
            'brand_model': asset['brand_model'] or '',
            'purchase_price': price,
            'useful_life_years': years,
            'residual_rate': rate,
            'depreciation_method': method,
            'depreciation_start_date': asset['depreciation_start_date'] or '',
            'dept_name': asset['dept_name'] or ''
        },
        'schedule': schedule
    })


# ============================================================
# API: 按资产编号/名称搜索资产
# ============================================================
@bp.route('/api/depreciation/search_asset')
@permission_required('view_depreciation')
def api_search_asset():
    keyword = request.args.get('keyword', '').strip()
    if not keyword:
        return error_response('请输入搜索关键词')

    db = get_db()
    rows = db.execute('''
        SELECT a.id, a.asset_code, a.brand_model, a.purchase_price,
               a.useful_life_years, a.residual_rate, a.depreciation_method,
               a.depreciation_start_date, d.name as dept_name
        FROM assets a
        LEFT JOIN departments d ON a.department_id = d.id
        WHERE a.asset_code LIKE ? OR a.brand_model LIKE ?
        ORDER BY a.asset_code
        LIMIT 20
    ''', (f'%{keyword}%', f'%{keyword}%')).fetchall()

    return success_response([dict(r) for r in rows])


# ============================================================
# API: 批量计算折旧
# ============================================================
@bp.route('/api/depreciation/calculate', methods=['POST'])
@permission_required('manage_depreciation')
def api_calculate():
    data = request.get_json()
    period_year = data.get('period_year')
    period_month = data.get('period_month')

    if not period_year:
        return error_response('请指定计算年份')

    try:
        period_year = int(period_year)
    except (ValueError, TypeError):
        return error_response('年份格式不正确')

    if period_month:
        try:
            period_month = int(period_month)
            if period_month < 1 or period_month > 12:
                return error_response('月份须为1-12')
        except (ValueError, TypeError):
            return error_response('月份格式不正确')

    db = get_db()

    # 查询所有符合条件的资产
    assets = db.execute('''
        SELECT id, purchase_price, useful_life_years, residual_rate,
               depreciation_method, depreciation_start_date
        FROM assets
        WHERE purchase_price > 0 AND useful_life_years > 0
    ''').fetchall()

    count = 0
    for asset in assets:
        price = asset['purchase_price']
        years = asset['useful_life_years']
        rate = asset['residual_rate'] if asset['residual_rate'] is not None else 0.05
        method = asset['depreciation_method'] or '直线法'
        start_date = asset['depreciation_start_date']

        dep_amount, acc_dep, net_val = calc_period_depreciation(
            price, rate, years, method, start_date, period_year, period_month
        )

        # INSERT OR REPLACE（利用 UNIQUE(asset_id, period_year, period_month) 约束）
        db.execute('''
            INSERT OR REPLACE INTO depreciation_records
                (asset_id, period_year, period_month, depreciation_amount,
                 accumulated_depreciation, net_value, method)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (asset['id'], period_year, period_month, dep_amount, acc_dep, net_val, method))
        count += 1

    db.commit()
    period_label = f'{period_year}年' + (f'{period_month}月' if period_month else '')
    log_action('批量折旧计算', f'计算周期 {period_label}，处理 {count} 项资产', 'depreciation')
    return success_response({'count': count}, f'已完成 {count} 项资产的折旧计算')


# ============================================================
# API: 部门汇总
# ============================================================
@bp.route('/api/depreciation/summary')
@permission_required('view_depreciation')
def api_summary():
    db = get_db()
    period_year = request.args.get('period_year', '')

    # 基本查询：按部门汇总资产原值
    base_sql = '''
        SELECT d.id as department_id, d.name as dept_name,
               COUNT(a.id) as asset_count,
               COALESCE(SUM(a.purchase_price), 0) as total_original_value
        FROM departments d
        LEFT JOIN assets a ON a.department_id = d.id AND a.purchase_price > 0
        GROUP BY d.id, d.name
        HAVING asset_count > 0
        ORDER BY total_original_value DESC
    '''
    dept_rows = db.execute(base_sql).fetchall()

    result = []
    total_original = 0.0
    total_accumulated = 0.0
    total_net = 0.0

    for dept in dept_rows:
        dept_id = dept['department_id']
        original = dept['total_original_value'] or 0

        # 查该部门资产的累计折旧
        if period_year:
            acc_row = db.execute('''
                SELECT COALESCE(SUM(dr.accumulated_depreciation), 0) as total_acc
                FROM depreciation_records dr
                JOIN assets a ON dr.asset_id = a.id
                WHERE a.department_id = ? AND dr.period_year = ?
            ''', (dept_id, period_year)).fetchone()
        else:
            # 没有指定年份，取每个资产最新一条记录的累计折旧
            acc_row = db.execute('''
                SELECT COALESCE(SUM(dr.accumulated_depreciation), 0) as total_acc
                FROM depreciation_records dr
                JOIN assets a ON dr.asset_id = a.id
                WHERE a.department_id = ?
                  AND dr.id IN (
                      SELECT MAX(dr2.id) FROM depreciation_records dr2
                      WHERE dr2.asset_id = a.id
                  )
            ''', (dept_id,)).fetchone()

        acc = acc_row['total_acc'] if acc_row else 0
        net = original - acc
        if net < 0:
            net = 0

        result.append({
            'department_id': dept_id,
            'dept_name': dept['dept_name'],
            'asset_count': dept['asset_count'],
            'total_original_value': round(original, 2),
            'total_accumulated_depreciation': round(acc, 2),
            'total_net_value': round(net, 2)
        })

        total_original += original
        total_accumulated += acc
        total_net += net

    return success_response({
        'list': result,
        'totals': {
            'total_original_value': round(total_original, 2),
            'total_accumulated_depreciation': round(total_accumulated, 2),
            'total_net_value': round(total_net, 2)
        }
    })


# ============================================================
# API: 折旧明细（分页）
# ============================================================
@bp.route('/api/depreciation/records')
@permission_required('view_depreciation')
def api_records():
    db = get_db()
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    dept_id = request.args.get('department_id', '')
    period_year = request.args.get('period_year', '')
    keyword = request.args.get('keyword', '')

    where = ['1=1']
    params = []

    if dept_id:
        where.append('a.department_id = ?')
        params.append(dept_id)
    if period_year:
        where.append('dr.period_year = ?')
        params.append(period_year)
    if keyword:
        where.append('(a.asset_code LIKE ? OR a.brand_model LIKE ?)')
        params.extend([f'%{keyword}%', f'%{keyword}%'])

    where_sql = ' AND '.join(where)

    count = db.execute(f'''
        SELECT COUNT(*) FROM depreciation_records dr
        JOIN assets a ON dr.asset_id = a.id
        LEFT JOIN departments d ON a.department_id = d.id
        WHERE {where_sql}
    ''', params).fetchone()[0]

    rows = db.execute(f'''
        SELECT dr.*, a.asset_code, a.brand_model, a.purchase_price,
               a.useful_life_years, a.depreciation_method, d.name as dept_name
        FROM depreciation_records dr
        JOIN assets a ON dr.asset_id = a.id
        LEFT JOIN departments d ON a.department_id = d.id
        WHERE {where_sql}
        ORDER BY dr.period_year DESC, dr.period_month DESC, a.asset_code
        LIMIT ? OFFSET ?
    ''', params + [limit, (page - 1) * limit]).fetchall()

    return table_response([dict(r) for r in rows], count)


# ============================================================
# API: 导出折旧汇总 Excel
# ============================================================
@bp.route('/api/depreciation/export')
@permission_required('view_depreciation')
def api_export():
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

    db = get_db()
    period_year = request.args.get('period_year', '')

    # 获取折旧明细数据
    where = ['1=1']
    params = []
    if period_year:
        where.append('dr.period_year = ?')
        params.append(period_year)
    where_sql = ' AND '.join(where)

    rows = db.execute(f'''
        SELECT dr.period_year, dr.period_month, dr.depreciation_amount,
               dr.accumulated_depreciation, dr.net_value, dr.method,
               a.asset_code, a.brand_model, a.purchase_price,
               a.useful_life_years, d.name as dept_name
        FROM depreciation_records dr
        JOIN assets a ON dr.asset_id = a.id
        LEFT JOIN departments d ON a.department_id = d.id
        WHERE {where_sql}
        ORDER BY d.name, a.asset_code, dr.period_year, dr.period_month
    ''', params).fetchall()

    wb = Workbook()

    # Sheet1: 折旧明细
    ws1 = wb.active
    ws1.title = '折旧明细'
    header_font = Font(bold=True, size=11)
    header_fill = PatternFill(start_color='D9E1F2', end_color='D9E1F2', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )

    headers = ['资产编号', '品牌型号', '所属部门', '原值', '使用年限',
               '折旧方法', '计算年份', '计算月份', '本期折旧', '累计折旧', '净值']
    ws1.append(headers)
    for cell in ws1[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    for r in rows:
        ws1.append([
            r['asset_code'], r['brand_model'] or '', r['dept_name'] or '',
            round(r['purchase_price'] or 0, 2), r['useful_life_years'] or 0,
            r['method'] or '', r['period_year'],
            r['period_month'] if r['period_month'] else '',
            round(r['depreciation_amount'], 2),
            round(r['accumulated_depreciation'], 2),
            round(r['net_value'], 2)
        ])

    # 设置列宽
    col_widths = [15, 25, 15, 12, 10, 12, 10, 10, 12, 12, 12]
    for i, w in enumerate(col_widths, 1):
        ws1.column_dimensions[chr(64 + i)].width = w

    # Sheet2: 部门汇总
    ws2 = wb.create_sheet('部门汇总')
    headers2 = ['部门名称', '资产数量', '原值合计', '累计折旧', '净值']
    ws2.append(headers2)
    for cell in ws2[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    dept_sql = '''
        SELECT d.name as dept_name, COUNT(a.id) as asset_count,
               COALESCE(SUM(a.purchase_price), 0) as total_original
        FROM departments d
        LEFT JOIN assets a ON a.department_id = d.id AND a.purchase_price > 0
        GROUP BY d.id, d.name
        HAVING asset_count > 0
        ORDER BY total_original DESC
    '''
    dept_rows = db.execute(dept_sql).fetchall()

    for dept in dept_rows:
        dept_name = dept['dept_name']
        original = dept['total_original'] or 0
        if period_year:
            acc_row = db.execute('''
                SELECT COALESCE(SUM(dr.accumulated_depreciation), 0) as total_acc
                FROM depreciation_records dr
                JOIN assets a ON dr.asset_id = a.id
                LEFT JOIN departments d ON a.department_id = d.id
                WHERE d.name = ? AND dr.period_year = ?
            ''', (dept_name, period_year)).fetchone()
        else:
            acc_row = db.execute('''
                SELECT COALESCE(SUM(dr.accumulated_depreciation), 0) as total_acc
                FROM depreciation_records dr
                JOIN assets a ON dr.asset_id = a.id
                LEFT JOIN departments d ON a.department_id = d.id
                WHERE d.name = ?
                  AND dr.id IN (
                      SELECT MAX(dr2.id) FROM depreciation_records dr2
                      WHERE dr2.asset_id = a.id
                  )
            ''', (dept_name,)).fetchone()
        acc = acc_row['total_acc'] if acc_row else 0
        net = original - acc
        if net < 0:
            net = 0
        ws2.append([dept_name, dept['asset_count'], round(original, 2), round(acc, 2), round(net, 2)])

    col_widths2 = [20, 12, 15, 15, 15]
    for i, w in enumerate(col_widths2, 1):
        ws2.column_dimensions[chr(64 + i)].width = w

    out = BytesIO()
    wb.save(out)
    out.seek(0)

    year_label = period_year if period_year else '全部'
    log_action('导出折旧报表', f'导出折旧报表（{year_label}年）', 'depreciation')
    return send_file(out, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True,
                     download_name=f'折旧报表_{datetime.now().strftime("%Y%m%d")}.xlsx')
