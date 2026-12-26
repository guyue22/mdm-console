# 002 设备注册与分组 — 规格说明

- 状态：Approved v1.1（2026-12-26 用户确认四项口径并批准规格；v1.1 澄清审计 actor_id 与启用后重新入网口径，不改表结构、不新增 AC；后续变更须版本 +1 并说明原因）
- 创建日期：2026-12-26
- 依据：`specs/000-constitution.md` v1.1、`specs/001-auth-rbac/spec.md` Approved v3、`specs/012-navigation-modularity/spec.md` Approved、`specs/backlog.md`（A3/A4/C1/C2/C4/A6）、`docs/development-standards.md`

## 1. 背景与范围

招标要求「设备注册与分组」。本 feature 建立设备入网与组织方式：一次性/限时注册令牌、设备身份与设备令牌鉴权、设备主数据（含归属/资产字段）、静态多对多分组与成员管理、管理台「设备管理」模块。

**不做**（归其他 feature）：心跳与在线状态派生（003）、策略定义/分配/下发/回执（004/005）、真实设备模拟器全功能（006）、审计查询与哈希链（007）、补丁基线比对（008）、版本兼容矩阵（009）、仪表盘汇总（010）。

**已确认的四项口径（用户 2026-12-26 拍板，均为推荐方案）**：
1. 入网鉴权：**注册令牌 + 设备令牌**（覆盖 backlog A3）。
2. 分组归属：**多对多 + 预留 `rule_json` 字段**（C1 后续迭代实现自动归组）。
3. 设备字段：**核心 + 归属/资产字段**（C2）。
4. 演示方式：**管理台提供「模拟注册」入口**（A6/006 后续独立扩展）。

## 2. 数据模型（Alembic 迁移 `0002_device_groups`，可升降级）

所有时间字段 UTC；所有对外字段 camelCase，DB 列 snake_case。

### 2.1 `enrollment_token`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `name` | String(64) NOT NULL UNIQUE | 令牌名称，1~64 字符 |
| `token_hash` | String(64) NOT NULL UNIQUE | `sha256(明文令牌)` hex；明文不落库、不进日志、不进审计 |
| `expires_at` | DateTime NOT NULL | 过期时间，创建时 `now + expires_in_minutes`，有效期 1~10080 分钟（≤7 天） |
| `max_uses` | Integer NOT NULL | 最大使用次数 1~100，默认 1（一次性） |
| `used_count` | Integer NOT NULL DEFAULT 0 | 已成功注册次数 |
| `revoked_at` | DateTime NULL | 吊销时间 |
| `created_by` | Integer NOT NULL FK `admin_user.id` | 创建人 |
| `created_at` | DateTime NOT NULL | 创建时间 |

状态派生：`REVOKED`（`revoked_at != NULL`）> `EXHAUSTED`（`used_count >= max_uses`）> `EXPIRED`（`now >= expires_at`）> `ACTIVE`。明文令牌为 `secrets.token_urlsafe(32)`，**仅在创建响应中返回一次**，此后任何接口都不再返回。

### 2.2 `device_group`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `name` | String(64) NOT NULL UNIQUE | 分组名 1~64，去首尾空白 |
| `description` | String(200) NULL | 说明 |
| `rule_json` | Text NULL | 预留 C1 动态规则分组，本轮**只存不解释** |
| `created_by` | Integer NOT NULL FK `admin_user.id` | 创建人 |
| `created_at` / `updated_at` | DateTime NOT NULL | 时间戳 |

### 2.3 `device`

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `device_id` | String(128) NOT NULL UNIQUE | 设备唯一标识（客户端自报或模拟生成），3~128，`^[A-Za-z0-9._:-]+$` |
| `device_token_hash` | String(64) NOT NULL UNIQUE | `sha256(设备令牌)` hex；设备令牌 `secrets.token_urlsafe(32)` 仅注册响应返回一次 |
| `serial` | String(128) NULL | 序列号 |
| `brand` / `model` | String(64) NULL | 品牌 / 型号 |
| `android_version` | String(32) NULL | 如 `14` / `15` |
| `api_level` | Integer NULL | 20~40 |
| `rom` | String(64) NULL | ROM 标识 |
| `security_patch_level` | String(10) NULL | SPL `YYYY-MM-DD`（允许 `YYYY-MM-01` / `YYYY-MM-05` 两档），正则校验 |
| `status` | String(16) NOT NULL DEFAULT `ACTIVE` | `ACTIVE` / `DISABLED` / `RETIRED` |
| `department` | String(64) NULL | 归属部门（C2） |
| `owner` | String(64) NULL | 责任人（C2） |
| `location` | String(128) NULL | 位置（C2） |
| `asset_no` | String(64) NULL | 资产编号（C2） |
| `registered_at` | DateTime NOT NULL | 注册时间 |
| `last_seen_at` | DateTime NULL | 最后心跳时间，本轮恒为 NULL，由 003 写入并派生在线状态 |
| `created_at` / `updated_at` | DateTime NOT NULL | 时间戳 |

