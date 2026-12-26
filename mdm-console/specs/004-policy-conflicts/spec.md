# 004 策略管理与冲突检测 — 规格说明

- 状态：Approved v1（2026-12-26 用户回复「确认」冻结；四项口径均为用户选定方案。后续变更须版本 +1 并说明原因）
- 创建日期：2026-12-26
- 依据：`specs/000-constitution.md` v1.1、`specs/002-device-groups/spec.md` Approved v1.1、`specs/003-device-heartbeat/spec.md` Approved v1.2、`specs/012-navigation-modularity/spec.md` Approved、`specs/backlog.md`（B1 冲突与优先级 / B2 策略版本 / B4 字段 × 版本能力差异）、`docs/development-standards.md`
- 复用既有资产：设备与分组主数据（002）、`device.api_level` 与 `online` 派生（003）、动态角色授权与 `ACCESS_DENIED` 审计（001）、审计独立会话 `app/audit.record()`、可注入时钟 `clock.now()`

## 1. 背景与范围

招标要求「策略下发」；策略是 MDM 的核心业务对象：管理员定义一组设备控制项（如禁相机、禁蓝牙、密码最低长度、锁屏超时、强制加密等），把策略分配到分组或单台设备。由于一台设备可通过多个分组 + 直挂同时命中多个策略，**策略冲突**（同一字段被赋不同值）必须可发现、可解释、可裁定，否则下发到设备端就会出现不确定行为（backlog B1）。本 feature 建立：**策略字段目录 → 策略 CRUD（白名单校验）→ 显式优先级与版本快照 → 分组/设备分配 → 多策略冲突实时检测与裁定预览 → 低版本设备的字段兼容提示**。

**不做**（归其他 feature）：指令生成/设备拉取/回执/双层状态/drift/生效策略（005）、设备模拟器全功能（006）、审计查询与哈希链（007）、补丁基线（008）、版本兼容矩阵与分布（009）、仪表盘（010）、策略自动归组（`device_group.rule_json` 的 C1 后续迭代）、版本 diff/回滚（迭代 2）。

**四项已确认口径（用户 2026-12-26 选定，均为推荐方案）**：
1. **策略体：固定字段白名单**。预置 9 个常见设备控制项（§2.1），类型与取值范围严格校验；每个字段带 `minApiLevel`，对已上报低版本设备给出「不支持字段」提示但不阻断保存/启用（B4）。
2. **冲突：显式 priority + 冲突清单**。策略带 `priority`（1~100，越大越优先）；同一设备经分组/直挂命中多个 ACTIVE 策略且同一字段取值不同即判冲突，输出冲突清单；未解决冲突的裁定规则为「priority 高者胜，同 priority 取更严格值」，**实际生效值计算与下发留给 005**（B1）。
3. **分配对象：分组 + 单设备**（多对多，一台设备可同时命中多个策略；不含排除例外，留迭代）。
4. **生命周期：状态机 + 版本快照**。`DRAFT / ACTIVE / DISABLED`；每次修改 `version+1` 并写入 `policy_version` 快照表（只留快照，diff/回滚留迭代 2）；仅 `ACTIVE` 策略参与冲突检测与后续下发（B2 先做版本号）。

## 2. 数据模型

### 2.1 策略字段目录（`POLICY_FIELDS`，代码内元数据，单一事实来源，经 `GET /api/policy-fields` 暴露）

| key（camelCase） | 含义 | 类型 | 取值范围 / 约束 | minApiLevel | 严格方向（冲突同优先级裁定用） |
|---|---|---|---|---|---|
| `cameraDisabled` | 禁用相机 | bool | true / false | 21 | true 更严格 |
| `bluetoothDisabled` | 禁用蓝牙 | bool | true / false | 21 | true 更严格 |
| `usbDebuggingDisabled` | 禁用 USB 调试 | bool | true / false | 21 | true 更严格 |
| `installUnknownSourcesDisabled` | 禁止安装未知来源应用 | bool | true / false | 21 | true 更严格 |
| `wifiDisabled` | 禁用 Wi-Fi | bool | true / false | 21 | true 更严格 |
| `screenLockTimeoutSeconds` | 锁屏超时（秒） | int | 15 ~ 3600 | 23 | 数值**小**更严格 |
| `passwordMinLength` | 密码最小长度 | int | 4 ~ 16 | 21 | 数值**大**更严格 |
| `storageEncryptionRequired` | 要求存储加密 | bool | true / false | 23 | true 更严格 |
| `screenCaptureDisabled` | 禁止截屏 | bool | true / false | 21 | true 更严格 |

