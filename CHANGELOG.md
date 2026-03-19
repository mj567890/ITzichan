# 更新日志

## v2.0.0 - CMDB/SLA/耗材/供应商/折旧 综合功能升级

### 新增功能

**CMDB 配置管理数据库**

- assets 表新增 14 个 CMDB 扩展字段：serial_number、ip_address、mac_address、os_info、cpu_info、memory_info、disk_info、hostname、purchase_price、supplier_id、useful_life_years、residual_rate、depreciation_method、depreciation_start_date
- 新增 EAV（实体-属性-值）扩展属性系统：
  - `category_attr_templates` 表：按设备分类定义自定义属性模板（支持 text/number/select/date 类型）
  - `asset_ext_attrs` 表：存储资产扩展属性值
  - API：GET/POST `/api/assets/<id>/ext_attrs`、GET/POST `/api/category_attr_templates/<cat_id>`
- 资产搜索扩展：支持按 IP 地址、主机名、序列号检索
- 资产导入/导出扩展：Excel 模板新增 CMDB 字段列（序列号、IP、MAC、主机名、价格、OS、CPU、内存、硬盘、供应商）
- 资产详情 API：GET `/api/assets/<id>` 返回含供应商名称的完整信息
- 新增表单中的 CMDB 区域：可折叠展开的扩展信息输入区

**审计日志变更追踪**

- `audit_logs` 表新增 `old_value`、`new_value` 字段（JSON 格式）
- `helpers.py` 新增 `build_change_snapshot()` 函数：对比编辑前后字段差异，生成变更快照
- 资产编辑时自动记录字段级变更（25 个可追踪字段）
- 新增 API：GET `/api/audit_logs/<id>/diff`，返回结构化变更对比数据
- 审计日志页面新增"查看变更"按钮，弹窗展示红绿色差异对比表格
- 字段中文名映射（25 个字段 → 中文标签）

**SLA 服务时效管理**

- 新增 `sla_config` 表：SLA 等级配置（等级名称、响应时限、解决时限、标识颜色、启用状态）
- 默认 4 级 SLA 配置：紧急（1h/4h）、高（2h/8h）、中（4h/24h）、低（8h/48h）
- `repair_requests` 表新增 5 个 SLA 字段：sla_level、response_deadline、resolve_deadline、responded_at、sla_status
- 信息中心审批时设置 SLA 优先级，自动计算截止时间
- 受理时检测响应是否超时，完成时检测解决是否超时
- 工单列表新增 SLA 列（等级颜色标识、超时状态、截止时间）
- SLA 配置管理 API：GET/POST/DELETE `/api/sla/config`
- SLA 仪表板页面 `/sla_dashboard`：
  - 4 项统计卡片：总数、按时完成、响应超时、解决超时
  - 达标率展示（绿/橙/红三级颜色）
  - 按等级统计 ECharts 堆叠柱状图
  - 已超时工单表格、即将超时（24h 内）预警表格
  - SLA 配置管理 Tab（CRUD 操作）

**供应商管理**

- 新增 `suppliers` 表（14 字段：名称、联系人、电话、邮箱、地址、开户行、银行账号、税号、评级、合同信息、备注、状态等）
- 新增模块 `modules/suppliers.py`，8 个路由：
  - 页面渲染、分页列表、全量简表（供下拉）、新增、编辑、删除（FK 检查）、Excel 导入、Excel 导出
- 新增模板 `templates/suppliers.html`：筛选栏、数据表格、评级星标、状态标签、新增/编辑弹窗、导入弹窗
- 新增权限 `manage_suppliers`

**耗材管理**

- 新增 3 张表：`consumables`（耗材信息）、`consumable_in_records`（入库）、`consumable_out_records`（出库）
- 新增模块 `modules/consumables.py`，13 个路由：
  - 耗材 CRUD、入库登记、出库登记（库存校验）、出入库记录查询（UNION）、低库存预警、导出
- 库存实时计算：动态子查询求 in_sum - out_sum，非物化字段
- 新增模板 `templates/consumables.html`：3-Tab 界面（耗材列表/出入库记录/库存预警）
- 低库存预警集成到首页待办事项
- 新增权限 `manage_consumables`

**折旧管理**

- 新增 `depreciation_records` 表（资产ID、期间年月、折旧额、累计折旧、净值、方法，UNIQUE 约束）
- 新增模块 `modules/depreciation.py`，7 个路由：
  - 页面渲染、单资产折旧计划、资产搜索、批量计算、部门汇总、明细列表、Excel 导出
- 支持两种折旧算法：直线法、年数总和法
- 新增模板 `templates/depreciation.html`：3-Tab 界面（折旧计划/部门汇总/折旧明细）
  - ECharts 水平柱状图（部门原值 vs 净值对比）
  - 统计卡片（总资产值、累计折旧、当前净值）
- 新增权限 `view_depreciation`、`manage_depreciation`