### 2.4 关联表

- `enrollment_token_group(token_id FK, group_id FK)` PK 复合：注册令牌预绑分组，注册成功后自动成为新设备成员。
- `device_group_member(device_id FK, group_id FK, joined_at)` PK 复合：设备与分组多对多。

所有删除按「被引用不可删/显式清理关联」处理，详见 §4。

## 3. API 契约

统一响应 `{code, message, data}`、分页 `{items, total, page, size}`、错误码沿用 `0 / 1001~1007 / 5000`（**不新增错误码**），请求模型继承 `ApiModel`（camelCase、`extra="forbid"`）。

### 3.1 设备端（`/api/device/v1/*`，不受管理台 RBAC 管控，独立鉴权）

| 方法与路径 | 鉴权 | 请求 | 响应 |
|---|---|---|---|
| `POST /api/device/v1/register` | 注册令牌（请求体） | `{enrollmentToken, deviceId, serial?, brand?, model?, androidVersion?, apiLevel?, rom?, securityPatchLevel?}` | `{deviceId, deviceToken, groupIds, status, registeredAt}`（deviceToken 仅此一次） |
| `GET /api/device/v1/me` | `Authorization: Bearer <deviceToken>` | 无 | 当前设备主数据 + `groupIds` + `status`（不含任何哈希） |

- 注册令牌无效/过期/已吊销/已用尽 → 400 / `1006`，统一文案「注册令牌无效或已过期」；`deviceId` 已存在 → 409 / `1005`「设备标识已存在」；字段非法 → 422 / `1001`。
- 注册事务原子性：令牌 `used_count+1`、设备落库、令牌预绑分组写入成员表三步同一事务；任一步失败整体回滚。
- 设备令牌鉴权：查 `sha256(token)` → 设备存在且 `status == ACTIVE` 方放行，否则 401 / `1002`「设备令牌无效或已失效」。

### 3.2 管理端（受 001 动态角色授权，权限目录按模块「设备管理」登记 10 项）

| 方法与路径 | 权限键 | 说明 |
|---|---|---|
| `GET /api/devices` | `GET /api/devices` | 分页 `{page,size,keyword?,groupId?,status?}`；keyword 匹配 deviceId/serial/brand/model/assetNo |
| `PATCH /api/devices/{id}` | `PUT /api/devices` | 改归属/资产字段与 serial/brand/model |
| `POST /api/devices/{id}/disable` | `PUT /api/devices` | 禁用并即时吊销设备令牌 |
| `POST /api/devices/{id}/enable` | `PUT /api/devices` | 启用（设备令牌不恢复，须重新注册） |
| `POST /api/devices/{id}/retire` | `PUT /api/devices` | 退役并即时吊销设备令牌 |
| `DELETE /api/devices/{id}` | `DELETE /api/devices` | 删除设备与全部成员关联（审计保留 deviceId） |
| `GET /api/device-groups` | `GET /api/device-groups` | 列表（含成员数、可带 keyword） |
| `POST /api/device-groups` | `POST /api/device-groups` | 新建分组（可带 `ruleJson`，仅保存） |
| `PUT /api/device-groups/{id}` | `PUT /api/device-groups` | 改名/说明/`ruleJson` |
| `DELETE /api/device-groups/{id}` | `DELETE /api/device-groups` | 删除空分组 |
| `POST /api/device-groups/{id}/members` | `PUT /api/device-groups` | 批量加入设备 `{deviceIds:[...]}`（幂等） |
| `DELETE /api/device-groups/{id}/members/{deviceId}` | `PUT /api/device-groups` | 移出成员 |
| `GET /api/enrollment-tokens` | `GET /api/enrollment-tokens` | 列表（含派生状态、已用次数、预绑分组，**不含哈希/明文**） |
| `POST /api/enrollment-tokens` | `POST /api/enrollment-tokens` | 创建 `{name, expiresInMinutes, maxUses, groupIds?}` → 返回明文 `token` **一次** |
| `POST /api/enrollment-tokens/{id}/revoke` | `PUT /api/enrollment-tokens` | 吊销（幂等） |
| `POST /api/enrollment-tokens/{id}/simulate-register` | `POST /api/enrollment-tokens` | 管理台模拟注册：`{deviceId?, brand?, model?, androidVersion?, apiLevel?, rom?, securityPatchLevel?}` → 调用与 `/api/device/v1/register` **同一注册服务**，返回 `{deviceId, deviceToken, groupIds, status, registeredAt}`（deviceToken 仅此一次） |