> `minApiLevel` 为演示基线元数据（真实项目按 Android Enterprise / DevicePolicyManager 能力校准）；本 feature 只用它做兼容提示，不校验设备真实能力。字段类型为严格类型：bool 字段不接受 `0/1/"true"`，int 字段不接受字符串或小数。

策略体 `body` 为 JSON 对象：key 必须全部属于上表（未知 key → 422）；至少包含 1 个字段（`{}` → 422）；序列化后 ≤ 4096 字节。

### 2.2 `policy`（Alembic 迁移 `0003_policies`，可升降级）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `name` | String(64) NOT NULL UNIQUE | 策略名，1~64 字符，去首尾空白 |
| `description` | String(200) NULL | 说明 |
| `priority` | Integer NOT NULL DEFAULT 50 | 优先级 1~100，越大越优先 |
| `status` | String(16) NOT NULL DEFAULT `DRAFT` | `DRAFT` / `ACTIVE` / `DISABLED` |
| `version` | Integer NOT NULL DEFAULT 1 | 当前版本号，每次修改 +1 |
| `body_json` | Text NOT NULL | 策略体（白名单字段 JSON，≤4096 字节） |
| `created_by` / `updated_by` | Integer NOT NULL FK `admin_user.id` | 创建人 / 最近修改人 |
| `created_at` / `updated_at` | DateTime NOT NULL | 时间戳（UTC） |

### 2.3 `policy_version`（快照，只追加不改写）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `policy_id` | Integer NOT NULL FK `policy.id` ON DELETE CASCADE | 所属策略 |
| `version` | Integer NOT NULL | 版本号，`UNIQUE(policy_id, version)` |
| `name` / `description` / `priority` / `body_json` | 同 `policy` | 该版本完整快照 |
| `created_by` | Integer NOT NULL FK `admin_user.id` | 该版本产生人 |
| `created_at` | DateTime NOT NULL | 该版本产生时间 |

规则：创建策略即写 `version=1` 快照；每次成功修改策略（无论改了哪个字段）`version+1` 并追加一条快照；删除策略时快照随之级联删除。

### 2.4 `policy_assignment`（分配关系）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `policy_id` | Integer NOT NULL FK `policy.id` ON DELETE CASCADE | 所属策略 |
| `target_type` | String(8) NOT NULL | `GROUP` / `DEVICE` |
| `target_id` | Integer NOT NULL | 分组主键或设备主键 |
| `assigned_by` | Integer NOT NULL FK `admin_user.id` | 分配人 |
| `assigned_at` | DateTime NOT NULL | 分配时间 |

约束：`UNIQUE(policy_id, target_type, target_id)`；索引 `(target_type, target_id)`。分组/设备被删除时，由 002 的删除逻辑在同一事务内清理对应 `policy_assignment` 行（不悬挂）。

## 3. API 契约

统一响应 `{code, message, data}`、分页 `{items,total,page,size}`、错误码沿用现有 `0 / 1001~1007 / 5000`（**不新增错误码**）；请求模型继承 `ApiModel`（camelCase、`extra="forbid"`）。

### 3.1 新增管理端端点（均受 001 动态角色授权，新权限键 12 个）

