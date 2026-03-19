"""
IT资产管理系统 v2.0 数据库迁移脚本
对已有数据库执行增量升级，新增 Batch 1 全部表和字段：
- CMDB扩展字段（assets表14个新字段）
- 供应商管理（suppliers表）
- 折旧管理（depreciation_records表）
- 耗材管理（consumables / consumable_in_records / consumable_out_records表）
- SLA工单时效（sla_config表 + repair_requests 5个新字段）
- 结构化变更日志（audit_logs 2个新字段）
- EAV扩展属性（category_attr_templates / asset_ext_attrs表）
"""
import sqlite3
import config


def get_table_columns(cursor, table_name):
    """获取指定表的所有列名"""
    rows = cursor.execute(f'PRAGMA table_info({table_name})').fetchall()
    return [row[1] for row in rows]


def table_exists(cursor, table_name):
    """检查表是否存在"""
    result = cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,)
    ).fetchone()
    return result is not None


def add_column_if_not_exists(cursor, table_name, col_name, col_def, existing_cols):
    """如果字段不存在则添加"""
    if col_name not in existing_cols:
        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
        print(f"  [OK] {table_name} 表新增 {col_name} 字段")
        return True
    else:
        print(f"  [--] {col_name} 字段已存在，跳过")
        return False


def migrate():
    conn = sqlite3.connect(config.DATABASE)
    c = conn.cursor()

    print("=" * 60)
    print("IT资产管理系统 v2.0 数据库迁移")
    print("=" * 60)

    # ========== Step 1: assets 表新增 CMDB 扩展字段 ==========
    print("\n[Step 1/11] assets 表新增 CMDB 扩展字段...")
    asset_cols = get_table_columns(c, 'assets')
    asset_new_cols = [
        ('serial_number', 'TEXT'),
        ('ip_address', 'TEXT'),
        ('mac_address', 'TEXT'),
        ('os_info', 'TEXT'),
        ('cpu_info', 'TEXT'),
        ('memory_info', 'TEXT'),
        ('disk_info', 'TEXT'),
        ('hostname', 'TEXT'),
        ('purchase_price', 'REAL DEFAULT 0'),
        ('supplier_id', 'INTEGER'),
        ('useful_life_years', 'INTEGER'),
        ('residual_rate', 'REAL DEFAULT 0.05'),
        ('depreciation_method', "TEXT DEFAULT '直线法'"),
        ('depreciation_start_date', 'TEXT'),
    ]
    added = 0
    for col_name, col_def in asset_new_cols:
        if add_column_if_not_exists(c, 'assets', col_name, col_def, asset_cols):
            added += 1
    print(f"  共新增 {added} 个字段")

    # ========== Step 2: audit_logs 表新增结构化变更字段 ==========
    print("\n[Step 2/11] audit_logs 表新增结构化变更字段...")
    audit_cols = get_table_columns(c, 'audit_logs')
    add_column_if_not_exists(c, 'audit_logs', 'old_value', 'TEXT', audit_cols)
    add_column_if_not_exists(c, 'audit_logs', 'new_value', 'TEXT', audit_cols)

    # ========== Step 3: repair_requests 表新增 SLA 字段 ==========
    print("\n[Step 3/11] repair_requests 表新增 SLA 字段...")
    repair_cols = get_table_columns(c, 'repair_requests')
    sla_fields = [
        ('sla_level', 'TEXT'),
        ('response_deadline', 'TEXT'),
        ('resolve_deadline', 'TEXT'),
        ('responded_at', 'TEXT'),
        ('sla_status', "TEXT DEFAULT '正常'"),
    ]
    for col_name, col_def in sla_fields:
        add_column_if_not_exists(c, 'repair_requests', col_name, col_def, repair_cols)

    # ========== Step 4: 创建 suppliers 表 ==========
    print("\n[Step 4/11] 创建 suppliers 表...")
    if not table_exists(c, 'suppliers'):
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
        print("  [OK] suppliers 表创建成功")
    else:
        print("  [--] suppliers 表已存在，跳过")

    # ========== Step 5: 创建 depreciation_records 表 ==========
    print("\n[Step 5/11] 创建 depreciation_records 表...")
    if not table_exists(c, 'depreciation_records'):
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
        print("  [OK] depreciation_records 表创建成功")
    else:
        print("  [--] depreciation_records 表已存在，跳过")

    # ========== Step 6: 创建耗材管理表 ==========
    print("\n[Step 6/11] 创建耗材管理表...")

    if not table_exists(c, 'consumables'):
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
        print("  [OK] consumables 表创建成功")
    else:
        print("  [--] consumables 表已存在，跳过")

    if not table_exists(c, 'consumable_in_records'):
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
        print("  [OK] consumable_in_records 表创建成功")
    else:
        print("  [--] consumable_in_records 表已存在，跳过")

    if not table_exists(c, 'consumable_out_records'):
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
        print("  [OK] consumable_out_records 表创建成功")
    else:
        print("  [--] consumable_out_records 表已存在，跳过")

    # ========== Step 7: 创建 sla_config 表 ==========
    print("\n[Step 7/11] 创建 sla_config 表...")
    if not table_exists(c, 'sla_config'):
        c.execute('''CREATE TABLE sla_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            level TEXT NOT NULL UNIQUE,
            response_hours INTEGER NOT NULL,
            resolve_hours INTEGER NOT NULL,
            color TEXT,
            sort_order INTEGER DEFAULT 0,
            is_enabled INTEGER DEFAULT 1
        )''')
        # 插入默认 SLA 级别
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
        print("  [OK] sla_config 表创建成功，已插入4条默认数据")
    else:
        print("  [--] sla_config 表已存在，跳过")

    # ========== Step 8: 创建 EAV 扩展属性表 ==========
    print("\n[Step 8/11] 创建 EAV 扩展属性表...")

    if not table_exists(c, 'category_attr_templates'):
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
        print("  [OK] category_attr_templates 表创建成功")
    else:
        print("  [--] category_attr_templates 表已存在，跳过")

    if not table_exists(c, 'asset_ext_attrs'):
        c.execute('''CREATE TABLE asset_ext_attrs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            asset_id INTEGER NOT NULL,
            template_id INTEGER NOT NULL,
            attr_value TEXT,
            UNIQUE(asset_id, template_id),
            FOREIGN KEY (asset_id) REFERENCES assets(id),
            FOREIGN KEY (template_id) REFERENCES category_attr_templates(id)
        )''')
        print("  [OK] asset_ext_attrs 表创建成功")
    else:
        print("  [--] asset_ext_attrs 表已存在，跳过")

    # ========== Step 9: 插入新权限 ==========
    print("\n[Step 9/11] 插入新权限定义...")
    new_perms = [
        ('manage_suppliers', '供应商管理', '资产运维'),
        ('view_depreciation', '查看折旧信息', '资产运维'),
        ('manage_depreciation', '折旧计算管理', '资产运维'),
        ('manage_consumables', '耗材管理', '资产运维'),
        ('manage_sla', 'SLA配置管理', '资产运维'),
        ('view_sla_dashboard', '查看SLA看板', '资产运维'),
    ]
    perm_inserted = 0
    for perm_code, perm_name, perm_group in new_perms:
        existing = c.execute('SELECT 1 FROM permissions WHERE perm_code=?', (perm_code,)).fetchone()
        if not existing:
            c.execute(
                'INSERT INTO permissions (perm_code, perm_name, perm_group) VALUES (?,?,?)',
                (perm_code, perm_name, perm_group)
            )
            perm_inserted += 1
    print(f"  [OK] 插入 {perm_inserted} 条新权限")

    # 为 operator 角色分配新权限
    operator_role = c.execute("SELECT id FROM roles WHERE role_code='operator'").fetchone()
    if operator_role:
        operator_id = operator_role[0]
        operator_perms = [
            'manage_suppliers', 'view_depreciation', 'manage_depreciation',
            'manage_consumables', 'manage_sla', 'view_sla_dashboard'
        ]
        rp_inserted = 0
        for perm_code in operator_perms:
            perm_row = c.execute('SELECT id FROM permissions WHERE perm_code=?', (perm_code,)).fetchone()
            if perm_row:
                existing_rp = c.execute(
                    'SELECT 1 FROM role_permissions WHERE role_id=? AND permission_id=?',
                    (operator_id, perm_row[0])
                ).fetchone()
                if not existing_rp:
                    c.execute(
                        'INSERT INTO role_permissions (role_id, permission_id) VALUES (?,?)',
                        (operator_id, perm_row[0])
                    )
                    rp_inserted += 1
        print(f"  [OK] operator 角色分配 {rp_inserted} 条新权限")

    # 为 system_admin 角色分配 manage_sla
    sysadmin_role = c.execute("SELECT id FROM roles WHERE role_code='system_admin'").fetchone()
    if sysadmin_role:
        perm_row = c.execute("SELECT id FROM permissions WHERE perm_code='manage_sla'").fetchone()
        if perm_row:
            existing_rp = c.execute(
                'SELECT 1 FROM role_permissions WHERE role_id=? AND permission_id=?',
                (sysadmin_role[0], perm_row[0])
            ).fetchone()
            if not existing_rp:
                c.execute(
                    'INSERT INTO role_permissions (role_id, permission_id) VALUES (?,?)',
                    (sysadmin_role[0], perm_row[0])
                )
                print("  [OK] system_admin 角色分配 manage_sla 权限")

    # 为 center_leader 角色分配 view_depreciation, view_sla_dashboard
    cl_role = c.execute("SELECT id FROM roles WHERE role_code='center_leader'").fetchone()
    if cl_role:
        for pc in ['view_depreciation', 'view_sla_dashboard']:
            perm_row = c.execute('SELECT id FROM permissions WHERE perm_code=?', (pc,)).fetchone()
            if perm_row:
                existing_rp = c.execute(
                    'SELECT 1 FROM role_permissions WHERE role_id=? AND permission_id=?',
                    (cl_role[0], perm_row[0])
                ).fetchone()
                if not existing_rp:
                    c.execute(
                        'INSERT INTO role_permissions (role_id, permission_id) VALUES (?,?)',
                        (cl_role[0], perm_row[0])
                    )
        print("  [OK] center_leader 角色分配折旧/SLA查看权限")

    # 为 dept_asset_mgr 角色分配 view_depreciation
    dam_role = c.execute("SELECT id FROM roles WHERE role_code='dept_asset_mgr'").fetchone()
    if dam_role:
        perm_row = c.execute("SELECT id FROM permissions WHERE perm_code='view_depreciation'").fetchone()
        if perm_row:
            existing_rp = c.execute(
                'SELECT 1 FROM role_permissions WHERE role_id=? AND permission_id=?',
                (dam_role[0], perm_row[0])
            ).fetchone()
            if not existing_rp:
                c.execute(
                    'INSERT INTO role_permissions (role_id, permission_id) VALUES (?,?)',
                    (dam_role[0], perm_row[0])
                )
        print("  [OK] dept_asset_mgr 角色分配 view_depreciation 权限")

    # ========== Step 10: 创建索引 ==========
    print("\n[Step 10/11] 创建索引...")
    indexes = [
        'CREATE INDEX IF NOT EXISTS idx_assets_serial_number ON assets(serial_number)',
        'CREATE INDEX IF NOT EXISTS idx_assets_ip_address ON assets(ip_address)',
        'CREATE INDEX IF NOT EXISTS idx_assets_hostname ON assets(hostname)',
        'CREATE INDEX IF NOT EXISTS idx_assets_supplier ON assets(supplier_id)',
        'CREATE INDEX IF NOT EXISTS idx_suppliers_name ON suppliers(name)',
        'CREATE INDEX IF NOT EXISTS idx_suppliers_status ON suppliers(status)',
        'CREATE INDEX IF NOT EXISTS idx_consumables_code ON consumables(item_code)',
        'CREATE INDEX IF NOT EXISTS idx_consumables_category ON consumables(category)',
        'CREATE INDEX IF NOT EXISTS idx_consumable_in_date ON consumable_in_records(consumable_id, in_date)',
        'CREATE INDEX IF NOT EXISTS idx_consumable_out_date ON consumable_out_records(consumable_id, out_date)',
        'CREATE INDEX IF NOT EXISTS idx_depreciation_asset ON depreciation_records(asset_id, period_year)',
        'CREATE INDEX IF NOT EXISTS idx_sla_config_level ON sla_config(level)',
        'CREATE INDEX IF NOT EXISTS idx_repair_sla_status ON repair_requests(sla_status)',
        'CREATE INDEX IF NOT EXISTS idx_repair_sla_deadline ON repair_requests(resolve_deadline)',
        'CREATE INDEX IF NOT EXISTS idx_ext_attrs_asset ON asset_ext_attrs(asset_id)',
        'CREATE INDEX IF NOT EXISTS idx_category_attr_cat ON category_attr_templates(category_id)',
    ]
    for idx_sql in indexes:
        try:
            c.execute(idx_sql)
        except Exception as e:
            print(f"  [!!] 索引创建异常: {e}")
    print(f"  [OK] {len(indexes)} 个索引创建完成")

    # ========== Step 11: 插入新 system_config 配置项 ==========
    print("\n[Step 11/11] 插入新系统配置项...")
    new_configs = [
        ('default_depreciation_method', '直线法', '默认折旧方法(直线法/年数总和法)'),
        ('low_stock_alert_enabled', '1', '耗材低库存预警是否启用(0=关闭,1=启用)'),
    ]
    cfg_inserted = 0
    for key, value, desc in new_configs:
        existing = c.execute('SELECT 1 FROM system_config WHERE config_key=?', (key,)).fetchone()
        if not existing:
            c.execute(
                'INSERT INTO system_config (config_key, config_value, description) VALUES (?,?,?)',
                (key, value, desc)
            )
            cfg_inserted += 1
    print(f"  [OK] 插入 {cfg_inserted} 条新配置项")

    # 提交所有变更
    conn.commit()
    conn.close()

    print("\n" + "=" * 60)
    print("v2.0 数据库迁移完成！")
    print("新增内容摘要：")
    print("  - assets 表: 14 个 CMDB/财务扩展字段")
    print("  - audit_logs 表: 2 个结构化变更字段")
    print("  - repair_requests 表: 5 个 SLA 字段")
    print("  - 新建 8 张表: suppliers, depreciation_records,")
    print("    consumables, consumable_in/out_records,")
    print("    sla_config, category_attr_templates, asset_ext_attrs")
    print("  - 6 个新权限 + 角色权限映射")
    print("  - 16 个新索引")
    print("=" * 60)


if __name__ == '__main__':
    migrate()