### 修改内容

**modules/assets.py**

- INSERT 语句扩展为 25 个字段（含 14 个 CMDB 字段）
- UPDATE 语句扩展为 25 个字段，编辑前调用 `build_change_snapshot()` 记录变更
- `log_action()` 调用新增 `old_value`/`new_value` 参数
- 列表查询 JOIN suppliers 表，返回 `supplier_name`
- 搜索条件扩展：支持 serial_number、ip_address、hostname
- 导入扩展：支持 10 个新列（序列号→供应商）、供应商按名称自动匹配 ID
- 导出扩展：20 列（新增序列号、IP、MAC、主机名、价格、OS、CPU、内存、硬盘、供应商名）
- 新增 4 个路由：资产详情、EAV 扩展属性 CRUD、分类属性模板 CRUD

**modules/repairs.py**

- `api_center_approve()` 重构：接收 sla_level 参数，查询 sla_config 计算截止时间，写入 SLA 字段
- 受理路由新增：记录 responded_at，检测响应超时
- 完成路由新增：检测解决超时，更新 sla_status
- 文件顶部新增 `datetime`、`timedelta` 导入
- 新增 5 个路由：SLA 配置列表/保存/删除、SLA 仪表板页面/API

**modules/audit.py**

- 新增 `json` 导入和 `error_response` 导入
- 新增 `FIELD_LABELS` 字典（25 个字段中文名映射）
- 新增路由 GET `/api/audit_logs/<id>/diff`

**modules/helpers.py**

- `log_action()` 签名扩展：新增 `old_value`、`new_value` 参数（默认 None）
- INSERT 语句新增 old_value、new_value 列，JSON 序列化存储
- 新增 `build_change_snapshot(old_row, new_data, field_list)` 函数

**modules/dashboard.py**

- 新增 `_count_low_stock(db)` 辅助函数（耗材低库存计数）
- 新增 `_calc_sla_compliance(db)` 辅助函数（SLA 达标率）
- `api_stats()` 返回数据新增 `low_stock_alerts`、`sla_compliance` 字段
- `api_todos()` 新增耗材低库存预警和 SLA 超时工单待办项
- 全局搜索扩展：支持 ip_address、hostname、serial_number

**config.py**

- `ALL_PERMISSIONS` 新增 6 个权限元组
- `DEFAULT_ROLE_PERMISSIONS` 更新：operator 新增 6 项、center_leader 新增 2 项、dept_asset_mgr 新增 1 项、system_admin 新增 1 项

**init_db.py**

- assets 表 DDL 新增 14 个 CMDB 字段
- repair_requests 表 DDL 新增 5 个 SLA 字段
- audit_logs 表 DDL 新增 old_value、new_value 字段
- 新增 8 张表 DDL：suppliers、depreciation_records、consumables、consumable_in_records、consumable_out_records、sla_config、category_attr_templates、asset_ext_attrs
- 新增 SLA 默认数据（4 级）
- 新增 16 个索引

**app.py**

- 新增导入和注册 `suppliers_bp`、`consumables_bp`（共 22 个蓝图，141 个路由）

**templates/base.html**

- 侧栏新增：供应商管理、耗材管理、SLA 仪表板菜单项
- 移动端菜单同步新增

**templates/asset_manage.html**

- 新增供应商列表加载（`/api/suppliers/all`）
- 新增 `getSupplierOptions()` 和 `getCmdbSection()` 函数
- 新增/编辑表单新增可折叠 CMDB 扩展信息区域（14 个字段）
- `submitAssetForm()` 收集全部 25 个字段
- 搜索占位符更新为"编号/使用人/品牌/IP/主机名"

**templates/repair_orders.html**

- 工单表格新增 SLA 列（等级色标、超时状态、截止时间）
- 信息中心审批改为弹窗选择 SLA 等级（紧急/高/中/低）
- 新增 `getSlaInfo()` 和 `submitCenterApprove()` 函数

**templates/audit_log.html**

- 表格新增"操作"列
- 有变更记录的行显示"查看变更"按钮
- 新增 `showDiff()` 函数：请求 diff API，弹窗展示红绿对比表格

### 新增文件

| 文件 | 说明 |
|------|------|
| `migrate_v2.py` | v2.0 数据库迁移脚本（11 步，幂等操作） |
| `modules/suppliers.py` | 供应商管理模块（8 路由） |
| `modules/consumables.py` | 耗材管理模块（13 路由） |
| `modules/depreciation.py` | 折旧管理模块（7 路由） |
| `templates/suppliers.html` | 供应商管理页面 |
| `templates/consumables.html` | 耗材管理页面（3-Tab） |
| `templates/depreciation.html` | 折旧管理页面（3-Tab + ECharts） |
| `templates/sla_dashboard.html` | SLA 仪表板页面（总览 + 配置） |

### 数据库变更摘要