| 方法与路径 | 权限键 | 请求 / 查询 | 响应 |
|---|---|---|---|
| `GET /api/policy-fields` | `GET /api/policy-fields` | 无 | `{items:[{key,label,type,minApiLevel,strictness,constraints}]}`（9 项，顺序同 §2.1） |
| `GET /api/policies` | `GET /api/policies` | `page,size,keyword?,status?` | 分页 `PolicyListItem`（含 `id,name,description,priority,status,version,fieldCount,assignmentCount,updatedAt`） |
| `POST /api/policies` | `POST /api/policies` | `{name, description?, priority?, body}` | `PolicyDetail`（`status=DRAFT, version=1`） |
| `GET /api/policies/{policy_id}` | `GET /api/policies/{policy_id}` | 无 | `PolicyDetail`（含 `body`、`assignments`、`fieldWarnings`、`conflictCount`） |
| `PUT /api/policies/{policy_id}` | `PUT /api/policies/{policy_id}` | 部分字段 `{name?, description?, priority?, body?}` | `PolicyDetail`（`version+1`） |
| `DELETE /api/policies/{policy_id}` | `DELETE /api/policies/{policy_id}` | 无 | `null` |
| `POST /api/policies/{policy_id}/enable` | `POST /api/policies/{policy_id}/enable` | 无 | `PolicyDetail`（`status=ACTIVE`） |
| `POST /api/policies/{policy_id}/disable` | `POST /api/policies/{policy_id}/disable` | 无 | `PolicyDetail`（`status=DISABLED`） |
| `GET /api/policies/{policy_id}/versions` | `GET /api/policies/{policy_id}/versions` | 无 | `{items:[{version,name,description,priority,body,createdByUsername,createdAt}]}` 倒序 |
| `POST /api/policies/{policy_id}/assignments` | `POST /api/policies/{policy_id}/assignments` | `{targetType:"GROUP"|"DEVICE", targetIds:[int,...]}` | `PolicyDetail.assignments`（批量幂等） |
| `DELETE /api/policies/{policy_id}/assignments/{assignment_id}` | `DELETE /api/policies/{policy_id}/assignments/{assignment_id}` | 无 | `null` |
| `GET /api/policy-conflicts` | `GET /api/policy-conflicts` | `policyId?` | `{items:[ConflictItem], total}`（无分页） |

`ConflictItem`：`{field, values:[{policyId, policyName, priority, value}]（按 priority 降序、同 priority 按严格度降序）, preferredPolicyId, affectedDeviceCount, affectedDevices:[deviceId,...]（最多 50 条 + devicesTruncated 标记）}`。

### 3.2 错误语义（沿用现有错误码）

- 校验失败（未知字段 / 类型错误 / 越界 / 空 body / 超 4096 字节 / priority 越界 / 空 targetIds / targetType 非法）→ 422 / `1001`；文案可机读区分（如「策略体包含未知字段」）。
- 未知策略 id / 未知分配 id / 未知分组或设备 → 404 / `1004`（分组「分组不存在」、设备「设备不存在」沿用 002 文案）。
- 策略名重复 → 409 / `1005`「策略名称已存在」。
- 非法状态流转 → 400 / `1006`「当前状态不允许该操作」。
- 未授权 → 403 / `1003` + `ACCESS_DENIED`（001 既有机制）。

## 4. 业务规则