权限键共 10 项：`GET /api/devices`、`PUT /api/devices`、`DELETE /api/devices`、`GET /api/device-groups`、`POST /api/device-groups`、`PUT /api/device-groups`、`DELETE /api/device-groups`、`GET /api/enrollment-tokens`、`POST /api/enrollment-tokens`、`PUT /api/enrollment-tokens`。全量权限键由 15 增至 25，管理员角色自动拥有全部，默认角色仍 0 权限。

## 4. 业务规则与保护

1. 注册令牌创建时 `expiresInMinutes ∈ [1, 10080]`、`maxUses ∈ [1, 100]`；过期/用尽/吊销任一命中即拒绝注册；**吊销不可撤销**。
2. 注册令牌名与分组名各自唯一，重名 409 / `1005`。
3. 明文注册令牌与设备令牌**不落库、不写日志、不写审计 detail、不在列表/详情响应出现**；仅创建/注册/模拟注册响应各返回一次。
4. `deviceId` 全局唯一；**禁用或退役的设备不可重复注册**（保留 deviceId 占用，409 / `1005`）。
5. 设备禁用/退役后设备令牌即时失效；启用不恢复旧设备令牌。处于 `ACTIVE` 的设备可凭有效注册令牌**重新注册以换发新设备令牌**（同一事务更新令牌哈希、刷新注册时间与可选元数据、幂等补齐预绑分组并消耗一次令牌次数；实现「启用后恢复入网」闭环，不新增设备记录、不新增 AC）。
6. 分组下有设备成员时不可删除 → 400 / `1006`「该分组下仍有设备，无法删除」。
7. `rule_json` 仅保存合法 JSON（≤4096 字节），本轮不解析、不影响成员关系。
8. 模拟注册与真实设备注册共用同一服务与事务，令牌消耗、审计、预绑分组完全一致；模拟设备 `deviceId` 未传时自动生成 `SIM-<12位大写十六进制>`。
9. 设备端接口不在 001 权限目录内，使用独立设备令牌鉴权；管理台接口未登记新权限键的一律默认拒绝（延续 001 默认拒绝原则）。

## 5. 审计事件（扩展 `AuditAction`，延续独立会话写入）

新增 13 个 action：`ENROLLMENT_TOKEN_CREATE`、`ENROLLMENT_TOKEN_REVOKE`、`DEVICE_REGISTER`、`DEVICE_UPDATE`、`DEVICE_DISABLE`、`DEVICE_ENABLE`、`DEVICE_RETIRE`、`DEVICE_DELETE`、`DEVICE_GROUP_CREATE`、`DEVICE_GROUP_UPDATE`、`DEVICE_GROUP_DELETE`、`DEVICE_GROUP_MEMBER_ADD`、`DEVICE_GROUP_MEMBER_REMOVE`。

- 设备端注册的 `actor_type = DEVICE`、`actor_id = device.id`（沿用 001 `audit_log.actor_id` 的 INTEGER 列，避免改表破坏 001 回归）、`target_id = deviceId[:64]`、`detail` 含完整 `deviceId`；管理端操作 `actor_type = ADMIN`。
- `detail` 只记非敏感字段（tokenName、deviceId、groupId、状态变化、数量），**禁止**明文注册令牌、设备令牌、任何哈希值。
- 001 原有 19 个 action 不变，全量 32 个（由真实操作触发的验证范围为本 feature 的 13 个 + 001 回归 19 个）。

