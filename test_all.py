"""
全量功能验证测试
"""
import sys
import json


def run_tests():
    from app import create_app
    app = create_app()
    client = app.test_client()
    passed = 0
    failed = 0
    errors = []

    def check(name, condition):
        nonlocal passed, failed
        if condition:
            passed += 1
            print(f'  [PASS] {name}')
        else:
            failed += 1
            errors.append(name)
            print(f'  [FAIL] {name}')

    print('=' * 60)
    print('IT资产管理系统 - 全量功能验证测试')
    print('=' * 60)

    # 1. 登录页面
    print('\n--- 认证模块 ---')
    r = client.get('/login')
    check('登录页面加载', r.status_code == 200)
    check('登录页包含CSRF', '_csrf_token' in r.get_data(as_text=True))

    # 获取 CSRF token
    import re
    html = r.get_data(as_text=True)
    csrf_match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    csrf_token = csrf_match.group(1) if csrf_match else ''
    check('CSRF token 生成', len(csrf_token) > 0)

    # 登录 - 错误密码
    r = client.post('/login', data={'username': 'operator1', 'password': 'wrong', '_csrf_token': csrf_token}, follow_redirects=True)
    check('错误密码登录拒绝', r.status_code == 200 and '错误' in r.get_data(as_text=True))

    # 登录 - 正确密码
    r = client.get('/login')
    html = r.get_data(as_text=True)
    csrf_match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    csrf_token = csrf_match.group(1) if csrf_match else ''
    r = client.post('/login', data={'username': 'operator1', 'password': '123456', '_csrf_token': csrf_token}, follow_redirects=True)
    check('正确密码登录成功', r.status_code == 200)

    # 2. 首页看板
    print('\n--- 首页看板 ---')
    r = client.get('/')
    check('首页加载', r.status_code == 200)

    r = client.get('/api/dashboard')
    data = json.loads(r.data)
    check('看板统计API', data.get('code') == 0)
    check('看板包含资产总数', 'total_assets' in data.get('data', {}))
    check('看板包含维修趋势', 'repair_trends' in data.get('data', {}))
    check('看板包含预警统计', 'warranty_alerts' in data.get('data', {}))

    r = client.get('/api/dashboard/todos')
    data = json.loads(r.data)
    check('待办事项API', data.get('code') == 0)

    # 3. 全局搜索
    print('\n--- 全局搜索 ---')
    r = client.get('/api/search?q=PC')
    data = json.loads(r.data)
    check('全局搜索API', data.get('code') == 0)
    check('搜索返回结果', isinstance(data.get('data'), list))

    # 4. 资产管理
    print('\n--- 资产管理 ---')
    r = client.get('/asset_manage')
    check('资产管理页面', r.status_code == 200)

    r = client.get('/api/assets?page=1&limit=10')
    data = json.loads(r.data)
    check('资产列表API', data.get('code') == 0)
    check('资产数据非空', data.get('count', 0) > 0)

    # 资产时间线
    r = client.get('/api/assets/1/timeline')
    data = json.loads(r.data)
    check('资产时间线API', data.get('code') == 0)

    # 5. 变动审批
    print('\n--- 变动审批 ---')
    r = client.get('/api/change_requests')
    data = json.loads(r.data)
    check('变动申请列表API', data.get('code') == 0)

    # 6. 维修工单
    print('\n--- 维修工单 ---')
    r = client.get('/repair_orders')
    check('维修工单页面', r.status_code == 200)

    r = client.get('/api/repair_orders?page=1&limit=10')
    data = json.loads(r.data)
    check('维修工单列表API', data.get('code') == 0)

    # 费用统计
    r = client.get('/api/repair_orders/cost_stats')
    data = json.loads(r.data)
    check('维修费用统计API', data.get('code') == 0)
    check('费用统计含趋势', 'trends' in data.get('data', {}))
    check('费用统计含部门', 'by_dept' in data.get('data', {}))

    # 7. 通知
    print('\n--- 通知模块 ---')
    r = client.get('/notifications')
    check('通知页面', r.status_code == 200)

    r = client.get('/api/notifications/unread_count')
    data = json.loads(r.data)
    check('未读通知数API', data.get('code') == 0)

    r = client.get('/api/notifications?page=1&limit=10')
    data = json.loads(r.data)
    check('通知列表API', data.get('code') == 0)

    # 8. 资产盘点
    print('\n--- 资产盘点 ---')
    r = client.get('/inventory')
    check('盘点页面', r.status_code == 200)

    r = client.get('/api/inventory/tasks')
    data = json.loads(r.data)
    check('盘点任务列表API', data.get('code') == 0)

    # 9. 预警
    print('\n--- 资产预警 ---')
    r = client.get('/api/alerts/expiring')
    data = json.loads(r.data)
    check('预警资产列表API', data.get('code') == 0)

    r = client.get('/api/alerts/summary')
    data = json.loads(r.data)
    check('预警汇总API', data.get('code') == 0)

    # 10. QR Code
    print('\n--- 二维码标签 ---')
    r = client.get('/api/qrcode/asset/1')
    check('单个QR码生成', r.status_code == 200 and 'image' in (r.content_type or ''))

    r = client.get('/api/qrcode/label/1')
    check('标签QR码生成', r.status_code == 200 and r.content_type == 'image/png')

    # 11. 导出
    print('\n--- 导出功能 ---')
    r = client.get('/api/assets/export')
    check('Excel导出', r.status_code == 200)

    r = client.get('/api/assets/export_pdf')
    check('PDF导出', r.status_code == 200 and 'pdf' in r.content_type)

    # 12. 批量操作API (不执行实际变更，只验证端点存在)
    print('\n--- 批量操作 ---')
    r = client.post('/api/assets/batch_status', json={'ids': [], 'status': '在用'})
    data = json.loads(r.data)
    check('批量状态变更API存在', r.status_code == 200)

    r = client.post('/api/assets/batch_transfer', json={'ids': []})
    data = json.loads(r.data)
    check('批量调拨API存在', r.status_code == 200)

    r = client.post('/api/assets/batch_delete', json={'ids': []})
    data = json.loads(r.data)
    check('批量删除API存在', r.status_code == 200)

    # 13. 修改密码页面
    print('\n--- 其他页面 ---')
    r = client.get('/change_password')
    check('修改密码页面', r.status_code == 200)
    check('修改密码含CSRF', '_csrf_token' in r.get_data(as_text=True))

    # 14. 错误页面
    r = client.get('/nonexistent_page')
    check('404页面', r.status_code == 404)

    # 15. 登出
    r = client.get('/logout', follow_redirects=True)
    check('登出成功', r.status_code == 200)

    # 登出后访问受保护页面
    r = client.get('/asset_manage')
    check('登出后重定向登录', r.status_code == 302)

    # ===== 管理员功能测试 =====
    print('\n--- 管理员功能 ---')
    r = client.get('/login')
    html = r.get_data(as_text=True)
    csrf_match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    csrf_token = csrf_match.group(1) if csrf_match else ''
    r = client.post('/login', data={'username': 'sysadmin', 'password': 'Admin@2026', '_csrf_token': csrf_token}, follow_redirects=True)
    check('系统管理员登录', r.status_code == 200)

    r = client.get('/dept_manage')
    check('部门管理页面', r.status_code == 200)

    r = client.get('/category_manage')
    check('分类管理页面', r.status_code == 200)

    r = client.get('/system_config')
    check('系统配置页面', r.status_code == 200)

    r = client.get('/role_manage')
    check('角色权限页面', r.status_code == 200)

    client.get('/logout')

    # 安全管理员
    r = client.get('/login')
    html = r.get_data(as_text=True)
    csrf_match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    csrf_token = csrf_match.group(1) if csrf_match else ''
    r = client.post('/login', data={'username': 'secadmin', 'password': 'Admin@2026', '_csrf_token': csrf_token}, follow_redirects=True)
    check('安全管理员登录', r.status_code == 200)

    r = client.get('/user_manage')
    check('用户管理页面', r.status_code == 200)
    client.get('/logout')

    # 审计管理员
    r = client.get('/login')
    html = r.get_data(as_text=True)
    csrf_match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    csrf_token = csrf_match.group(1) if csrf_match else ''
    r = client.post('/login', data={'username': 'auditor', 'password': 'Admin@2026', '_csrf_token': csrf_token}, follow_redirects=True)
    check('审计管理员登录', r.status_code == 200)

    r = client.get('/audit_log')
    check('审计日志页面', r.status_code == 200)
    client.get('/logout')

    # ===== 结果汇总 =====
    print('\n' + '=' * 60)
    total = passed + failed
    print(f'测试结果: {passed}/{total} 通过, {failed} 失败')
    if errors:
        print('失败项:')
        for e in errors:
            print(f'  - {e}')
    else:
        print('所有测试通过!')
    print('=' * 60)
    return failed == 0


if __name__ == '__main__':
    success = run_tests()
    sys.exit(0 if success else 1)