1. **字段校验（严格白名单）**：`body` 必须是 JSON 对象且仅含 §2.1 的 9 个 key；bool 字段值必须为 JSON boolean；int 字段必须为 JSON 整数（非 bool、非 float）且在范围内；`{}` 不允许；规范化序列化后 ≤4096 字节。任何违反 → 422/`1001`。
2. **版本**：创建→`version=1` + 快照；每次成功 `PUT`（即使只改 `description` 或值不变）→`version+1` + 追加快照；快照不可改、不可删（除策略删除级联）；`policy.version` 恒等于最新快照版本号。
3. **状态机**：`DRAFT → ACTIVE`（enable）、`ACTIVE → DISABLED`（disable）、`DISABLED → ACTIVE`（enable）。其余迁移（`DRAFT` 直接 disable）→ 400/`1006`；对已是目标状态的重复调用（如对 ACTIVE 再 enable）幂等返回 200 且不新增审计、不升版本。**仅 `ACTIVE` 策略参与冲突检测与后续下发**；停用保留全部分配，重新启用后恢复参与。
4. **分配**：`targetType ∈ {GROUP, DEVICE}`；`targetIds` 非空、去重、每个目标必须存在（否则 404/`1004`）；按 `(policy_id, target_type, target_id)` 幂等：已存在的跳过，不报错、不重复计数；允许对 `DRAFT/ACTIVE/DISABLED` 任意状态分配。同一设备经多条路径（多个分组 + 直挂）命中同一策略只计一次命中。
5. **命中关系**：设备 D 命中策略 P ⇔ P 的某条分配满足 `(GROUP, g)` 且 D∈g 或 `(DEVICE, D.id)`。冲突只在 **ACTIVE** 策略间判定。
6. **冲突判定**：对每台设备 D、每个字段 f，收集 D 命中的全部 ACTIVE 策略在 f 上的取值集合；若集合大小 ≥2 → 冲突（设备 × 字段）。同一冲突项按字段聚合：列出涉及的全部策略与取值、受影响设备数/设备列表。
7. **裁定规则（优先级 + 严格度）**：冲突项的 `preferredPolicyId` = 优先级最高的策略；若最高优先级并列，取字段严格方向上的更严格值所属策略（bool：true；`passwordMinLength`：大；`screenLockTimeoutSeconds`：小；并列同级不同值必可分出唯一更严格者）。`values` 按 `priority` 降序、同 `priority` 按严格度降序排列。**本 feature 只输出裁定预览（preferredPolicyId），不计算/不落库最终生效值**（生效策略与下发归 005）。
8. **读时实时**：冲突清单不缓存、不落表，每次请求按当前策略/分配/设备/成员关系实时计算；新增/移除分配、启用/停用、修改优先级或取值后立即反映。
9. **版本兼容提示（B4）**：对策略当前的分配命中设备，若 `device.api_level` 非空且 `< 字段.minApiLevel`，该字段进入 `fieldWarnings`：`{field, minApiLevel, affectedDeviceCount, sampleDevices:[...]}`；不阻断保存/启用；`api_level` 为空的设备不计入 warning；无分配时为空。
10. **清理联动**：删除分组（002 `delete_group`，仅允许空分组）或删除设备（002 `delete_device`）时，同一事务内删除指向该目标的 `policy_assignment`，避免悬挂；不改变 002 的既有返回与错误语义（002 测试仅允许在涉及计数处按本规格同步，见 AC-44）。
11. **权限**：新增 12 个权限键（§3.1）；全量权限键 25→37；管理员角色自动拥有全部，默认角色仍 0 权限；其余既有端点权限语义不变。

## 5. 审计事件（扩展 `AuditAction`，独立会话写入）

新增 7 个 action：`POLICY_CREATE`、`POLICY_UPDATE`、`POLICY_ENABLE`、`POLICY_DISABLE`、`POLICY_DELETE`、`POLICY_ASSIGN`、`POLICY_UNASSIGN`（全量 33→40）。

- `actor_type = ADMIN`、`actor_id = admin.id`、`target_type = POLICY`（新增 `AuditTargetType.POLICY`；`device_group`/`device` 目标清理时审计仍随策略分配动作，不为清理单独写 action）、`target_id = str(policy.id)`。
- `detail` 只记非敏感字段：`UPDATE` 记 `version` 与变更字段名列表（如 `fields=priority,body`）；`ENABLE/DISABLE` 记状态前后值；`ASSIGN/UNASSIGN` 记 `targetType`、`targetId`（或 `count`）、策略名；`DELETE` 记策略名与删除时的 version。
- 幂等重复 `enable`（已 ACTIVE）不写审计；批量分配中全已存在的幂等调用不写 `POLICY_ASSIGN`（有新增才写 1 条，`detail.count` 为新分配数量）。
- 001 的 19 个、002 的 13 个、003 的 1 个 action 不变；既有测试中 `len(AuditAction)`、权限键数断言按本规格同步（见 AC-44、AC-45）。

## 6. 前端规格（延续 012 模块化、002/003 的 `modules/` 分包）

### 6.1 菜单与路由

`src/router/menus.ts` 在「设备管理」之后、「系统管理」之前新增一级分组 **「策略管理」**：

| 二级页面 | 路径 | 权限 |
|---|---|---|
| 策略列表 | `/policies` | `GET /api/policies` |
| 冲突检测 | `/policy-conflicts` | `GET /api/policy-conflicts` |

空分组自动隐藏、当前分组自动展开、顶栏标题取 `meta.title`（012 机制不变）。

### 6.2 模块目录

新增 `src/modules/policy/`：`api/{policies,conflicts}.ts`、`views/{PoliciesView,PolicyConflictsView}.vue`、`components/{PolicyEditDialog,PolicyAssignDialog,PolicyVersionsDrawer}.vue`；共享类型放 `src/shared/types/index.ts`；共享层沿用 `src/shared/`，不新增依赖。

### 6.3 页面要点