## 6. 前端规格（延续 012 模块化与分组菜单）

### 6.1 菜单与路由

`src/router/menus.ts` 在「工作台」之后、「系统管理」之前新增一级分组 **「设备管理」**：

| 二级页面 | 路径 | 权限 |
|---|---|---|
| 设备列表 | `/devices` | `GET /api/devices` |
| 分组管理 | `/device-groups` | `GET /api/device-groups` |
| 注册令牌 | `/enrollment-tokens` | `GET /api/enrollment-tokens` |

空分组自动隐藏、默认展开当前分组、顶栏标题取 `meta.title`，机制沿用 012。

### 6.2 模块目录

新增 `src/modules/device/`：`api/{devices,groups,tokens}.ts`、`views/{DevicesView,DeviceGroupsView,EnrollmentTokensView}.vue`、`components/{DeviceEditDialog,GroupMembersDialog,TokenCreateDialog,SimulateRegisterDialog}.vue`。共享层沿用 `src/shared/`，不新增依赖。

### 6.3 页面要点

- **注册令牌页**：创建弹窗（名称 / 有效期分钟 / 最大次数 / 预绑分组多选）→ 成功后模态展示明文令牌一次（复制按钮 + 关闭后不再显示，提示「仅显示一次」）；列表展示名称、派生状态、已用/最大次数、到期时间、预绑分组，行操作「吊销」（二次确认）与「模拟注册」。模拟注册弹窗可填模拟设备元数据，成功后模态展示设备令牌一次。
- **设备列表页**：分页、keyword、分组/状态筛选；表格展示核心字段 + 归属/资产字段 + 状态；行操作「编辑归属」「禁用/启用」「退役」「删除」（除启用外均二次确认）。
- **分组管理页**：分组 CRUD + 「成员管理」弹窗（从设备列表勾选加入/移出）；`ruleJson` 在表单中以只读/高级字段展示，提示「预留，当前不生效」。

## 7. 用户故事与验收标准

### US-01 注册令牌管理（AC-01~AC-10）

- **AC-01** 管理员可创建注册令牌（名称、有效期 1~10080 分钟、最大次数 1~100、可选预绑多个分组），响应仅一次返回明文 `token`，且为 `secrets.token_urlsafe(32)` 级别随机值。
- **AC-02** 数据库只存 `sha256(token)`，DB 文件与响应列表/详情中均搜不到明文注册令牌。
- **AC-03** 令牌列表展示派生状态（ACTIVE/EXHAUSTED/EXPIRED/REVOKED）、已用/最大次数、到期时间与预绑分组，不含哈希或明文。
- **AC-04** 管理员可吊销令牌，吊销后不可再用于注册；重复吊销幂等。
- **AC-05** 达到 `maxUses` 的令牌自动不可再用，状态派生为 EXHAUSTED。
- **AC-06** 超过 `expiresAt` 的令牌自动不可再用，状态派生为 EXPIRED（用可注入时钟冻结测试，禁止真实 sleep）。
- **AC-07** 令牌名唯一，重名 409 / `1005`。
- **AC-08** 非法有效期（0、10081、非整数）、非法 maxUses（0、101）、未知 groupId、缺少必填字段均 422 / `1001`。
- **AC-09** 创建令牌写 `ENROLLMENT_TOKEN_CREATE` 审计，吊销写 `ENROLLMENT_TOKEN_REVOKE`，detail 不含明文与哈希。
- **AC-10** 未授权角色访问注册令牌接口一律 403 / `1003` + `ACCESS_DENIED`。

### US-02 设备注册与设备令牌鉴权（AC-11~AC-20）

