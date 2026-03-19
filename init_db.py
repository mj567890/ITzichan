"""
数据库初始化脚本 - 创建表结构 + 插入示例数据
运行: python init_db.py
"""
import sqlite3
import os
import json
from werkzeug.security import generate_password_hash
import config

DATABASE = config.DATABASE


def init_db():
    if os.path.exists(DATABASE):
        os.remove(DATABASE)
        print("[OK] 已删除旧数据库")

    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()

    # ======================== 表结构 ========================

    c.execute('''CREATE TABLE system_config (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        config_key TEXT NOT NULL UNIQUE,
        config_value TEXT,
        description TEXT
    )''')

    c.execute('''CREATE TABLE department_types (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        sort_order INTEGER DEFAULT 0
    )''')

    c.execute('''CREATE TABLE departments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        parent_id INTEGER DEFAULT 0,
        dept_type_id INTEGER,
        contact_person TEXT,
        contact_phone TEXT,
        sort_order INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (dept_type_id) REFERENCES department_types(id)
    )''')

    c.execute('''CREATE TABLE device_categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        parent_id INTEGER DEFAULT 0,
        sort_order INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE dict_types (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type_code TEXT NOT NULL UNIQUE,
        type_name TEXT NOT NULL,
        description TEXT
    )''')

    c.execute('''CREATE TABLE dict_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type_id INTEGER NOT NULL,
        item_value TEXT NOT NULL,
        sort_order INTEGER DEFAULT 0,
        enabled INTEGER DEFAULT 1,
        FOREIGN KEY (type_id) REFERENCES dict_types(id)
    )''')

    # ---------- 权限系统 ----------
    c.execute('''CREATE TABLE permissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        perm_code TEXT NOT NULL UNIQUE,
        perm_name TEXT NOT NULL,
        perm_group TEXT
    )''')

    c.execute('''CREATE TABLE roles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role_code TEXT NOT NULL UNIQUE,
        role_name TEXT NOT NULL,
        description TEXT,
        is_system INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE role_permissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role_id INTEGER NOT NULL,
        permission_id INTEGER NOT NULL,
        FOREIGN KEY (role_id) REFERENCES roles(id),
        FOREIGN KEY (permission_id) REFERENCES permissions(id),
        UNIQUE(role_id, permission_id)
    )''')

    # ---------- 用户 ----------
    c.execute('''CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        real_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role_id INTEGER NOT NULL,
        department_id INTEGER,
        phone TEXT,
        email TEXT,
        status INTEGER DEFAULT 1,
        must_change_password INTEGER DEFAULT 1,
        managed_dept_ids TEXT,
        login_type TEXT DEFAULT 'local',
        cas_uid TEXT,
        login_fail_count INTEGER DEFAULT 0,
        locked_until TIMESTAMP,
        last_login_at TIMESTAMP,
        last_login_ip TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (role_id) REFERENCES roles(id),
        FOREIGN KEY (department_id) REFERENCES departments(id)
    )''')

    # ---------- 资产 ----------
    c.execute('''CREATE TABLE assets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_code TEXT NOT NULL UNIQUE,
        category_id INTEGER NOT NULL,
        brand_model TEXT,
        location TEXT,
        status TEXT NOT NULL DEFAULT '在用',
        user_id INTEGER,
        department_id INTEGER,
        purchase_date TEXT,
        warranty_expire_date TEXT,
        expected_retire_date TEXT,
        remarks TEXT,
        serial_number TEXT,
        ip_address TEXT,
        mac_address TEXT,
        os_info TEXT,
        cpu_info TEXT,
        memory_info TEXT,
        disk_info TEXT,
        hostname TEXT,
        purchase_price REAL DEFAULT 0,
        supplier_id INTEGER,
        useful_life_years INTEGER,
        residual_rate REAL DEFAULT 0.05,
        depreciation_method TEXT DEFAULT '直线法',
        depreciation_start_date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (category_id) REFERENCES device_categories(id),
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (department_id) REFERENCES departments(id),
        FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
    )''')

    c.execute('''CREATE TABLE asset_photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        photo_type TEXT,
        file_path TEXT NOT NULL,
        file_name TEXT,
        uploaded_by INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (uploaded_by) REFERENCES users(id)
    )''')

    c.execute('''CREATE TABLE change_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        applicant_id INTEGER NOT NULL,
        change_type TEXT NOT NULL,
        receiver_name TEXT,
        receiver_id INTEGER,
        new_department_id INTEGER,
        new_location TEXT,
        remarks TEXT,
        status TEXT NOT NULL DEFAULT '待审批',
        reject_reason TEXT,
        dept_approver_id INTEGER,
        dept_approved_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        processed_at TIMESTAMP,
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (applicant_id) REFERENCES users(id),
        FOREIGN KEY (receiver_id) REFERENCES users(id),
        FOREIGN KEY (new_department_id) REFERENCES departments(id)
    )''')

    # ---------- 报修（多级审批） ----------
    c.execute('''CREATE TABLE repair_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        repair_code TEXT NOT NULL UNIQUE,
        asset_id INTEGER NOT NULL,
        applicant_id INTEGER NOT NULL,
        fault_description TEXT NOT NULL,
        fault_time TEXT,
        photo_path TEXT,
        contact_phone TEXT,
        status TEXT NOT NULL DEFAULT '待部门审批',
        reject_reason TEXT,
        assigned_to TEXT,
        dept_approver_id INTEGER,
        dept_approved_at TIMESTAMP,
        center_approver_id INTEGER,
        center_approved_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        processed_at TIMESTAMP,
        sla_level TEXT,
        response_deadline TEXT,
        resolve_deadline TEXT,
        responded_at TEXT,
        sla_status TEXT DEFAULT '正常',
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (applicant_id) REFERENCES users(id),
        FOREIGN KEY (dept_approver_id) REFERENCES users(id),
        FOREIGN KEY (center_approver_id) REFERENCES users(id)
    )''')

    c.execute('''CREATE TABLE repair_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        repair_request_id INTEGER,
        asset_id INTEGER,
        repair_person TEXT NOT NULL,
        damage_reason TEXT,
        repair_method TEXT,
        repair_result TEXT,
        repair_time TEXT,
        materials_used TEXT,
        repair_cost REAL DEFAULT 0,
        photo_path TEXT,
        created_by INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (repair_request_id) REFERENCES repair_requests(id),
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (created_by) REFERENCES users(id)
    )''')

    c.execute('''CREATE TABLE audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        real_name TEXT,
        action_type TEXT NOT NULL,
        action_detail TEXT,
        target_type TEXT,
        target_id TEXT,
        ip_address TEXT,
        result TEXT DEFAULT '成功',
        old_value TEXT,
        new_value TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        content TEXT,
        type TEXT DEFAULT 'info',
        related_type TEXT,
        related_id TEXT,
        is_read INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')

    # ---------- 资产盘点 ----------
    c.execute('''CREATE TABLE inventory_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_name TEXT NOT NULL,
        task_code TEXT NOT NULL UNIQUE,
        scope_type TEXT DEFAULT 'all',
        scope_dept_id INTEGER,
        status TEXT NOT NULL DEFAULT '进行中',
        started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        finished_at TIMESTAMP,
        created_by INTEGER,
        remarks TEXT,
        FOREIGN KEY (scope_dept_id) REFERENCES departments(id),
        FOREIGN KEY (created_by) REFERENCES users(id)
    )''')

    c.execute('''CREATE TABLE inventory_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        asset_id INTEGER NOT NULL,
        expected_status TEXT,
        actual_status TEXT,
        check_result TEXT DEFAULT '未盘',
        checked_by INTEGER,
        checked_at TIMESTAMP,
        remarks TEXT,
        FOREIGN KEY (task_id) REFERENCES inventory_tasks(id),
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (checked_by) REFERENCES users(id)
    )''')

    # ---------- 部门-角色映射 ----------
    c.execute('''CREATE TABLE dept_role_mapping (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        dept_name_pattern TEXT NOT NULL,
        role_id INTEGER NOT NULL,
        priority INTEGER DEFAULT 0,
        is_enabled INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (role_id) REFERENCES roles(id)
    )''')

    print("[OK] 表结构创建完成（共20张表）")

    # ---------- 资产生命周期时间线 ----------
    c.execute('''CREATE TABLE asset_timeline (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        event_type TEXT NOT NULL,
        event_title TEXT NOT NULL,
        event_detail TEXT,
        operator_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (operator_id) REFERENCES users(id)
    )''')

    print("[OK] 表结构创建完成（共20张表+asset_timeline）")

    # ---------- v2.0 供应商 ----------
    c.execute('''CREATE TABLE suppliers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        contact_person TEXT,
        contact_phone TEXT,
        contact_email TEXT,
        address TEXT,
        bank_name TEXT,
        bank_account TEXT,
        tax_id TEXT,
        rating INTEGER DEFAULT 0,
        contract_info TEXT,
        notes TEXT,
        status TEXT DEFAULT '正常',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    # ---------- v2.0 折旧记录 ----------
    c.execute('''CREATE TABLE depreciation_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        period_year INTEGER NOT NULL,
        period_month INTEGER,
        depreciation_amount REAL NOT NULL,
        accumulated_depreciation REAL NOT NULL,
        net_value REAL NOT NULL,
        method TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(asset_id, period_year, period_month),
        FOREIGN KEY (asset_id) REFERENCES assets(id)
    )''')

    # ---------- v2.0 耗材管理 ----------
    c.execute('''CREATE TABLE consumables (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_code TEXT NOT NULL UNIQUE,
        item_name TEXT NOT NULL,
        category TEXT,
        specification TEXT,
        unit TEXT DEFAULT '个',
        min_stock INTEGER DEFAULT 0,
        location TEXT,
        notes TEXT,
        status TEXT DEFAULT '正常',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')

    c.execute('''CREATE TABLE consumable_in_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        consumable_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL DEFAULT 0,
        supplier_id INTEGER,
        batch_no TEXT,
        in_date TEXT,
        operator_id INTEGER,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (consumable_id) REFERENCES consumables(id),
        FOREIGN KEY (supplier_id) REFERENCES suppliers(id),
        FOREIGN KEY (operator_id) REFERENCES users(id)
    )''')

    c.execute('''CREATE TABLE consumable_out_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        consumable_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        recipient_id INTEGER,
        department_id INTEGER,
        purpose TEXT,
        out_date TEXT,
        operator_id INTEGER,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (consumable_id) REFERENCES consumables(id),
        FOREIGN KEY (recipient_id) REFERENCES users(id),
        FOREIGN KEY (department_id) REFERENCES departments(id),
        FOREIGN KEY (operator_id) REFERENCES users(id)
    )''')

    # ---------- v2.0 SLA配置 ----------
    c.execute('''CREATE TABLE sla_config (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        level TEXT NOT NULL UNIQUE,
        response_hours INTEGER NOT NULL,
        resolve_hours INTEGER NOT NULL,
        color TEXT,
        sort_order INTEGER DEFAULT 0,
        is_enabled INTEGER DEFAULT 1
    )''')

    # ---------- v2.0 EAV扩展属性 ----------
    c.execute('''CREATE TABLE category_attr_templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category_id INTEGER NOT NULL,
        attr_name TEXT NOT NULL,
        attr_type TEXT DEFAULT 'text',
        attr_options TEXT,
        sort_order INTEGER DEFAULT 0,
        is_required INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (category_id) REFERENCES device_categories(id)
    )''')

    c.execute('''CREATE TABLE asset_ext_attrs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_id INTEGER NOT NULL,
        template_id INTEGER NOT NULL,
        attr_value TEXT,
        UNIQUE(asset_id, template_id),
        FOREIGN KEY (asset_id) REFERENCES assets(id),
        FOREIGN KEY (template_id) REFERENCES category_attr_templates(id)
    )''')

    print("[OK] v2.0 新增8张表创建完成（共29张表）")

    # ======================== 权限数据 ========================
    for code, name, group in config.ALL_PERMISSIONS:
        c.execute('INSERT INTO permissions (perm_code, perm_name, perm_group) VALUES (?,?,?)',
                  (code, name, group))
    print(f"[OK] 插入 {len(config.ALL_PERMISSIONS)} 个权限定义")

    # ======================== 角色与权限分配 ========================
    for role_code, info in config.DEFAULT_ROLE_PERMISSIONS.items():
        is_system = 1 if role_code in config.SYSTEM_ROLE_CODES else 0
        c.execute('INSERT INTO roles (role_code, role_name, description, is_system) VALUES (?,?,?,?)',
                  (role_code, info['name'], info['desc'], is_system))
        role_id = c.lastrowid
        for perm_code in info['perms']:
            c.execute('''INSERT INTO role_permissions (role_id, permission_id)
                         SELECT ?, id FROM permissions WHERE perm_code = ?''', (role_id, perm_code))
    print(f"[OK] 插入 {len(config.DEFAULT_ROLE_PERMISSIONS)} 个角色及权限映射")

    # ======================== 示例数据 ========================
    pwd_admin = generate_password_hash('Admin@2026')
    pwd_normal = generate_password_hash('123456')

    # -- 系统配置 --
    configs = [
        ('system_name', 'XX职业技术学院IT资产管理系统', '系统名称（顶部显示）'),
        ('school_name', 'XX职业技术学院', '学校名称'),
        ('default_password', '123456', '新用户初始密码'),
        ('max_photos', '5', '每个资产最大照片数量'),
        ('max_photo_size_mb', '5', '单张照片最大大小(MB)'),
        # CAS 单点登录配置
        ('cas_enabled', '0', 'CAS单点登录是否启用(0=关闭,1=启用)'),
        ('cas_server_url', 'https://cas.school.edu.cn/cas', 'CAS服务器地址'),
        ('cas_service_url', 'http://localhost:5000', '本系统外部访问地址'),
        ('cas_validate_url', '/serviceValidate', 'ticket验证路径(CAS2.0用/serviceValidate,3.0用/p3/serviceValidate)'),
        ('cas_attr_username', 'uid', 'CAS属性映射-用户名(工号/学号)'),
        ('cas_attr_realname', 'cn', 'CAS属性映射-真实姓名'),
        ('cas_attr_dept', 'departmentName', 'CAS属性映射-部门名称'),
        ('cas_attr_phone', 'mobile', 'CAS属性映射-手机号'),
        ('cas_attr_email', 'mail', 'CAS属性映射-邮箱'),
        ('cas_default_role', 'user', 'CAS新用户默认角色编码'),
        ('cas_auto_update_info', '1', '每次CAS登录是否自动更新用户信息(0=否,1=是)'),
        ('cas_verify_ssl', '1', 'CAS通信是否验证SSL证书(0=否,1=是)'),
        # v2.0 新增配置
        ('default_depreciation_method', '直线法', '默认折旧方法(直线法/年数总和法)'),
        ('low_stock_alert_enabled', '1', '耗材低库存预警是否启用(0=关闭,1=启用)'),
    ]
    c.executemany('INSERT INTO system_config (config_key, config_value, description) VALUES (?,?,?)', configs)

    # -- v2.0 SLA默认数据 --
    sla_defaults = [
        ('紧急', 4, 8, '#ff4d4f', 1),
        ('高', 8, 24, '#fa8c16', 2),
        ('中', 24, 72, '#1890ff', 3),
        ('低', 48, 168, '#52c41a', 4),
    ]
    for level, resp, resolve, color, sort in sla_defaults:
        c.execute(
            'INSERT INTO sla_config (level, response_hours, resolve_hours, color, sort_order) VALUES (?,?,?,?,?)',
            (level, resp, resolve, color, sort)
        )
    print("[OK] SLA默认配置插入完成")

    # -- 部门类型 --
    dept_types = [('分院', 1), ('处室', 2), ('实训中心', 3), ('其他', 99)]
    c.executemany('INSERT INTO department_types (name, sort_order) VALUES (?,?)', dept_types)

    # -- 部门（树形结构）--
    depts = [
        (1, 'XX职业技术学院', 0, None, '', '', 0),
        (2, '信息工程学院', 1, 1, '王院长', '0571-88001001', 1),
        (3, '机电工程学院', 1, 1, '李院长', '0571-88001002', 2),
        (4, '经济管理学院', 1, 1, '张院长', '0571-88001003', 3),
        (5, '教务处', 1, 2, '赵处长', '0571-88002001', 10),
        (6, '学生处', 1, 2, '孙处长', '0571-88002002', 11),
        (7, '财务处', 1, 2, '钱处长', '0571-88002003', 12),
        (8, '图书馆', 1, 2, '周馆长', '0571-88002004', 13),
        (9, '信息中心', 1, 4, '吴主任', '0571-88003001', 20),
        (10, '网络实训中心', 2, 3, '郑老师', '0571-88004001', 1),
        (11, '计算机实训中心', 2, 3, '冯老师', '0571-88004002', 2),
        (12, '智能制造实训中心', 3, 3, '陈老师', '0571-88004003', 1),
        (13, '教学管理科', 5, 4, '小王', '', 1),
    ]
    for d in depts:
        c.execute('INSERT INTO departments (id,name,parent_id,dept_type_id,contact_person,contact_phone,sort_order) VALUES (?,?,?,?,?,?,?)', d)

    # -- 设备分类（二级）--
    cats = [
        (1, '计算机设备', 0, 1), (2, '网络设备', 0, 2), (3, '打印设备', 0, 3),
        (4, '监控设备', 0, 4), (5, '办公设备', 0, 5),
        (6, '台式机', 1, 1), (7, '笔记本', 1, 2), (8, '一体机', 1, 3),
        (9, '交换机', 2, 1), (10, '路由器', 2, 2), (11, 'AP', 2, 3), (12, '防火墙', 2, 4),
        (13, '激光打印机', 3, 1), (14, '喷墨打印机', 3, 2), (15, '复印一体机', 3, 3),
        (16, '球机', 4, 1), (17, '枪机', 4, 2), (18, 'NVR录像机', 4, 3),
        (19, '投影仪', 5, 1), (20, '扫描仪', 5, 2),
    ]
    for ct in cats:
        c.execute('INSERT INTO device_categories (id,name,parent_id,sort_order) VALUES (?,?,?,?)', ct)

    # -- 字典 --
    c.execute("INSERT INTO dict_types (id,type_code,type_name,description) VALUES (1,'fault_type','故障类型','报修时可选的故障类型')")
    c.execute("INSERT INTO dict_types (id,type_code,type_name,description) VALUES (2,'damage_reason','损坏原因','维修记录中的损坏原因')")
    c.execute("INSERT INTO dict_types (id,type_code,type_name,description) VALUES (3,'repair_result','维修结果','维修记录中的处理结果')")
    dict_items = [
        (1, '硬件故障', 1), (1, '软件问题', 2), (1, '网络故障', 3), (1, '外设故障', 4), (1, '其他', 99),
        (2, '硬件故障', 1), (2, '软件问题', 2), (2, '人为损坏', 3), (2, '自然老化', 4), (2, '其他', 99),
        (3, '修复完成', 1), (3, '无法修复-转入闲置', 2), (3, '报废', 3),
    ]
    c.executemany('INSERT INTO dict_items (type_id,item_value,sort_order) VALUES (?,?,?)', dict_items)

    # -- 获取角色ID --
    def get_role_id(code):
        return c.execute('SELECT id FROM roles WHERE role_code=?', (code,)).fetchone()[0]

    rid_sysadmin = get_role_id('system_admin')
    rid_secadmin = get_role_id('security_admin')
    rid_auditor = get_role_id('auditor')
    rid_operator = get_role_id('operator')
    rid_center_leader = get_role_id('center_leader')
    rid_dept_asset = get_role_id('dept_asset_mgr')
    rid_dept_leader = get_role_id('dept_leader')
    rid_user = get_role_id('user')

    # -- 用户 --
    users = [
        # 三员账号（仅用于管理，不分配资产）
        ('sysadmin', '系统管理员', pwd_admin, rid_sysadmin, 9, '13900000001', 1, 0, None),
        ('secadmin', '安全管理员', pwd_admin, rid_secadmin, 9, '13900000002', 1, 0, None),
        ('auditor', '审计管理员', pwd_admin, rid_auditor, 9, '13900000003', 1, 0, None),
        # 信息化运维人员
        ('operator1', '张工(运维)', pwd_normal, rid_operator, 9, '13900000004', 1, 0, None),
        ('operator2', '李工(运维)', pwd_normal, rid_operator, 9, '13900000005', 1, 0, None),
        # 信息中心领导
        ('center_mgr', '吴主任(信息中心)', pwd_normal, rid_center_leader, 9, '13900000020', 1, 0, None),
        # 部门资产员
        ('asset_xx', '王资产员(信工)', pwd_normal, rid_dept_asset, 2, '13900000006', 1, 0, '[2,10,11]'),
        ('asset_jd', '赵资产员(机电)', pwd_normal, rid_dept_asset, 3, '13900000007', 1, 0, '[3,12]'),
        # 部门领导
        ('leader_xx', '王院长(信工)', pwd_normal, rid_dept_leader, 2, '13900000030', 1, 0, '[2,10,11]'),
        ('leader_jd', '李院长(机电)', pwd_normal, rid_dept_leader, 3, '13900000031', 1, 0, '[3,12]'),
        # 普通用户
        ('teacher01', '张老师', pwd_normal, rid_user, 2, '13900000008', 1, 1, None),
        ('teacher02', '李老师', pwd_normal, rid_user, 2, '13900000009', 1, 1, None),
        ('teacher03', '刘老师', pwd_normal, rid_user, 3, '13900000010', 1, 1, None),
        ('teacher04', '陈老师', pwd_normal, rid_user, 4, '13900000011', 1, 1, None),
        ('staff01', '周老师', pwd_normal, rid_user, 5, '13900000012', 1, 1, None),
    ]
    c.executemany('''INSERT INTO users (username,real_name,password_hash,role_id,department_id,
                     phone,status,must_change_password,managed_dept_ids) VALUES (?,?,?,?,?,?,?,?,?)''', users)

    # -- 资产 --
    assets = [
        ('PC-2024-001', 6, '联想 ThinkCentre M920', '信工学院301室', '在用', 11, 2, '2024-03-15', ''),
        ('PC-2024-002', 6, '戴尔 OptiPlex 7080', '信工学院302室', '在用', 12, 2, '2024-03-15', ''),
        ('PC-2024-003', 6, '惠普 ProDesk 480 G7', '机电学院201室', '在用', 13, 3, '2024-05-20', ''),
        ('PC-2024-004', 7, '联想 ThinkPad T14', '经管学院101室', '在用', 14, 4, '2024-01-10', ''),
        ('PC-2024-005', 6, '戴尔 OptiPlex 5090', '教务处办公室', '在用', 15, 5, '2023-09-01', ''),
        ('PC-2024-006', 6, '联想 启天 M430', '计算机实训中心A101', '在用', None, 11, '2024-06-01', '教师机'),
        ('PC-2024-007', 6, '联想 启天 M430', '计算机实训中心A101', '闲置', None, 11, '2024-06-01', '备用'),
        ('NB-2024-001', 7, '华为 MateBook 14', '信息中心', '在用', 4, 9, '2024-07-01', ''),
        ('PT-2024-001', 13, '惠普 LaserJet Pro M404', '信工学院打印室', '在用', None, 2, '2024-02-20', ''),
        ('PT-2024-002', 13, '兄弟 HL-L2350DW', '教务处办公室', '在用', None, 5, '2024-04-10', ''),
        ('PT-2024-003', 15, '佳能 iR-ADV C3530', '财务处', '维修中', None, 7, '2023-12-01', '卡纸'),
        ('CM-2024-001', 16, '海康威视 DS-2CD2T46', '网络实训中心走廊', '在用', None, 10, '2024-01-15', ''),
        ('CM-2024-002', 17, '大华 DH-IPC-HFW5442T', '计算机实训中心大厅', '在用', None, 11, '2024-01-15', ''),
        ('CM-2024-003', 16, '海康威视 DS-2CD2T46', '智造实训中心入口', '在用', None, 12, '2024-03-20', ''),
        ('CM-2024-004', 17, '海康威视 DS-2CD1043G0', '网络实训中心机房', '在用', None, 10, '2024-03-20', ''),
        ('CM-2024-005', 16, '大华 旧型号', '网络实训中心', '报废', None, 10, '2022-06-01', '已报废'),
        ('NW-2024-001', 9, '华为 S5735-L24T4S', '信工学院机柜', '在用', None, 2, '2024-03-01', '24口'),
        ('NW-2024-002', 9, 'H3C S5130S-28S-EI', '网络实训中心机房', '在用', None, 10, '2024-03-01', '核心'),
        ('NW-2024-003', 11, '锐捷 RG-AP740-I', '图书馆二楼', '在用', None, 8, '2024-05-01', 'AP'),
        ('NW-2024-004', 10, '华为 AR1220E', '网络实训中心', '闲置', None, 10, '2023-01-15', '备用'),
    ]
    c.executemany('''INSERT INTO assets (asset_code,category_id,brand_model,location,status,
                     user_id,department_id,purchase_date,remarks) VALUES (?,?,?,?,?,?,?,?,?)''', assets)

    # -- 报修（新流程示例） --
    repairs = [
        ('BX-20260315-001', 1, 11, '电脑蓝屏无法启动', '2026-03-14', '', '13900000008', '已完成', '', '张工(运维)',
         9, '2026-03-14 10:00', 6, '2026-03-14 14:00'),
        ('BX-20260316-001', 11, 13, '复印机频繁卡纸', '2026-03-15', '', '13900000010', '待信息中心审批', '', '',
         10, '2026-03-15 09:00', None, None),
        ('BX-20260317-001', 2, 12, '显示器偶尔闪屏', '2026-03-17', '', '13900000009', '待部门审批', '', '',
         None, None, None, None),
    ]
    for r in repairs:
        c.execute('''INSERT INTO repair_requests (repair_code,asset_id,applicant_id,
                     fault_description,fault_time,photo_path,contact_phone,status,reject_reason,assigned_to,
                     dept_approver_id,dept_approved_at,center_approver_id,center_approved_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', r)

    c.execute('''INSERT INTO repair_records (repair_request_id,asset_id,repair_person,damage_reason,
                 repair_method,repair_result,repair_time,materials_used,photo_path,created_by)
                 VALUES (1,1,'张工(运维)','软件问题','重装系统+更新驱动','修复完成','2026-03-15 16:00','无','',4)''')

    c.execute('''INSERT INTO change_requests (asset_id,applicant_id,change_type,receiver_name,
                 new_location,remarks,status) VALUES (7,11,'转移','李老师','信工学院303室','闲置设备申请转移','待审批')''')

    c.execute('''INSERT INTO audit_logs (user_id,username,real_name,action_type,action_detail,ip_address,result)
                 VALUES (1,'sysadmin','系统管理员','登录','系统管理员登录成功','127.0.0.1','成功')''')

    conn.commit()

    # ======================== 创建索引 ========================
    print("[..] 创建数据库索引...")
    indexes = [
        'CREATE INDEX idx_assets_code ON assets(asset_code)',
        'CREATE INDEX idx_assets_status ON assets(status)',
        'CREATE INDEX idx_assets_department ON assets(department_id)',
        'CREATE INDEX idx_assets_user ON assets(user_id)',
        'CREATE INDEX idx_assets_category ON assets(category_id)',
        'CREATE INDEX idx_assets_warranty ON assets(warranty_expire_date)',
        'CREATE INDEX idx_assets_retire ON assets(expected_retire_date)',
        'CREATE INDEX idx_repair_requests_status ON repair_requests(status)',
        'CREATE INDEX idx_repair_requests_asset ON repair_requests(asset_id)',
        'CREATE INDEX idx_repair_requests_applicant ON repair_requests(applicant_id)',
        'CREATE INDEX idx_repair_requests_created ON repair_requests(created_at)',
        'CREATE INDEX idx_repair_records_request ON repair_records(repair_request_id)',
        'CREATE INDEX idx_repair_records_asset ON repair_records(asset_id)',
        'CREATE INDEX idx_repair_records_created ON repair_records(created_at)',
        'CREATE INDEX idx_notifications_user ON notifications(user_id)',
        'CREATE INDEX idx_notifications_read ON notifications(user_id, is_read)',
        'CREATE INDEX idx_audit_logs_user ON audit_logs(user_id)',
        'CREATE INDEX idx_audit_logs_action ON audit_logs(action_type)',
        'CREATE INDEX idx_audit_logs_created ON audit_logs(created_at)',
        'CREATE INDEX idx_change_requests_status ON change_requests(status)',
        'CREATE INDEX idx_change_requests_asset ON change_requests(asset_id)',
        'CREATE INDEX idx_users_username ON users(username)',
        'CREATE INDEX idx_users_role ON users(role_id)',
        'CREATE INDEX idx_users_dept ON users(department_id)',
        'CREATE INDEX idx_inventory_tasks_status ON inventory_tasks(status)',
        'CREATE INDEX idx_inventory_records_task ON inventory_records(task_id)',
        'CREATE INDEX idx_inventory_records_status ON inventory_records(check_status)',
        'CREATE INDEX idx_asset_timeline_asset ON asset_timeline(asset_id)',
        'CREATE INDEX idx_asset_timeline_created ON asset_timeline(created_at)',
        'CREATE INDEX idx_departments_parent ON departments(parent_id)',
        'CREATE INDEX idx_categories_parent ON device_categories(parent_id)',
        'CREATE INDEX idx_users_cas_uid ON users(cas_uid)',
        'CREATE INDEX idx_dept_role_mapping_enabled ON dept_role_mapping(is_enabled, priority)',
        # v2.0 新增索引
        'CREATE INDEX idx_assets_serial_number ON assets(serial_number)',
        'CREATE INDEX idx_assets_ip_address ON assets(ip_address)',
        'CREATE INDEX idx_assets_hostname ON assets(hostname)',
        'CREATE INDEX idx_assets_supplier ON assets(supplier_id)',
        'CREATE INDEX idx_suppliers_name ON suppliers(name)',
        'CREATE INDEX idx_suppliers_status ON suppliers(status)',
        'CREATE INDEX idx_consumables_code ON consumables(item_code)',
        'CREATE INDEX idx_consumables_category ON consumables(category)',
        'CREATE INDEX idx_consumable_in_date ON consumable_in_records(consumable_id, in_date)',
        'CREATE INDEX idx_consumable_out_date ON consumable_out_records(consumable_id, out_date)',
        'CREATE INDEX idx_depreciation_asset ON depreciation_records(asset_id, period_year)',
        'CREATE INDEX idx_sla_config_level ON sla_config(level)',
        'CREATE INDEX idx_repair_sla_status ON repair_requests(sla_status)',
        'CREATE INDEX idx_repair_sla_deadline ON repair_requests(resolve_deadline)',
        'CREATE INDEX idx_ext_attrs_asset ON asset_ext_attrs(asset_id)',
        'CREATE INDEX idx_category_attr_cat ON category_attr_templates(category_id)',
    ]
    for idx_sql in indexes:
        try:
            c.execute(idx_sql)
        except Exception:
            pass
    conn.commit()
    print(f"[OK] 已创建 {len(indexes)} 个索引")

    conn.close()

    print("[OK] 示例数据插入完成")
    print("=" * 50)
    print("数据库初始化完成！")
    print(f"文件: {DATABASE}")
    print("=" * 50)
    print()
    print("三员账号（密码: Admin@2026，仅管理用）：")
    print("  系统管理员: sysadmin")
    print("  安全管理员: secadmin")
    print("  审计管理员: auditor")
    print()
    print("业务账号（密码: 123456）：")
    print("  信息化运维人员: operator1 / operator2")
    print("  信息中心领导:   center_mgr")
    print("  部门资产员:     asset_xx / asset_jd")
    print("  部门领导:       leader_xx / leader_jd")
    print("  普通用户:       teacher01 ~ teacher04 / staff01")


if __name__ == '__main__':
    init_db()