- **策略列表页**：筛选（keyword / 状态下拉）+ 分页；列：名称、优先级、状态 tag（草稿/已启用/已停用）、版本（vN）、分配数、更新时间；行操作：编辑、分配、版本、启用/停用（状态按钮随状态切换，二次确认）、删除（危险二次确认）。顶部「新建策略」。
- **新建/编辑对话框**：名称、说明、优先级（数字 1~100）+ 字段区：字段列表由 `GET /api/policy-fields` 动态渲染（bool → `el-switch`；int → `el-input-number` 带 min/max 与单位提示 `API ≥ N`）；未启用的字段不进入 `body`（只提交已设置字段，至少 1 项）；后端 1001/1005 文案原样展示。
- **分配对话框**：两个页签/区块——按分组（多选分组列表）与按设备（设备列表搜索 + 勾选，展示 deviceId/型号/在线状态），保存调批量分配（幂等）；已分配列表可见并可逐条移除。
- **版本历史抽屉**：倒序时间线，展示 version、时间、操作人、优先级与策略体 JSON 格式化内容（只读）。
- **冲突检测页**：默认列出全部冲突；可按策略下拉过滤（传 `policyId`）；每项展示字段（中文标签 + key）、涉及策略与取值（优先级标签、`preferredPolicyId` 标「建议按此裁定」）、受影响设备数与前若干 deviceId；顶部提示「仅已启用（ACTIVE）策略参与冲突检测；最终生效策略以下发（005）为准」；无冲突显示空态。
- **字段兼容提示**：编辑对话框与详情中如 `fieldWarnings` 非空，展示「字段 X 需 API ≥ N，影响 M 台设备」的提示条（不阻断保存）。

## 7. 用户故事与验收标准

### US-01 字段目录与策略 CRUD（AC-01~AC-13）

- **AC-01** `GET /api/policy-fields` 返回 §2.1 的 9 个字段元数据（key/label/type/minApiLevel/strictness/constraints），顺序稳定。
- **AC-02** `POST /api/policies` 创建策略：`name`（1~64、去首尾空白、唯一）、`description?`、`priority?`（默认 50）、`body` 合法 → 返回 `PolicyDetail`，`status=DRAFT`、`version=1`、`body` 为规范化 JSON。
- **AC-03** 创建即写入 `policy_version` 的 `version=1` 快照（name/description/priority/body/createdBy），内容与策略一致。
- **AC-04** `body` 含未知字段或字段类型错误（bool 字段传 `"true"`/`1`，int 字段传字符串/小数/bool）→ 422 / `1001`。
- **AC-05** `body` 取值越界（`passwordMinLength` 3 或 17、`screenLockTimeoutSeconds` 14 或 3601）或空对象 `{}` → 422 / `1001`（空 body 文案含「至少包含一个控制项」）。
- **AC-06** `body` 非对象（数组/字符串/`null`）或序列化后 >4096 字节 → 422 / `1001`。
- **AC-07** 策略重名（创建或改名撞已有名称）→ 409 / `1005`「策略名称已存在」。
- **AC-08** `GET /api/policies` 支持分页、`keyword`（name/description 模糊匹配）、`status`（DRAFT/ACTIVE/DISABLED）筛选，返回 `{items,total,page,size}`，项含 `priority/status/version/fieldCount/assignmentCount/updatedAt`。
- **AC-09** `GET /api/policies/{id}` 返回 `PolicyDetail`：`id,name,description,priority,status,version,body,assignments,fieldWarnings,conflictCount,createdAt,updatedAt`。
- **AC-10** `PUT /api/policies/{id}` 支持部分更新 `name/description/priority/body`，未知字段或非法值 422 / `1001`，空白请求体 `{}` 合法但按规则处理（见 AC-12）。
- **AC-11** 每次成功 `PUT` 后 `version` 精确 +1，并追加一条与当前 `version` 一致的 `policy_version` 快照；既有快照不可被修改。
- **AC-12** 即使 `PUT` 的字段值与现值完全相同（或 `{}`），也产生新版本快照（版本只增不减，便于审计追溯）。
- **AC-13** 未知策略 id（detail/update/delete/enable/disable/versions/assignments）→ 404 / `1004`。

### US-02 状态机与优先级（AC-14~AC-20）