- **AC-11** 设备凭有效注册令牌 + 合法 `deviceId` 调 `POST /api/device/v1/register` 成功，返回 `deviceId`、一次性 `deviceToken`、`groupIds`、`status`、`registeredAt`。
- **AC-12** 注册令牌预绑的分组自动写入 `device_group_member`。
- **AC-13** 注册事务原子性：令牌 `used_count+1`、设备落库、成员写入在同一事务；任一失败全部回滚（构造重复 deviceId 断言 used_count 不变）。
- **AC-14** 无效/过期/吊销/用尽的注册令牌均 400 / `1006`，统一文案「注册令牌无效或已过期」。
- **AC-15** 重复 `deviceId` 注册 409 / `1005`「设备标识已存在」，不消耗令牌次数。
- **AC-16** `deviceId` 格式非法（长度、允许字符集）、`apiLevel` 越界、`securityPatchLevel` 格式非法均 422 / `1001`。
- **AC-17** DB 只存 `sha256(deviceToken)`，明文设备令牌不落库、不进日志/审计/任何查询响应。
- **AC-18** `GET /api/device/v1/me` 用设备令牌返回本设备主数据与 `groupIds`，不含任何哈希；无令牌/伪造令牌/管理台 access token 均 401 / `1002`。
- **AC-19** 设备禁用或退役后，原设备令牌立即失效（401 / `1002`「设备令牌无效或已失效」）。
- **AC-20** 注册成功写 `DEVICE_REGISTER` 审计（`actor_type=DEVICE`、`actor_id=deviceId`），detail 不含任何令牌或哈希。

### US-03 设备主数据管理（AC-21~AC-28）

- **AC-21** `GET /api/devices` 支持分页、`keyword`（deviceId/serial/brand/model/assetNo 模糊匹配）、`groupId`、`status` 筛选，返回 `{items,total,page,size}`。
- **AC-22** 响应字段按白名单输出 camelCase，不含 `deviceTokenHash` 等敏感列。
- **AC-23** `PATCH /api/devices/{id}` 可改 serial/brand/model/department/owner/location/assetNo，非法字段 422 / `1001`（`extra="forbid"`）。
- **AC-24** 禁用/启用/退役三种状态流转正确：禁用与退役即时吊销设备令牌；启用不恢复旧设备令牌；已退役设备不可再启用（400 / `1006`）。
- **AC-25** `DELETE /api/devices/{id}` 删除设备与全部成员关联后，分组成员数同步减少；审计保留 deviceId。
- **AC-26** 未知设备 id 返回 404 / `1004`。
- **AC-27** 更新归属、禁用、启用、退役、删除分别写 `DEVICE_UPDATE`、`DEVICE_DISABLE`、`DEVICE_ENABLE`、`DEVICE_RETIRE`、`DEVICE_DELETE` 审计。
- **AC-28** 归属/资产字段与 SPL 在 DB 中有对应列（`department/owner/location/asset_no/security_patch_level`），且为空时正常展示，不阻塞注册。

### US-04 分组与成员管理（AC-29~AC-36）

- **AC-29** 分组 CRUD：创建、列表（含成员数）、改名/说明/更新 `ruleJson`、删除空分组。
- **AC-30** 分组名唯一，重名 409 / `1005`；删除有成员分组 400 / `1006`「该分组下仍有设备，无法删除」。
- **AC-31** 一个设备可加入多个分组；一个分组可包含多个设备（多对多）。
- **AC-32** `POST /api/device-groups/{id}/members` 批量加入幂等，重复加入不报错不重复计成员数。
- **AC-33** `DELETE /api/device-groups/{id}/members/{deviceId}` 移出成员；移出不存在成员 404 / `1004`。
- **AC-34** `ruleJson` 仅保存合法 JSON（≤4096 字节），非法 JSON 或超限 422 / `1001`，且本轮不影响成员关系。
- **AC-35** `GET /api/devices?groupId=X` 只返回该分组设备；移除成员后查询结果同步减少。
- **AC-36** 分组增删改与成员增删分别写 `DEVICE_GROUP_CREATE/UPDATE/DELETE`、`DEVICE_GROUP_MEMBER_ADD/REMOVE` 审计。

### US-05 模拟注册与权限（AC-37~AC-42）

- **AC-37** `POST /api/enrollment-tokens/{id}/simulate-register` 与真实注册共用同一服务：令牌消耗、预绑分组、审计、设备令牌生成规则完全一致。
- **AC-38** 未传 `deviceId` 时生成 `SIM-<12位大写十六进制>` 唯一标识；传入时按 AC-15/16 校验。
- **AC-39** 模拟注册响应中的设备令牌仅此一次，DB 只存哈希。
- **AC-40** 10 个新权限键全部登记进 `core/permissions.py`，`GET /api/permissions` 返回新增「设备管理」分组且键数由 15 增至 25。
- **AC-41** 管理员角色自动获得全部 25 项权限；默认角色仍 0 权限，访问任一新端点 403 / `1003` + `ACCESS_DENIED`。
- **AC-42** 给自定义角色勾选部分设备管理权限后，同 token 下一次请求即生效；取消勾选后即时失效（延续 001 即时生效语义）。

