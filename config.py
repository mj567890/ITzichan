"""
系统基础配置
"""
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
SECRET_KEY = 'change-this-secret-key-in-production'
DATABASE = os.path.join(BASE_DIR, 'assets.db')
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
PHOTO_FOLDER = os.path.join(BASE_DIR, 'assets_photos')
BACKUP_FOLDER = os.path.join(BASE_DIR, 'backups')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp'}
MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max request size

# 安全配置
LOGIN_MAX_ATTEMPTS = 5          # 最大登录失败次数
LOGIN_LOCK_MINUTES = 15         # 账号锁定时长（分钟）
SESSION_TIMEOUT_MINUTES = 120   # 会话超时时间（分钟）

# 三员角色编码（系统内置，不可删除）
THREE_ADMIN_CODES = ('system_admin', 'security_admin', 'auditor')

# CAS 协议 XML 命名空间
CAS_NAMESPACE = {'cas': 'http://www.yale.edu/tp/cas'}

# 系统内置角色编码（不可删除）
SYSTEM_ROLE_CODES = {
    'system_admin', 'security_admin', 'auditor',
    'operator', 'center_leader', 'dept_asset_mgr', 'dept_leader', 'user'
}

# 所有权限定义（code, name, group）
ALL_PERMISSIONS = [
    # 基础
    ('view_dashboard', '查看首页看板', '基础功能'),
    ('view_own_assets', '查看个人资产', '基础功能'),
    ('submit_repair', '提交报修申请', '基础功能'),
    # 部门
    ('view_dept_assets', '查看部门资产', '部门管理'),
    ('export_dept_assets', '导出部门资产', '部门管理'),
    ('approve_dept_repair', '部门报修审批', '部门管理'),
    # 资产运维
    ('manage_assets', '资产管理(增删改)', '资产运维'),
    ('import_assets', '资产批量导入', '资产运维'),
    ('export_assets', '资产批量导出', '资产运维'),
    ('manage_repairs', '维修工单管理', '资产运维'),
    ('direct_repair', '直接维修(无需审批)', '资产运维'),
    ('approve_center_repair', '信息中心报修审批', '资产运维'),
    # 系统管理
    ('manage_departments', '部门管理', '系统管理'),
    ('import_departments', '部门批量导入', '系统管理'),
    ('manage_categories', '分类管理', '系统管理'),
    ('import_categories', '分类批量导入', '系统管理'),
    ('manage_dict', '字典管理', '系统管理'),
    ('manage_system_config', '系统配置', '系统管理'),
    ('backup_restore', '数据备份恢复', '系统管理'),
    ('manage_roles', '角色权限管理', '系统管理'),
    # 安全管理
    ('manage_users', '用户管理', '安全管理'),
    ('import_users', '用户批量导入', '安全管理'),
    # 审计
    ('view_audit_logs', '审计日志查看', '审计管理'),
    ('export_audit_logs', '审计日志导出', '审计管理'),
    # 供应商/耗材/折旧/SLA (v2.0)
    ('manage_suppliers', '供应商管理', '资产运维'),
    ('view_depreciation', '查看折旧信息', '资产运维'),
    ('manage_depreciation', '折旧计算管理', '资产运维'),
    ('manage_consumables', '耗材管理', '资产运维'),
    ('manage_sla', 'SLA配置管理', '资产运维'),
    ('view_sla_dashboard', '查看SLA看板', '资产运维'),
]

# 内置角色与默认权限映射
DEFAULT_ROLE_PERMISSIONS = {
    'system_admin': {
        'name': '系统管理员', 'desc': '管理系统配置、部门、分类、字典、角色权限',
        'perms': ['view_dashboard', 'manage_departments', 'import_departments',
                  'manage_categories', 'import_categories', 'manage_dict',
                  'manage_system_config', 'backup_restore', 'manage_roles',
                  'manage_sla']
    },
    'security_admin': {
        'name': '安全管理员', 'desc': '管理用户账号与安全策略',
        'perms': ['view_dashboard', 'manage_users', 'import_users']
    },
    'auditor': {
        'name': '审计管理员', 'desc': '查看和导出审计日志',
        'perms': ['view_dashboard', 'view_audit_logs', 'export_audit_logs']
    },
    'operator': {
        'name': '信息化运维人员', 'desc': '资产管理、维修工单处理',
        'perms': ['view_dashboard', 'view_own_assets', 'submit_repair',
                  'manage_assets', 'import_assets', 'export_assets',
                  'manage_repairs', 'direct_repair',
                  'manage_suppliers', 'view_depreciation', 'manage_depreciation',
                  'manage_consumables', 'manage_sla', 'view_sla_dashboard']
    },
    'center_leader': {
        'name': '信息中心领导', 'desc': '审批信息中心层面的报修申请',
        'perms': ['view_dashboard', 'view_own_assets', 'submit_repair',
                  'approve_center_repair', 'view_depreciation', 'view_sla_dashboard']
    },
    'dept_asset_mgr': {
        'name': '部门资产员', 'desc': '监控本部门资产情况',
        'perms': ['view_dashboard', 'view_own_assets', 'submit_repair',
                  'view_dept_assets', 'export_dept_assets', 'view_depreciation']
    },
    'dept_leader': {
        'name': '部门领导', 'desc': '查看部门资产、审批部门报修',
        'perms': ['view_dashboard', 'view_own_assets', 'submit_repair',
                  'view_dept_assets', 'approve_dept_repair']
    },
    'user': {
        'name': '普通用户', 'desc': '查看个人资产、提交报修',
        'perms': ['view_dashboard', 'view_own_assets', 'submit_repair']
    },
}