- **AC-14** 状态流转：`DRAFT→ACTIVE`（enable）、`ACTIVE→DISABLED`（disable）、`DISABLED→ACTIVE`（enable）成功并返回最新 `PolicyDetail`。
- **AC-15** 非法流转：对 `DRAFT` 调 disable → 400 / `1006`「当前状态不允许该操作」；重复调用（对 ACTIVE 再 enable、对 DISABLED 再 disable）幂等返回 200 且不新增审计、不升版本。
- **AC-16** enable/disable 分别写 `POLICY_ENABLE`/`POLICY_DISABLE` 审计（`actor_type=ADMIN`、`target_type=POLICY`、`target_id=str(id)`、detail 含 name 与状态前后值）。
- **AC-17** `priority` 仅接受 1~100 的整数（bool、小数、0、101 → 422 / `1001`）。
- **AC-18** 更新 `priority` 同样使 `version+1` 并写快照；创建时未传 priority 默认 50。
- **AC-19** 仅 `ACTIVE` 策略参与冲突检测：DRAFT/DISABLED 策略即使与 ACTIVE 策略字段冲突也不产生冲突项。
- **AC-20** 停用（DISABLED）策略保留其全部分配行；重新启用后恢复参与冲突检测，无需重新分配。

### US-03 分配（AC-21~AC-27）

- **AC-21** `POST /api/policies/{id}/assignments` 以 `{targetType, targetIds}` 批量分配（GROUP 或 DEVICE），返回更新后的 `assignments`（含 id、targetType、targetId、targetName 解析：分组名或 deviceId）。
- **AC-22** 目标不存在（未知 groupId / deviceId）→ 404 / `1004`（分组「分组不存在」、设备「设备不存在」）；`targetType` 非法、`targetIds` 为空 → 422 / `1001`；重复 id 自动去重。
- **AC-23** 幂等：同一 `(policyId,targetType,targetId)` 重复分配不新增行、不重复计数、不写第二条 `POLICY_ASSIGN` 审计。
- **AC-24** `DELETE /api/policies/{id}/assignments/{assignmentId}` 移除分配；分配不存在或不属于该策略 → 404 / `1004`。
- **AC-25** 一台设备经多个分组 + 直挂命中同一策略只计一次命中（冲突计数与 `affectedDeviceCount` 不重复计）。
- **AC-26** 分配新增与移除分别写 `POLICY_ASSIGN`/`POLICY_UNASSIGN` 审计（detail 含 policyId、name、targetType、targetId 或 count）。
- **AC-27** 删除分组（002）或删除设备（002）时，同一事务内清理指向该目标的 `policy_assignment`，之后冲突清单与相关 `assignmentCount` 不再包含该目标；002 既有删除语义与错误码不变。

### US-04 冲突检测与裁定（AC-28~AC-36）

- **AC-28** 两个 ACTIVE 策略对同一字段赋不同值，且存在设备同时命中两者（同组、或组 + 直挂）→ `GET /api/policy-conflicts` 返回 1 个 `ConflictItem`：`field`、`values`（含两策略的 policyId/policyName/priority/value）、`affectedDeviceCount=1`、`affectedDevices` 含该设备 deviceId。
- **AC-29** 两个 ACTIVE 策略对同一字段赋相同值 → 不构成冲突；不同字段各赋不同值 → 不构成冲突。
- **AC-30** 仅 DRAFT/DISABLED 策略之间或与 ACTIVE 之间的取值差异不产生冲突；启用/停用后冲突项即时出现/消失。
- **AC-31** 一台设备通过两个不同分组分别命中两个冲突策略（多对多）→ 产生冲突；同策略多路径命中不重复计（与 AC-25 一致）。
- **AC-32** 裁定预览：`preferredPolicyId` 为 `priority` 更高的策略；最高 `priority` 并列时取更严格值所属策略（bool true 更严格；`passwordMinLength` 大更严格；`screenLockTimeoutSeconds` 小更严格）；`values` 按 `priority` 降序、同 `priority` 按严格度降序。
- **AC-33** `GET /api/policy-conflicts?policyId=X` 只返回涉及策略 X 的冲突项（`values` 仍含全部参与策略）；`policyId` 不存在 → 404 / `1004`；无任何冲突时返回 `{items:[], total:0}`。
- **AC-34** 冲突响应 `total` 等于 `items` 长度；`affectedDeviceCount` 与 `affectedDevices` 一致；`affectedDevices` 超过 50 条时截断并置 `devicesTruncated=true`。
- **AC-35** 冲突为读时实时计算：新增/移除分配、启用/停用策略、修改优先级或取值、把设备加入/移出分组后，下一次查询立即反映（无缓存、无冲突表）。
- **AC-36** 同一字段冲突但取值不同的策略中，若某设备只命中其中一个策略 → 该设备不计入该冲突项的 `affectedDeviceCount`。