### US-06 前端（AC-43~AC-50）

- **AC-43** 左侧新增一级分组「设备管理」，含「设备列表」「分组管理」「注册令牌」，按对应 GET 权限过滤，空分组隐藏（延续 012）。
- **AC-44** 新路由 `/devices`、`/device-groups`、`/enrollment-tokens` 的权限守卫与 012 一致，无权限提示「无权限」并回 `/overview`。
- **AC-45** 注册令牌创建成功后明文令牌模态展示且仅展示一次；列表页不出现明文或哈希。
- **AC-46** 模拟注册入口在注册令牌页，成功后设备令牌模态展示一次，页面可跳转设备列表查看新设备。
- **AC-47** 设备列表支持分页/搜索/分组与状态筛选、编辑归属、禁用/启用/退役/删除（危险操作二次确认）。
- **AC-48** 分组管理支持 CRUD 与成员管理弹窗；有成员分组删除按钮的后端 1006 文案由 `ElMessage` 原样展示。
- **AC-49** 前端请求层沿用 `src/shared/http.ts`，新模块 API 放在 `src/modules/device/api/`，不引入新依赖、不出现 `any` / `@ts-ignore`。
- **AC-50** 浏览器实测 001/012 菜单与权限回归不破（工作台/系统管理/个人中心 + 设备管理四组）。

### US-07 质量与文档（AC-51~AC-54）

- **AC-51** Alembic 迁移 `0002_device_groups` 可升可降，空库 `upgrade head` 一次到位；不改动 001 表结构。
- **AC-52** 后端新增自动化测试 `test_ac01_*` ~ `test_ac42_*`（按本 spec 编号命名），覆盖上述后端 AC 正/负向与存储密文核对；001 全部 76 项零回归。
- **AC-53** 前端 `npm run type-check`、`npm run build` 0 错；真实浏览器联调覆盖 AC-43~AC-50 与 1007 重试回归。
- **AC-54** 产出 `docs/verification/002-device-groups.md`，回填 `specs/backlog.md` A3/C2 状态为「已覆盖（002）」、A4/C1/C4/A6 状态注明本轮预留/部分覆盖，同步 README 目录树、演示导览与文档导航。

## 8. 边界与风险

| 风险 | 缓解 |
|---|---|
| 设备端暴露面无管理台认证 | 仅开放 register 与 me 两端点；设备令牌与注册令牌均只存哈希、一次性回显、状态即时校验；注册失败写审计口径同 001 不泄密 |
| 注册令牌被批量刷设备 | `maxUses ≤ 100`、`expiresInMinutes ≤ 10080`、可随时吊销；限流列入 backlog H6（非本轮） |
| 分组规则字段被误用 | `ruleJson` 只存不解释，前端显式提示「预留，当前不生效」，测试断言不影响成员关系 |
| 多对多成员表膨胀 | 主键复合索引 `(device_id, group_id)`；海量设备性能与在线状态归 003/H9 |

## 9. DoD

1. AC-01~AC-54 逐条满足并有对应验证记录。
2. 后端 `pytest` 全绿（含 001 的 76 项零回归）、`ruff check .` 0 错；Alembic 升降级通过。
3. 前端 `type-check` / `build` 0 错；真实浏览器完成设备注册与分组全流程演示、权限与 1007 回归。
4. 存储核对：DB 二进制搜不到明文注册令牌与设备令牌；审计 13 个新 action 全部由真实操作触发且 detail 无敏感信息。
5. 文档同步完成，commit 可追溯并推送 `origin/main`。

## 10. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-12-26 | 用户确认四项口径后冻结 Approved，AC-01~AC-54 |
| v1.1 | 2026-12-26 | 实施阶段澄清两处口径：① §5 设备端注册审计 `actor_id` 为设备整数主键（不改 001 表结构、不破 001 回归），完整 `deviceId` 记在 `target_id` 与 `detail`；② §4.4/§4.5 消除「启用不恢复旧令牌」与「禁用/退役不可重复注册」的张力——`ACTIVE` 设备允许凭有效注册令牌重新注册换发新令牌，禁用/退役仍拒绝。不新增 AC、不改表结构 |
