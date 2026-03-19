"""
CAS SSO 数据库迁移脚本
对已有数据库执行增量升级，新增CAS相关字段和表
"""
import sqlite3
import config


def migrate():
    conn = sqlite3.connect(config.DATABASE)
    c = conn.cursor()

    print("=" * 50)
    print("CAS SSO 数据库迁移")
    print("=" * 50)

    # 1. users 表新增字段
    existing_cols = [row[1] for row in c.execute('PRAGMA table_info(users)').fetchall()]

    if 'login_type' not in existing_cols:
        c.execute("ALTER TABLE users ADD COLUMN login_type TEXT DEFAULT 'local'")
        print("[OK] users 表新增 login_type 字段")
    else:
        print("[--] login_type 字段已存在，跳过")

    if 'cas_uid' not in existing_cols:
        c.execute("ALTER TABLE users ADD COLUMN cas_uid TEXT")
        print("[OK] users 表新增 cas_uid 字段")
    else:
        print("[--] cas_uid 字段已存在，跳过")

    if 'email' not in existing_cols:
        c.execute("ALTER TABLE users ADD COLUMN email TEXT")
        print("[OK] users 表新增 email 字段")
    else:
        print("[--] email 字段已存在，跳过")

    # 2. 新建 dept_role_mapping 表
    table_exists = c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='dept_role_mapping'"
    ).fetchone()
    if not table_exists:
        c.execute('''CREATE TABLE dept_role_mapping (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dept_name_pattern TEXT NOT NULL,
            role_id INTEGER NOT NULL,
            priority INTEGER DEFAULT 0,
            is_enabled INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (role_id) REFERENCES roles(id)
        )''')
        print("[OK] 新建 dept_role_mapping 表")
    else:
        print("[--] dept_role_mapping 表已存在，跳过")

    # 3. system_config 表插入CAS配置项
    cas_configs = [
        ('cas_enabled', '0', 'CAS单点登录是否启用(0=关闭,1=启用)'),
        ('cas_server_url', 'https://cas.school.edu.cn/cas', 'CAS服务器地址'),
        ('cas_service_url', 'http://localhost:5000', '本系统外部访问地址'),
        ('cas_validate_url', '/serviceValidate', 'ticket验证路径'),
        ('cas_attr_username', 'uid', 'CAS属性映射-用户名'),
        ('cas_attr_realname', 'cn', 'CAS属性映射-真实姓名'),
        ('cas_attr_dept', 'departmentName', 'CAS属性映射-部门名称'),
        ('cas_attr_phone', 'mobile', 'CAS属性映射-手机号'),
        ('cas_attr_email', 'mail', 'CAS属性映射-邮箱'),
        ('cas_default_role', 'user', 'CAS新用户默认角色编码'),
        ('cas_auto_update_info', '1', '每次CAS登录是否自动更新用户信息'),
        ('cas_verify_ssl', '1', 'CAS通信是否验证SSL证书'),
    ]
    inserted = 0
    for key, value, desc in cas_configs:
        existing = c.execute('SELECT 1 FROM system_config WHERE config_key=?', (key,)).fetchone()
        if not existing:
            c.execute('INSERT INTO system_config (config_key, config_value, description) VALUES (?,?,?)',
                      (key, value, desc))
            inserted += 1
    print(f"[OK] system_config 插入 {inserted} 条CAS配置项")

    # 4. 新增索引
    indexes = [
        'CREATE INDEX IF NOT EXISTS idx_users_cas_uid ON users(cas_uid)',
        'CREATE INDEX IF NOT EXISTS idx_dept_role_mapping_enabled ON dept_role_mapping(is_enabled, priority)',
    ]
    for idx_sql in indexes:
        try:
            c.execute(idx_sql)
        except Exception:
            pass
    print("[OK] 索引创建完成")

    conn.commit()
    conn.close()

    print("=" * 50)
    print("CAS SSO 数据库迁移完成！")
    print("请在系统配置页面中配置CAS服务器信息后启用。")
    print("=" * 50)


if __name__ == '__main__':
    migrate()