### US-05 版本兼容提示（B4）（AC-37~AC-40）

- **AC-37** 策略体含 `minApiLevel > device.apiLevel` 的字段且该设备被当前分配命中 → `PolicyDetail.fieldWarnings` 含 `{field, minApiLevel, affectedDeviceCount, sampleDevices}`；保存、启用、分配均不被阻断（不返回 4xx/非 0 code）。
- **AC-38** `device.api_level` 为空的设备不计入 `fieldWarnings`；无任何分配时 `fieldWarnings=[]`。
- **AC-39** 设备 `apiLevel` 通过心跳（003）更新后再次读取策略详情，`fieldWarnings` 按最新值重新计算。
- **AC-40** `fieldWarnings` 中每个字段的 `minApiLevel` 与 `/api/policy-fields` 元数据一致；策略未包含的字段不出现。

### US-06 权限、审计与契约（AC-41~AC-45）

- **AC-41** 12 个新权限键登记进 `core/permissions.py`（模块「策略管理」），`GET /api/permissions` 权限键总数 25→37、包含「策略管理」分组；管理员角色自动拥有全部 37 项，默认角色仍 0 权限，访问任一策略端点 403 / `1003` + `ACCESS_DENIED`。
- **AC-42** 7 个新审计 action（`POLICY_CREATE/UPDATE/ENABLE/DISABLE/DELETE/ASSIGN/UNASSIGN`）加入 `AuditAction`（全量 33→40），并由真实操作触发；`detail` 只含策略 id/name/version/字段名/目标类型等非敏感信息。
- **AC-43** 给自定义角色仅勾选部分策略权限后，同一 token 的下一请求即生效；取消勾选后即时 403（延续 001/002 即时生效语义）。
- **AC-44** 既有 001/002/003 测试零回归：仅允许按本规格更新「数量类硬编码断言」——权限键数 25→37、`AuditAction` 33→40、002/003 中若精确比对端点/字段清单则补策略清理后的计数一致性；其余断言不改。
- **AC-45** OpenAPI 契约：路径 33→**42**、操作 41→**53**（新增 9 条路径 / 12 个操作，见 §3.1）；`scripts/e2e_001_smoke.py` 中权限键数断言 25→37 后仍 100/100 通过。

### US-07 前端（AC-46~AC-54）

- **AC-46** 新增一级分组「策略管理」（策略列表 `/policies`、冲突检测 `/policy-conflicts`），按对应 GET 权限过滤、空分组隐藏、路由守卫按 `meta.permission` 拦截（012 机制不变）。
- **AC-47** 策略列表页：分页 + keyword + 状态筛选；列展示名称、优先级、状态 tag、版本、分配数、更新时间；行操作含编辑、分配、版本、启用/停用（二次确认）、删除（二次确认）；新建入口可用。
- **AC-48** 新建/编辑对话框：字段区由 `GET /api/policy-fields` 动态渲染（bool 开关 / int 数字输入带范围）；只提交已设置字段（未设置字段不进入 body）；至少 1 项才可提交；后端 1001/1005/1006 文案原样 `ElMessage` 展示。
- **AC-49** 分配对话框：可按分组多选与按设备勾选批量分配，已分配列表可见并可逐条移除；重复分配不报错。
- **AC-50** 版本历史抽屉：倒序展示 version、时间、操作人、优先级与策略体 JSON（只读）；新增版本后重新打开可见最新条目。
- **AC-51** 冲突检测页：列出冲突项（字段中文标签 + key、涉及策略与取值与优先级、`preferredPolicyId` 标识、受影响设备数与前若干 deviceId），支持按策略过滤；无冲突显示空态；页面提示「仅 ACTIVE 策略参与，最终生效以下发（005）为准」。
- **AC-52** 策略详情/编辑展示 `fieldWarnings` 提示条（「字段 X 需 API ≥ N，影响 M 台设备」），不阻断保存；无 warning 时不显示。
- **AC-53** 前端沿用 `src/shared/http.ts`，新模块 API 位于 `src/modules/policy/api/`；不新增依赖、无 `any` / `@ts-ignore`，`type-check` 与 `build` 0 错。
- **AC-54** 真实浏览器实测完整流程（建策略→改策略→启用→分配到分组/设备→制造并查看冲突→按优先级/严格度显示建议→停用后冲突消失→版本历史），且 001/012/002/003 既有菜单与核心页回归不破。