- assets 表：+14 个 CMDB/财务扩展字段
- audit_logs 表：+2 个结构化变更字段（old_value, new_value）
- repair_requests 表：+5 个 SLA 时效字段
- 新建 8 张表：suppliers, depreciation_records, consumables, consumable_in_records, consumable_out_records, sla_config, category_attr_templates, asset_ext_attrs
- 新增 6 个权限 + 角色权限映射
- 新增 16 个数据库索引

### 兼容性说明

- 已有数据库可通过 `python migrate_v2.py` 平滑迁移（幂等操作，可重复执行）
- 新安装用户直接执行 `python init_db.py` 即可，DDL 已包含所有新表和字段
- 所有新功能模块默认按权限控制，不影响未授权角色的现有功能

---

## v2.1.0 - CAS 统一身份认证集成

### 新增功能

**CAS 单点登录 (SSO)**

- 新增 CAS 2.0/3.0 协议支持，可对接金智（Wisedu）统一身份认证平台
- 新增 CAS 认证模块 `modules/cas_auth.py`，包含：
  - CAS ticket 验证（XML 解析，支持 SSL 配置）
  - CAS 用户自动创建与信息同步
  - CAS 登录/回调/登出路由
  - 部门-角色映射管理 API（CRUD）
- 新增数据库迁移脚本 `migrate_cas.py`，支持从旧版本平滑升级

**登录流程增强**

- 登录页支持 CAS/本地双模式切换：
  - CAS 启用时，默认显示"统一身份认证登录"按钮
  - 底部保留"管理员入口"链接，供三员角色使用本地密码登录
  - CAS 禁用时，登录页行为与原版本完全一致
- SSO 优先策略：CAS 启用后普通用户访问 `/login` 自动跳转 CAS
- 三员角色保护：CAS 启用后，仅系统管理员、安全管理员、审计管理员可使用本地密码登录
- 登出联动：CAS 用户登出时同步清除 CAS 服务器会话

**配置管理界面**

- 系统配置页新增"CAS统一认证"标签页
- 提供 12 项 CAS 参数的可视化配置（服务器地址、属性映射、安全选项等）
- 部门-角色自动映射规则管理（新增/编辑/删除），支持精确和模糊匹配
- 角色选择过滤三员角色，防止通过映射规则越权

**用户数据扩展**

- 用户表新增字段：`login_type`（登录方式）、`cas_uid`（CAS 唯一标识）、`email`（邮箱）
- 新增 `dept_role_mapping` 表，管理部门名→角色的自动映射规则
- 系统配置表新增 12 项 CAS 相关配置参数

### 修改内容

**modules/auth.py**

- GET `/login` 路由增加 CAS 启用判断，支持 SSO 优先跳转和 `?local=1` 管理员入口
- POST `/login` 路由增加 CAS 启用时非三员用户拒绝逻辑
- GET `/logout` 路由按 `login_type` 区分本地登出和 CAS 联合登出
- 登录成功后使用 `create_user_session()` 统一创建会话

**modules/helpers.py**

- 新增 `create_user_session(user, login_type)` 函数
- 统一会话创建逻辑，消除 auth.py 和 cas_auth.py 之间的代码重复
- 会话中记录 `login_type` 字段用于区分登录方式

**config.py**

- 新增 `THREE_ADMIN_CODES` 常量：标识三员角色代码
- 新增 `CAS_NAMESPACE` 常量：CAS XML 响应命名空间

**app.py**

- 注册 `cas_auth` 蓝图
- `before_request` 白名单新增 `/cas/login`、`/cas/callback`、`/cas/logout` 路径
- `context_processor` 注入 `cas_enabled` 模板变量供全局使用

**templates/login.html**

- 新增 CAS 模式 UI：统一身份认证登录按钮、管理员入口链接、返回 CAS 链接
- 条件渲染：根据 `cas_enabled` 和 `local_mode` 切换显示内容
- 新增 CAS 相关 CSS 样式（认证按钮、分隔线、链接等）

**templates/system_config.html**

- 新增"CAS统一认证"Tab 页
- CAS 配置参数表单（12 项，含中文标签和说明提示）
- 部门-角色映射规则表格（增删改查操作）
- 映射规则编辑弹窗
- 基础配置 Tab 过滤 CAS 相关配置项，避免重复展示

**init_db.py**

- users 表新增 `login_type`、`cas_uid`、`email` 字段
- 新增 `dept_role_mapping` 表
- 系统配置初始数据新增 12 项 CAS 配置
- 新增索引 `idx_users_cas_uid`、`idx_dept_role_mapping_enabled`

### 兼容性说明

- CAS 功能默认禁用（`cas_enabled = 0`），不影响现有系统运行
- 所有现有功能、路由和测试保持不变（51/51 测试通过）
- 已有数据库可通过 `python migrate_cas.py` 平滑迁移
- 迁移脚本为幂等操作，可重复执行