### US-08 迁移、质量与文档（AC-55~AC-59）

- **AC-55** Alembic 迁移 `0003_policies` 可升可降：空库 `upgrade head` 一次到位新增 `policy/policy_version/policy_assignment` 三表（不动 001/002 表结构）；`downgrade 0002_device_groups` 仅删除三表。
- **AC-56** 后端新增自动化测试 `test_ac01_*` ~ `test_ac43_*`（按本规格编号命名，覆盖正/负向、冻结时钟不适用处用实时逻辑）；001（76）+ 002（46）+ 003（37）零回归。
- **AC-57** 后端门禁：`pytest` 全绿、`ruff check .` 0 错；OpenAPI 42 路径 / 53 操作、权限键 37、`AuditAction` 40；`scripts/e2e_001_smoke.py` 100/100。
- **AC-58** QA 独立验收：门禁 + 001/002/003 回归 + 真实浏览器全流程 + 存储/审计核对（策略与快照落库、重名、分配清理、冲突实时性），产出 `docs/verification/004-policies.md`。
- **AC-59** 回填 `specs/backlog.md`（B1「已覆盖（004 冲突检测+裁定预览；生效策略归 005）」、B2「已覆盖（004 版本号+快照；diff/回滚迭代 2）」、B4「已覆盖（004 兼容提示）」）；同步 `README.md`（演示导览新增 004 步骤、已实现表新增策略管理行、路线图移除 004、目录树/测试数/文档导航）。

## 8. 边界与风险

| 风险 | 缓解 |
|---|---|
| 策略体字段与 Android 真实能力不符 | §2.1 明确为演示基线元数据，真实项目按 Android Enterprise / DevicePolicyManager 校准；只做兼容提示不做能力承诺 |
| 冲突组合爆炸（设备 × 字段 × 策略） | 设备规模为演示级；按字段聚合输出、设备列表截断 50 条；读时计算不落表；海量规模治理沿用 backlog H9/H5 后续迭代 |
| 策略删除影响 005 指令 | 004 尚无指令；005 需在指令中快照策略版本（body/version），避免策略删除后回执无法对账（写入 005 约束提示） |
| 多路径命中重复计数 | 命中关系统一按 `(设备, 策略)` 集合去重（AC-25/AC-31） |
| 删除分组/设备产生悬挂分配 | AC-27 在 002 删除事务内清理，并有测试与浏览器核对 |
| 优先级并列裁定歧义 | AC-32 固定「按字段严格方向」全序可裁（bool/单调查表），并在冲突项输出 `preferredPolicyId` 供前端标识 |

## 9. DoD

1. AC-01~AC-59 逐条满足并有对应验证记录。
2. 后端 `pytest` 全绿（001 76 + 002 46 + 003 37 零回归）、`ruff check .` 0 错；`0003_policies` 升降级通过；`e2e_001_smoke.py` 100/100。
3. 前端 `type-check` / `build` 0 错；真实浏览器完成建策略→分配→冲突→停用消失→版本历史全流程及既有功能回归。
4. 存储/审计核对：`policy/policy_version/policy_assignment` 落库正确、删除级联与分配清理生效；7 个新 action 全部由真实操作触发且 detail 无敏感信息。
5. 文档同步完成（spec/plan/tasks、verification、backlog、README），commit 可追溯并推送 `origin/main`。

## 10. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-12-26 | 用户确认四项口径（策略体固定字段白名单 / 显式 priority + 冲突清单 / 分配=分组+单设备 / 状态机+版本快照）并回复「确认」，冻结为 Approved v1；AC-01~AC-59 |
