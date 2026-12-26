# 005 策略下发与回执对账 — 规格说明

- 状态：Draft v1（2026-12-26 需求沟通四项口径已由用户选定推荐方案；待用户回复「确认」后冻结为 Approved v1）
- 创建日期：2026-12-26
- 依据：`specs/000-constitution.md` v1.1、`specs/002-device-groups/spec.md` Approved v1.1、`specs/003-device-heartbeat/spec.md` Approved v1.2、`specs/004-policy-conflicts/spec.md` Approved v1、`specs/backlog.md`（A5 离线指令语义 / B3 下发成功≠生效 / B5 高危指令 / H9 心跳与回执写放大）、`docs/development-standards.md`
- 复用既有资产：设备身份与设备令牌鉴权（002）、设备状态机与删除逻辑（002）、`presence.is_online` 与心跳元数据（003）、策略/版本/分配/命中关系/裁定规则（004）、动态角色授权与 `ACCESS_DENIED` 审计（001）、审计独立会话 `app.audit.record()`、可注入时钟 `clock.now()`

## 1. 背景与范围

004 已建立策略定义、分配与冲突裁定预览；但「策略定义好」不等于「设备已生效」：需要把策略转成可下发的指令，由设备拉取执行并回传回执，再用期望策略与设备实际生效快照比对，回答三个问题——**指令有没有送达？设备有没有应用？设备当前生效的是不是我们期望的？**（backlog A5、B3）。

本 feature 建立：**期望策略计算（沿用 004 裁定规则）→ 指令生成（幂等键 + 重试上限 + TTL）→ 设备拉取 → 双层回执（签收 ACKED / 结果 SUCCESS|FAILED）→ 设备实际生效快照落库 → 读时对账（已生效 SYNCED / 待生效 PENDING / 漂移 DRIFTED）→ 管理端模拟入口与展示**。

**不做**（归其他 feature / 后续迭代）：
- 高危指令（擦除 / 批量锁屏）、二次确认、冷静期（延迟生效可撤销）、批量熔断（backlog B5，迭代 2）；
- 推送通道（MQTT / FCM）与后台调度器 / 异步任务队列：采用**设备轮询拉取 + 读时惰性过期**（与 003 无后台任务一致；队列削峰归 H9 后续迭代）；
- 设备模拟器独立客户端（006；本 feature 仅在管理台提供模拟拉取 / 模拟回执入口，复用真实服务）；
- 审计查询与哈希链（007）、补丁基线（008）、版本兼容矩阵（009）、仪表盘（010）；
- 策略 diff / 灰度 / 回滚（004 backlog B2 迭代 2）；多实例 / 分布式锁（H1/H2）；千级设备压测与时延基线。

**四项已确认口径（用户 2026-12-26 选定，均为推荐方案）**：
1. **指令通道：设备拉取回执 + 管理端模拟**。设备端新增 `GET /api/device/v1/commands`（拉取）与 `POST /api/device/v1/commands/{command_id}/ack`（回执），设备令牌鉴权；管理台提供「下发指令 / 模拟拉取 / 模拟回执」入口，复用同一服务（延续 002 模拟注册、003 模拟心跳的口径）。
2. **指令状态与离线语义：六态 + TTL 过期 + 幂等键**。`PENDING → PULLED → ACKED → SUCCESS / FAILED`，超 TTL 未拉取 → `EXPIRED`（读时惰性推进，无后台任务）；`dedupe_key` 唯一索引防重复下发；失败/过期重试上限默认 3 次（A5）。
3. **「下发成功 ≠ 生效」：双层状态 + 快照比对 + drift 列表**。期望策略沿用 004 裁定规则（仅 `ACTIVE`、priority 高者胜、并列取更严格）读时实时计算；设备成功回执携带实际生效 `appliedBody` 落表 `device_policy_state`；设备按「已生效 / 待生效 / 漂移」派生对账状态，提供生效策略详情、对账列表与一键重下发（B3）。
4. **范围边界：不含高危**。擦除 / 批量锁屏 / 冷静期 / 批量熔断按 B5 留迭代 2，本 feature 只做 `APPLY_POLICY`（策略下发）类指令的生成、拉取、回执与对账。

## 2. 数据模型

### 2.1 期望策略（`desiredBody` + `sources`，**读时计算不落表**）

对设备 D：命中关系沿用 004 规则 5——D 命中策略 P ⇔ P 为 `ACTIVE` 且（P 分配到 D 所在分组，或 P 直接分配到 D）；同一设备经多路径命中同一策略只计一次。

对 D 命中的全部 `ACTIVE` 策略，逐字段（§2.1 of 004 的 9 字段目录 `POLICY_FIELDS`）裁定唯一胜者，排序键为：**`priority` 降序 → 严格度降序（bool：true 更严格；`passwordMinLength`：大更严格；`screenLockTimeoutSeconds`：小更严格）→ `policyId` 升序**；取排序第一者。不同字段可分别来自不同策略（逐字段合并）。

- `desiredBody`：胜者字段值组成的 JSON 对象（无命中 → `{}`）；
- `sources`：每个被期望字段一条 `{field, policyId, policyName, priority, version, value}`，按 `POLICY_FIELDS` 目录顺序排列；
- 该结果与 004 冲突项的 `preferredPolicyId`（同 priority 并列时取更严格值）一致：同字段多策略同 priority 同值时取 `policyId` 最小者。

### 2.2 `command`（Alembic 迁移 `0004_commands`，可升降级）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `device_id` | Integer NOT NULL FK `device.id` ON DELETE CASCADE | 目标设备主键 |
| `command_type` | String(32) NOT NULL | `APPLY_POLICY`（本 feature 唯一类型，枚举 `CommandType`） |
| `payload_json` | Text NOT NULL | 指令载荷快照：规范化 JSON `{desiredBody, sources}`（不含时间戳，保证 hash 稳定） |
| `payload_hash` | String(64) NOT NULL | `sha256(payload_json)` hex |
| `dedupe_key` | String(128) NOT NULL UNIQUE | 幂等键：`APPLY_POLICY:<devicePk>:<payload_hash 前 16 位>:<attempt>` |
| `status` | String(16) NOT NULL DEFAULT `PENDING` | `PENDING / PULLED / ACKED / SUCCESS / FAILED / EXPIRED`（枚举 `CommandStatus`） |
| `attempt` | Integer NOT NULL DEFAULT 1 | 同 `(device, payload_hash)` 的第几次下发，从 1 递增 |
| `retry_count` | Integer NOT NULL DEFAULT 0 | 连续失败/过期后的重试序号（成功重下发重置为 0） |
| `max_retries` | Integer NOT NULL DEFAULT 3 | 重试上限（0~5） |
| `ttl_seconds` | Integer NOT NULL | TTL 秒数（10~86400） |
| `expires_at` | DateTime NOT NULL | `created_at + ttl_seconds`（UTC） |
| `created_by` | Integer NOT NULL FK `admin_user.id` | 下发人 |
| `created_at` | DateTime NOT NULL | 下发时间 |
| `pulled_at` / `acked_at` / `finished_at` | DateTime NULL | 拉取 / 签收 / 终态（SUCCESS、FAILED 为完成时刻；EXPIRED 为 `expires_at`）时刻 |
| `error_message` | String(200) NULL | 失败原因（FAILED 时必填） |
| `applied_body_json` | Text NULL | SUCCESS 回执上报的实际生效快照（JSON 对象，允许 `{}`） |

索引：`(device_id, status)`。

### 2.3 `device_policy_state`（设备实际生效快照，最近一次 SUCCESS 回执）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | Integer PK | 自增 |
| `device_id` | Integer NOT NULL UNIQUE FK `device.id` ON DELETE CASCADE | 设备主键（每设备至多 1 行） |
| `applied_body_json` | Text NOT NULL | 最近一次成功回执的 `appliedBody`（JSON 对象，允许 `{}`） |
| `applied_command_id` | Integer NULL FK `command.id` ON DELETE SET NULL | 产生该快照的指令 |
| `applied_at` | DateTime NOT NULL | 该快照的生效时刻（= 指令 `finished_at`） |
| `updated_at` | DateTime NOT NULL | 行最近更新时间 |

规则：仅 `SUCCESS` 回执 upsert 该表；`FAILED` / `EXPIRED` 不改动该表（保留上次成功快照）。

### 2.4 枚举与配置

- 新增枚举：`CommandType.APPLY_POLICY`、`CommandStatus`（六态）、`ReconcileStatus.SYNCED / PENDING / DRIFTED`。
- 新增配置（`core/config.py`，非法值构造即失败）：`COMMAND_TTL_SECONDS`（默认 300，10~86400）、`COMMAND_MAX_RETRIES`（默认 3，0~5）、`COMMAND_POLL_INTERVAL_SECONDS`（默认 30，5~600）。

## 3. API 契约

统一响应 `{code, message, data}`、分页 `{items,total,page,size}`、错误码沿用 `0 / 1001~1007 / 5000`（**不新增错误码**）；请求模型继承 `ApiModel`（camelCase、`extra="forbid"`）。

### 3.1 设备端端点（设备令牌鉴权，不占权限键）

| 方法与路径 | 请求 / 查询 | 响应 |
|---|---|---|
| `GET /api/device/v1/commands` | 无 | `{items:[{id, commandType, payload, attempt, createdAt, expiresAt}], nextPollSeconds}`；返回项置 `PULLED` |
| `POST /api/device/v1/commands/{command_id}/ack` | `{result?: "SUCCESS"\|"FAILED", appliedBody?: object, errorMessage?: string}` | `CommandDetail`（无 `result` = 签收；有 `result` = 结果回执） |

### 3.2 新增管理端端点（均受 001 动态角色授权，新权限键 7 个，新模块「指令与对账」）

| 方法与路径 | 权限键 | 请求 / 查询 | 响应 |
|---|---|---|---|
| `GET /api/commands` | `GET /api/commands` | `page,size,status?,deviceId?`（`deviceId` 为设备业务标识精确匹配） | 分页 `CommandListItem` |
| `GET /api/commands/{command_id}` | `GET /api/commands/{command_id}` | 无 | `CommandDetail` |
| `POST /api/devices/{device_id}/commands` | `POST /api/devices/{device_id}/commands` | `{ttlSeconds?, maxRetries?}` | `CommandDetail`（`device_id` 为设备主键） |
| `POST /api/commands/{command_id}/simulate-pull` | `POST /api/commands/{command_id}/simulate-pull` | 无 | `CommandDetail`（PENDING→PULLED） |
| `POST /api/commands/{command_id}/simulate-ack` | `POST /api/commands/{command_id}/simulate-ack` | `{result?, appliedBody?, errorMessage?}` | `CommandDetail`（复用回执服务） |
| `GET /api/devices/{device_id}/effective-policy` | `GET /api/devices/{device_id}/effective-policy` | 无 | `EffectivePolicyDetail` |
| `GET /api/policy-reconciliations` | `GET /api/policy-reconciliations` | `page,size,status?`（`SYNCED/PENDING/DRIFTED`） | 分页 `ReconciliationItem` |

**响应模型**：
- `CommandListItem`：`{id, devicePk, deviceId, commandType, status, attempt, retryCount, maxRetries, ttlSeconds, createdAt, expiresAt, pulledAt, ackedAt, finishedAt, errorMessage}`。
- `CommandDetail`：`CommandListItem` + `{payload:{desiredBody, sources:[{field, policyId, policyName, priority, version, value}]}, payloadHash, appliedBody, createdByUsername}`。
- `EffectivePolicyDetail`：`{devicePk, deviceId, reconcileStatus, desiredBody, sources, appliedBody, appliedAt, appliedByCommandId, driftFields, latestCommand:{id, status, attempt, createdAt, finishedAt}|null, pendingCommandId}`（`pendingCommandId` = 最新一条在途指令 id，无则 null；`latestCommand` = 该设备 id 最大的指令，无则 null）。
- `ReconciliationItem`：`{devicePk, deviceId, model, online, reconcileStatus, driftFields, desiredFieldCount, appliedFieldCount, appliedAt, pendingCommandId, latestCommandStatus}`。
- 时间字段均为 UTC ISO（`...Z`）；`deviceId` 为设备业务标识（`device.device_id` 字符串），`devicePk` 为设备主键。

### 3.3 错误语义（沿用现有错误码）

| 场景 | 码 / HTTP | 文案 |
|---|---|---|
| 请求体未知字段 / 类型错 / 越界（ttlSeconds、maxRetries、status 枚举、result 枚举、errorMessage 超长等） | 422 / `1001` | 顶层为具体原因（`_body_error` 口径同 004） |
| `appliedBody` 非对象 / 含未知字段 / 类型错 / 越界 | 422 / `1001` | 「策略体包含未知字段」等（复用 004 校验文案；`appliedBody` 允许 `{}`） |
| SUCCESS 缺 `appliedBody` | 422 / `1001` | 「应用成功回执必须携带 appliedBody」 |
| FAILED 缺 `errorMessage` | 422 / `1001` | 「应用失败回执必须携带 errorMessage」 |
| 未知指令 id / 指令不属于当前设备 | 404 / `1004` | 「指令不存在」 |
| 未知设备（下发 / effective-policy） | 404 / `1004` | 「设备不存在」 |
| 设备非 ACTIVE（DISABLED / RETIRED）下发 | 400 / `1006` | 「设备当前状态不允许下发指令」 |
| 失败/过期重试次数达上限 | 400 / `1006` | 「重试次数已达上限」 |
| 非法状态流转（未拉取就签收/报结果、未签收直接报结果、非 PENDING 模拟拉取、EXPIRED 回执等） | 400 / `1006` | 「当前状态不允许该操作」 |
| 未授权 | 403 / `1003` + `ACCESS_DENIED` | 001 既有机制 |
| 设备令牌无效/缺失/吊销/设备非 ACTIVE（设备端 2 端点） | 401 / `1002` | 002/003 既有设备鉴权语义 |

## 4. 业务规则

1. **期望策略计算**：按 §2.1 逐字段裁定；读时实时（不缓存、不落表），策略/分配/优先级/取值/启停变化后下一次请求立即反映；无 ACTIVE 命中 → `{}` 与 `[]`。
2. **指令生成（下发）**：`POST /api/devices/{device_id}/commands`
   - 仅 `device.status == ACTIVE` 允许（否则 400/`1006`）；
   - 计算当前期望策略，构造 `payload={desiredBody, sources}` 规范化 JSON 与 `payloadHash`；`ttlSeconds` 默认 `COMMAND_TTL_SECONDS`、`maxRetries` 默认 `COMMAND_MAX_RETRIES`；`expiresAt = now + ttlSeconds`；
   - 按该设备历史上 `payload_hash` 相同的最近一条指令 L（无则新建 `attempt=1, retryCount=0`）：
     - `L.status ∈ {PENDING, PULLED, ACKED}` → **幂等**：直接返回 L（不新建、不更新 TTL、不写审计）；
     - `L.status == SUCCESS` → 新建 `attempt = L.attempt + 1, retryCount = 0`（新一轮重下发，不占失败重试预算）；
     - `L.status ∈ {FAILED, EXPIRED}`：若 `L.retryCount >= L.maxRetries` → 400/`1006`「重试次数已达上限」；否则新建 `attempt = L.attempt + 1, retryCount = L.retryCount + 1`（`maxRetries` 取本次请求值或默认值）；
   - `dedupeKey = APPLY_POLICY:<devicePk>:<payloadHash[:16]>:<attempt>` 唯一；真正新建时写 1 条 `COMMAND_CREATE` 审计；
   - 允许同一设备多条不同 `payloadHash` 的指令并存（不自动取消旧在途指令）；`latestCommand`/`pendingCommandId` 定义见 §3.2。
3. **TTL 与惰性过期**：`expiresAt = createdAt + ttlSeconds`；**仅 `PENDING` 受 TTL 约束**：`now >= expiresAt` 时在下述任一入口前先推进为 `EXPIRED`（`finishedAt = expiresAt`，不写审计——无系统 actor，降噪取舍同 003）：`GET /api/device/v1/commands`、`POST /api/device/v1/commands/{id}/ack`、`simulate-pull`、`simulate-ack`、`GET /api/commands`、`GET /api/commands/{id}`、`GET /api/devices/{id}/effective-policy`、`GET /api/policy-reconciliations`、`POST /api/devices/{id}/commands`。`PULLED/ACKED/SUCCESS/FAILED` 不因 TTL 过期。
4. **设备拉取**：`GET /api/device/v1/commands`：惰性过期本设备后取本设备 `PENDING` 且未到期指令（id 升序），逐条置 `PULLED`（`pulledAt = now`），返回 `{items, nextPollSeconds}`；已 `PULLED` 不再返回；拉取不写审计。
5. **设备回执**：`POST /api/device/v1/commands/{command_id}/ack`（先校验指令存在且 `command.device_id == 当前设备主键`，否则 404/`1004`「指令不存在」；再惰性过期）：
   - **无 `result`（签收）**：`PULLED → ACKED`（`ackedAt = now`，写 `COMMAND_ACK` 审计，actor_type=DEVICE、actor_id=device.id）；`ACKED` 重复签收幂等 200（不改时间、不写审计）；其余状态 → 400/`1006`。
   - **有 `result`（结果回执）**：`SUCCESS` 要求 `appliedBody` 存在且为合法 9 字段白名单 JSON 对象（允许 `{}`），置 `SUCCESS`（`finishedAt = now`、`applied_body_json` 落库）、upsert `device_policy_state`（`applied_body_json`、`applied_command_id`、`applied_at = finished_at`、`updated_at`），写 `COMMAND_SUCCESS` 审计（DEVICE）；`FAILED` 要求 `errorMessage`（去首尾空白后 1~200 字符），置 `FAILED`（`finished_at = now`、`error_message`），`device_policy_state` 不变，写 `COMMAND_FAILED` 审计（DEVICE）。
   - `SUCCESS/FAILED` 终态再次 `ack`（任意合法 body）→ 200 幂等返回当前 `CommandDetail`（不改状态/快照、不写审计）；`result` 为其他值 → 422/`1001`；`PENDING` 或 `EXPIRED` 的 ack、`PULLED` 直接带 `result` → 400/`1006`「当前状态不允许该操作」。
6. **管理端模拟入口**（复用同一服务）：
   - `simulate-pull`：`PENDING → PULLED`（`pulledAt = now`）；`PULLED` 幂等 200；其余（ACKED/SUCCESS/FAILED/EXPIRED）→ 400/`1006`；不写审计。
   - `simulate-ack`：与设备回执完全同状态机与校验；`result=SUCCESS` 且未传 `appliedBody` 时**默认取该指令 `payload.desiredBody`** 作为 `appliedBody`（模拟「按期望值成功应用」）；显式传 `appliedBody` 则按其落库（用于模拟漂移）；`result=FAILED` 校验同设备端。审计 actor_type=ADMIN、actor_id=admin.id，`detail` 末尾含 `simulated=true`。
   - 模拟入口对指令所属设备状态不做额外限制（DISABLED 设备的存量指令仍可模拟回执，便于清理展示）。
7. **对账与漂移（读时实时）**：
   - `appliedBody` = `device_policy_state.applied_body_json`（无行 → `{}`、`appliedAt=null`、`appliedByCommandId=null`）；
   - `driftFields`：遍历 `desiredBody` ∪ `appliedBody` 的全部字段（按 `POLICY_FIELDS` 目录顺序），保留 `desired.get(f) != applied.get(f)` 的字段（缺失视为 `undefined`，因此期望有而实际缺、实际有而期望无均计入）；
   - `reconcileStatus`：该设备存在 `PENDING / PULLED / ACKED` 任一指令 → `PENDING`；否则 `driftFields` 非空 → `DRIFTED`；否则 → `SYNCED`（优先级 `PENDING > DRIFTED > SYNCED`；`FAILED/EXPIRED/SUCCESS` 不是在途）；
   - `GET /api/policy-reconciliations`：先对全部设备实时计算（期望策略批量计算，不 N+1 逐设备查策略亦可），按 `devicePk` 升序，按 `status?` 过滤后再分页；`online` 复用 003 `presence.is_online`；
   - `GET /api/devices/{id}/effective-policy` 同口径输出单设备详情。
8. **与 002/004 的清理联动**：删除设备（002 `delete_device`）同一事务内删除该设备的全部 `command` 与 `device_policy_state`（不含其他设备）；删除策略/停用策略不删除历史指令与设备快照（指令 payload 自包含；期望实时重算后设备可呈 `DRIFTED` 直至重下发）；004 的冲突检测与分配清理语义不变。
9. **权限**：新增 7 个权限键（模块「指令与对账」），全量 37→44，模块分布 `[5,10,10,12,7]`；管理员角色自动全有、默认角色仍 0；设备端 2 端点不占权限键。
10. **审计**：新增 4 个 action（`COMMAND_CREATE / COMMAND_ACK / COMMAND_SUCCESS / COMMAND_FAILED`）与目标类型 `AuditTargetType.COMMAND`；`target_id = str(command.id)`；`COMMAND_CREATE` actor=ADMIN；设备回执的 `ACK/SUCCESS/FAILED` actor=DEVICE（actor_id=device.id）；模拟的 actor=ADMIN 且 `detail` 含 `simulated=true`；`detail` 仅含 deviceId（业务标识）、commandId、attempt、策略数、结果等非敏感信息且 ≤500 字符；幂等重复、拉取、惰性过期不写审计。

## 5. 审计事件

| action | 触发 | actor | target | detail 示例 |
|---|---|---|---|---|
| `COMMAND_CREATE` | 管理端真正新建指令（幂等返回不写） | ADMIN | COMMAND / command.id | `device=SIM-...; type=APPLY_POLICY; attempt=1; policies=2; hash=1a2b...` |
| `COMMAND_ACK` | 签收 PULLED→ACKED（真实/模拟） | DEVICE / ADMIN | COMMAND / command.id | `device=SIM-...; commandId=12; simulated=false`（模拟为 `simulated=true`） |
| `COMMAND_SUCCESS` | 结果回执 SUCCESS | DEVICE / ADMIN | COMMAND / command.id | `device=SIM-...; commandId=12; fields=2; simulated=false` |
| `COMMAND_FAILED` | 结果回执 FAILED | DEVICE / ADMIN | COMMAND / command.id | `device=SIM-...; commandId=12; reason=...; simulated=false` |

全量 `AuditAction` 40→44；001 的 19 个、002 的 13 个、003 的 1 个、004 的 7 个 action 不变；既有测试中数量类硬编码断言按本规格同步。

## 6. 前端规格（延续 012 模块化）

### 6.1 菜单与路由

`src/router/menus.ts` 在「策略管理」分组内、`冲突检测` 之后追加：

| 二级页面 | 路径 | 权限 |
|---|---|---|
| 指令中心 | `/commands` | `GET /api/commands` |
| 生效与对账 | `/policy-reconciliation` | `GET /api/policy-reconciliations` |

空分组隐藏、当前分组展开、路由守卫按 `meta.permission` 拦截（012 机制不变）。

### 6.2 模块目录

新增 `src/modules/command/`：`api/{commands,reconciliations}.ts`、`views/{CommandsView,ReconciliationView}.vue`、`components/{CommandDeployDialog,CommandSimulateAckDialog,CommandDetailDrawer,ReconcileDetailDrawer}.vue`；共享类型放 `src/shared/types/index.ts`；沿用 `src/shared/http.ts`，不新增依赖。

### 6.3 页面要点

- **指令中心（`/commands`）**：筛选（状态下拉六态 + 设备标识输入）+ 分页；列：指令 ID、设备（deviceId + model）、尝试（`attempt`、`retryCount/maxRetries`）、状态 tag（待拉取 / 已下发 / 已签收 / 已生效 / 应用失败 / 已过期）、创建时间、过期时间；顶部「下发指令」（按 `POST /api/devices/{device_id}/commands` 权限显隐）；行操作随状态显示：详情（全部）、模拟拉取（仅 `PENDING`）、模拟签收（仅 `PULLED`）、模拟结果（仅 `ACKED`）。
- **下发指令弹窗**：选择设备（ACTIVE 设备，展示 deviceId / 型号 / 在线状态；可搜索）+ `ttlSeconds`（默认 300）+ `maxRetries`（默认 3）；成功 toast 并刷新列表；后端 1001/1004/1006 文案原样 `ElMessage` 展示。
- **模拟结果弹窗**：三选一——「成功（按期望值）」直接 `simulate-ack` 不传 `appliedBody`；「成功（自定义 appliedBody）」文本框 JSON，本地解析失败提示且不提交；「失败」必填 `errorMessage`；提交后刷新列表与状态。
- **指令详情抽屉**：基本信息与时间线（createdAt / expiresAt / pulledAt / ackedAt / finishedAt）、期望策略字段（中文标签 + 值 + 来源策略名/优先级/版本）、`appliedBody` JSON、`errorMessage`（失败时）。
- **生效与对账（`/policy-reconciliation`）**：筛选（对账状态下拉：全部 / 已生效 / 待生效 / 漂移）+ 分页；列：设备（deviceId + model + 在线 tag）、对账状态 tag（已生效 success / 待生效 warning / 漂移 danger）、漂移字段（中文标签，空显示「—」）、期望字段数 / 已生效字段数、最近生效时间；行操作「查看差异」与「下发 / 重下发」（按 `POST /api/devices/{device_id}/commands` 权限显隐、二次确认后调用并刷新）；顶部提示「期望策略按优先级 + 严格度实时计算；实际以设备最近一次成功回执为准」。
- **对账详情抽屉**：字段对照表（字段中文名、期望值、实际值、是否漂移、来源策略名/优先级/版本），展示 `reconcileStatus`、最近指令状态/时间与 `appliedAt`；无期望字段时显示空态。
- 不新增依赖、无 `any` / `@ts-ignore`，`type-check` 与 `build` 0 错；沿用 `src/shared/http.ts` 错误展示。

## 7. 用户故事与验收标准

### US-01 期望策略与指令生成（AC-01~AC-12）

- **AC-01** 设备命中单个 ACTIVE 策略（分组或直挂）时，`GET /api/devices/{id}/effective-policy` 的 `desiredBody` 等于该策略 body，`sources` 每个字段一条（含 `policyId/policyName/priority/version/value`，按字段目录顺序）；同策略经多路径命中只计一次。
- **AC-02** 设备无任何 ACTIVE 策略命中（无分配 / 仅 DRAFT / 仅 DISABLED / 设备不在分配分组）→ `desiredBody={}`、`sources=[]`。
- **AC-03** 多策略命中且同字段不同值：`priority` 高者胜；同 `priority` 并列取更严格值（bool true / `passwordMinLength` 大 / `screenLockTimeoutSeconds` 小）；再并列同值取 `policyId` 最小者；不同字段可来自不同策略（逐字段合并）；结果与 004 冲突项 `preferredPolicyId` 一致。
- **AC-04** 仅 ACTIVE 策略参与期望计算：DRAFT/DISABLED 策略不进入 `desiredBody/sources`；启用/停用/改 priority/改 body/改分配后下一次请求（`effective-policy`、`policy-reconciliations`、下发）立即按最新计算（读时实时）。
- **AC-05** `POST /api/devices/{id}/commands` 对 ACTIVE 设备生成 `APPLY_POLICY` 指令 → `CommandDetail`：`status=PENDING`、`attempt=1`、`retryCount=0`、`maxRetries=3`、`ttlSeconds=300`、`expiresAt=createdAt+ttlSeconds`、`payload={desiredBody,sources}`、`payloadHash=sha256(规范化 payload)`、`createdByUsername` 为当前管理员。
- **AC-06** 下发参数：`ttlSeconds`（10~86400，默认 `COMMAND_TTL_SECONDS`）、`maxRetries`（0~5，默认 `COMMAND_MAX_RETRIES`）越界或类型错（字符串/小数/bool）→ 422/`1001`；请求体未知字段 → 422/`1001`；空请求体或 `{}` 合法（用默认值）。
- **AC-07** 幂等：期望内容（`payloadHash`）未变且最新同 hash 指令处于 `PENDING/PULLED/ACKED` 时再次下发 → 返回同一指令（同 id；不新建、不更新 TTL/`expiresAt`、不写审计）。
- **AC-08** 期望内容变化（`payloadHash` 改变）→ 新建指令 `attempt=1, retryCount=0`，即使前一条（不同 hash）仍在途也不取消（允许并存）；`dedupeKey` 形如 `APPLY_POLICY:<devicePk>:<hash[:16]>:<attempt>` 且唯一。
- **AC-09** 最新同 hash 指令已 `SUCCESS` 时再次下发 → 新建 `attempt=上一条.attempt+1, retryCount=0`（新一轮重下发，不占失败重试预算）。
- **AC-10** 最新同 hash 指令为 `FAILED/EXPIRED`：`retryCount < maxRetries` → 新建 `attempt+1, retryCount=上一条.retryCount+1`；`retryCount >= maxRetries` → 400/`1006`「重试次数已达上限」不新建；`maxRetries=0` 时首次失败/过期后即不可重试。
- **AC-11** 未知设备 → 404/`1004`「设备不存在」；`DISABLED`/`RETIRED` 设备 → 400/`1006`「设备当前状态不允许下发指令」且不生成指令。
- **AC-12** 指令载荷自包含：策略被修改/停用/删除后，历史指令 `payload` 与 `payloadHash` 不变；对账的期望值按当前策略实时重算。

### US-02 TTL 与惰性过期（AC-13~AC-17）

- **AC-13** `expiresAt = createdAt + ttlSeconds`（UTC；冻结时钟验证）；`ttlSeconds=10` 最小边界与 86400 最大边界可用。
- **AC-14** 过期边界：`now < expiresAt` 仍 `PENDING`；`now >= expiresAt` 惰性推进为 `EXPIRED`（闭区间过期，与 003 在线 TTL 边界口径一致）。
- **AC-15** 惰性过期触发入口：`GET /api/device/v1/commands`、`POST /api/device/v1/commands/{id}/ack`、`simulate-pull`、`simulate-ack`、`GET /api/commands`、`GET /api/commands/{id}`、`GET /api/devices/{id}/effective-policy`、`GET /api/policy-reconciliations`、`POST /api/devices/{id}/commands` 任一调用前将已到期 `PENDING` 置 `EXPIRED`，`finishedAt=expiresAt`；无后台任务/定时器。
- **AC-16** 仅 `PENDING` 受 TTL 约束：`PULLED/ACKED/SUCCESS/FAILED` 指令超过 `expiresAt` 后状态不变；设备拉取后不回执保持 `PULLED`。
- **AC-17** `EXPIRED` 指令不可拉取、不可签收、不可报结果（`ack` 与 `simulate-ack` → 400/`1006`「当前状态不允许该操作」）；过期不写审计；`GET /api/commands/{id}` 可查到 `status=EXPIRED` 与 `finishedAt`。

### US-03 设备端拉取与回执（AC-18~AC-27）

- **AC-18** 设备端 2 端点需设备令牌（`Authorization: Bearer <deviceToken>`）；缺失/无效/已吊销/设备非 ACTIVE → 401/`1002`（沿用 002/003 设备鉴权）。
- **AC-19** 拉取响应 `{items:[{id, commandType, payload, attempt, createdAt, expiresAt}], nextPollSeconds}`，`items` 为本设备 `PENDING` 且未到期指令（id 升序），`nextPollSeconds=COMMAND_POLL_INTERVAL_SECONDS`（默认 30）；无指令时 `items=[]` 且 200。
- **AC-20** 拉取即置 `PULLED`（`pulledAt=now`）；重复拉取不再返回已拉取指令；不写审计；不会返回其他设备的指令。
- **AC-21** 签收回执（无 `result`）：`PULLED → ACKED`（`ackedAt=now`），写 `COMMAND_ACK` 审计（`actor_type=DEVICE`、`actor_id=device.id`、`target_type=COMMAND`、`target_id=str(command.id)`）；对已 `ACKED` 重复签收幂等 200（不改时间、不写审计）。
- **AC-22** 状态顺序：对 `PENDING`（未拉取）签收或报结果、对 `PULLED` 未签收直接报结果 → 400/`1006`「当前状态不允许该操作」。
- **AC-23** 成功回执（`{result:"SUCCESS", appliedBody}`）：`ACKED → SUCCESS`（`finishedAt=now`）；upsert `device_policy_state`（`appliedBody`、`appliedCommandId`、`appliedAt=finishedAt`）；写 `COMMAND_SUCCESS` 审计（DEVICE）；`appliedBody` 允许 `{}`，其他必须是白名单合法 JSON 对象。
- **AC-24** 成功回执缺 `appliedBody` → 422/`1001`「应用成功回执必须携带 appliedBody」；`appliedBody` 非对象（数组/字符串/number/null）→ 422/`1001`；含未知字段、类型错（bool 传 `"true"`、int 传字符串/小数/bool）、越界 → 422/`1001`。
- **AC-25** 失败回执（`{result:"FAILED", errorMessage}`）：`ACKED → FAILED`（`finishedAt=now`）、`errorMessage` 落库、写 `COMMAND_FAILED` 审计；`device_policy_state` 不变（保留上次成功快照）；缺 `errorMessage` / 空串或全空白 / 超 200 字符 → 422/`1001`「应用失败回执必须携带 errorMessage」。
- **AC-26** 终态幂等：`SUCCESS/FAILED` 指令再次 `ack`（任意合法 body，含再次带不同 result/appliedBody）→ 200 返回当前 `CommandDetail`，状态/快照/时间不变、不写审计；`result` 取其他值或请求体含未知字段 → 422/`1001`。
- **AC-27** 防越权：对不存在或不属于当前设备的指令 id 调 `ack` → 404/`1004`「指令不存在」（不泄露其他设备指令存在性）。

### US-04 管理端模拟与指令查询（AC-28~AC-33）

- **AC-28** `POST /api/commands/{id}/simulate-pull`：`PENDING → PULLED`（`pulledAt=now`）；`PULLED` 幂等 200；其余状态 → 400/`1006`；未知 id → 404/`1004`「指令不存在」；不写审计。
- **AC-29** `POST /api/commands/{id}/simulate-ack`：与设备回执同状态机与校验；`result=SUCCESS` 且未传 `appliedBody` 时默认取该指令 `payload.desiredBody` 落库；显式传 `appliedBody` 则按传入值落库（可制造漂移）；`result=FAILED` 校验同 AC-25；新增审计 `actor_type=ADMIN`、`actor_id=admin.id`、`detail` 含 `simulated=true`。
- **AC-30** `GET /api/commands` 分页 + `status?`（六态枚举，非法值 422/`1001`）+ `deviceId?`（设备业务标识精确匹配）；项为 `CommandListItem` 全部字段；按 id 降序（最新在前）。
- **AC-31** `GET /api/commands/{id}` 返回 `CommandDetail`（`payload.desiredBody`、`payload.sources`、`appliedBody`、`errorMessage`、时间戳）；未知 id → 404/`1004`「指令不存在」。
- **AC-32** 新建指令写 `COMMAND_CREATE` 审计（`actor_type=ADMIN`、`target_type=COMMAND`、`target_id=str(command.id)`、`detail` 含 deviceId 业务标识 / type / attempt / policies 数，无敏感信息）；幂等返回不写审计；模拟拉取不写审计。
- **AC-33** 指令生成/拉取/回执不改动设备主数据与在线状态（`lastSeenAt`、`online`、`updatedAt` 不变），不触发心跳逻辑与 `DEVICE_METADATA_CHANGED` 审计。

### US-05 对账与漂移（AC-34~AC-42）

- **AC-34** `GET /api/devices/{id}/effective-policy` 返回 `EffectivePolicyDetail`（全部字段见 §3.2）；未知设备 → 404/`1004`「设备不存在」。
- **AC-35** 对账状态派生：存在 `PENDING/PULLED/ACKED` 任一指令 → `PENDING`；否则 `driftFields` 非空 → `DRIFTED`；否则 → `SYNCED`；优先级 `PENDING > DRIFTED > SYNCED`（在途且已漂移 → `PENDING`）。
- **AC-36** `driftFields` 为 `desiredBody[f] != appliedBody[f]` 的字段（含期望有而实际缺、实际有而期望无、值不同），按字段目录顺序；设备从未成功回执 → `appliedBody={}`、`appliedAt=null`、`appliedByCommandId=null`。
- **AC-37** 闭环：设备按期望值成功回执且无在途指令 → `SYNCED, driftFields=[]`；成功回执上报不同 `appliedBody` → `DRIFTED` 且 `driftFields` 为差异字段；此后再次下发（AC-09 新 attempt）→ 在途期间 `PENDING`，模拟成功回执（默认期望值）后回到 `SYNCED`。
- **AC-38** `FAILED` / `EXPIRED` 不改变 `device_policy_state` 与 `driftFields`；无在途指令时对账状态仅由期望 vs 实际决定（如此前 `SYNCED`，失败后仍 `SYNCED`）。
- **AC-39** 期望实时重算：策略改值/改优先级/启用/停用/改分配/删除策略后，下一次 `effective-policy` 与 `policy-reconciliations` 立即反映（无 desired 缓存/落表）。
- **AC-40** `GET /api/policy-reconciliations` 分页 + `status?`（`SYNCED/PENDING/DRIFTED`，非法值 422/`1001`）；项含 `devicePk, deviceId, model, online, reconcileStatus, driftFields, desiredFieldCount, appliedFieldCount, appliedAt, pendingCommandId, latestCommandStatus`；按 `devicePk` 升序，先计算再按 status 过滤再分页；无设备时返回空分页。
- **AC-41** 无策略设备：无 ACTIVE 策略命中且无在途指令 → `desiredBody={}`、`appliedBody={}`（或已有快照）、`driftFields=[]`、`SYNCED`；若已有非空历史快照则 `DRIFTED`（`appliedBody` 字段均计入漂移）；`desiredFieldCount=0`。
- **AC-42** 删除设备（002）同一事务删除其全部 `command` 与 `device_policy_state`（无悬挂，其他设备不受影响）；删除策略不删除历史指令与设备快照（期望重算后设备可呈 `DRIFTED`）。

### US-06 权限、审计与契约（AC-43~AC-47）

- **AC-43** 7 个新权限键登记进 `core/permissions.py`（新模块「指令与对账」），`GET /api/permissions` 权限键总数 37→**44**、模块 5 个、分布 `[5,10,10,12,7]`；管理员角色自动拥有全部 44 项，默认角色仍 0 权限，访问任一指令/对账端点 403/`1003` + `ACCESS_DENIED`。
- **AC-44** 4 个新审计 action（`COMMAND_CREATE/ACK/SUCCESS/FAILED`）加入 `AuditAction`（全量 40→**44**）并新增 `AuditTargetType.COMMAND`；真实操作与模拟操作均触发；`detail` 仅含非敏感信息且 ≤500 字符。
- **AC-45** 给自定义角色仅勾选部分指令/对账权限后，同一 token 的下一请求即生效；取消勾选后即时 403（延续 001 即时生效语义）。
- **AC-46** 既有 001~004 测试零回归：仅允许按本规格更新「数量类硬编码断言」——权限键数 37→44、模块分布 `[5,10,10,12]`→`[5,10,10,12,7]`、模块数 4→5、`AuditAction` 40→44、OpenAPI 路径/操作数、迁移链 `0001~0004`、002 删除设备清理计数；其余断言不改。
- **AC-47** OpenAPI 契约：路径 42→**51**、操作 53→**62**（新增 9 条路径 / 9 个操作，§3.1/§3.2）；`scripts/e2e_001_smoke.py` 权限键数断言 37→44 后仍 100/100 通过。

### US-07 前端（AC-48~AC-56）

- **AC-48** 「策略管理」分组新增「指令中心」（`/commands`，权限 `GET /api/commands`）与「生效与对账」（`/policy-reconciliation`，权限 `GET /api/policy-reconciliations`），位于「冲突检测」之后；空分组隐藏、路由守卫按 `meta.permission` 拦截（012 机制不变）。
- **AC-49** 指令中心页：六态筛选 + 设备标识筛选 + 分页；列：指令 ID、设备（deviceId + model）、尝试、状态 tag（中文六态）、创建时间、过期时间；「下发指令」按 `POST /api/devices/{device_id}/commands` 权限显隐；行操作随状态显示：详情、模拟拉取（PENDING）、模拟签收（PULLED）、模拟结果（ACKED）。
- **AC-50** 下发指令弹窗：选择 ACTIVE 设备（展示 deviceId / 型号 / 在线状态）+ `ttlSeconds`（默认 300）+ `maxRetries`（默认 3）；提交调 `POST /api/devices/{id}/commands`，成功 toast 并刷新列表；后端 1001/1004/1006 文案原样 `ElMessage` 展示。
- **AC-51** 模拟结果弹窗：支持「成功（按期望值）」「成功（自定义 appliedBody JSON）」「失败（errorMessage）」三种；自定义 JSON 解析失败本地提示且不提交；失败必填 `errorMessage`；成功后刷新列表并更新状态 tag。
- **AC-52** 指令详情抽屉：基本信息与时间线（createdAt / expiresAt / pulledAt / ackedAt / finishedAt）、期望策略字段（中文标签 + 值 + 来源策略名/优先级/版本）、`appliedBody` JSON、`errorMessage`（FAILED 时显示）。
- **AC-53** 生效与对账页：对账状态筛选（全部/已生效/待生效/漂移）+ 分页；列：设备（deviceId + model + 在线 tag）、对账状态 tag、漂移字段（中文标签，空显示「—」）、期望字段数/已生效字段数、最近生效时间；行操作「查看差异」与「下发/重下发」（按 `POST /api/devices/{device_id}/commands` 权限显隐，二次确认后调用并刷新）；顶部提示「期望策略按优先级 + 严格度实时计算；实际以设备最近一次成功回执为准」。
- **AC-54** 对账详情抽屉：字段对照表（字段中文名、期望值、实际值、是否漂移、来源策略名/优先级/版本）、`reconcileStatus`、最近指令状态/时间、`appliedAt`；无期望字段时显示空态。
- **AC-55** 前端沿用 `src/shared/http.ts`，新模块位于 `src/modules/command/`（api 2 + views 2 + components 4）；不新增依赖、无 `any` / `@ts-ignore`，`type-check` 与 `build` 0 错。
- **AC-56** 真实浏览器实测完整流程（对账页/指令中心：下发 → PENDING → 模拟拉取 PULLED → 模拟签收 ACKED → 模拟成功 SUCCESS → 对账 SYNCED → 自定义 appliedBody 制造 DRIFTED → 重下发 → 再成功 → SYNCED；含过期、失败与无权限路径），且 001/012/002/003/004 既有菜单与核心页回归不破。

### US-08 迁移、质量与文档（AC-57~AC-61）

- **AC-57** Alembic 迁移 `0004_commands` 可升可降：空库 `upgrade head` 新增 `command`（19 列）与 `device_policy_state`（6 列）两表及索引/唯一约束，不动 001~004 表结构；`downgrade 0003_policies` 仅删除两表；再 `upgrade` 回到 0004。
- **AC-58** 后端新增自动化测试 `test_ac01_*`~`test_ac45_*`（按本规格编号命名，覆盖正/负向、冻结时钟边界）；001（76）+ 002（46）+ 003（37）+ 004（46）零回归；新增 `support_005.py` 与 `test_005_*.py`。
- **AC-59** 后端门禁：`pytest` 全绿、`ruff check .` 0 错；OpenAPI 51 路径 / 62 操作、权限键 44（分布 `[5,10,10,12,7]`）、`AuditAction` 44、`AuditTargetType.COMMAND`；`scripts/e2e_001_smoke.py` 100/100。
- **AC-60** QA 独立验收：门禁 + 001~004 回归 + 接口黑盒（含设备端拉取/回执真实 HTTP）+ 真实浏览器全流程 + 存储/审计核对（指令与设备状态落库、TTL 边界、幂等/重试/越权、drift 实时性），产出 `docs/verification/005-commands.md`。
- **AC-61** 文档回填与同步：`specs/backlog.md`（A5「已覆盖（005 六态 + TTL + 幂等键 + 重试上限）」、B3「已覆盖（003 在线派生 + 005 双层回执 + drift + 生效策略）」、B5 保持「已排期（迭代 2，005 明确不含高危）」、H9 现状补充「005 已做回执去重/幂等键与读时惰性过期，队列削峰待后续迭代」）；`README.md`（演示导览新增 005 步骤、已实现表新增指令/对账行、路线图移除 005、已知限制「指令为轮询拉取 + 读时惰性过期、无后台调度/队列」、目录树、测试数、文档导航 005 三件套 + 验证记录）。

## 8. 边界与风险

| 风险 | 缓解 |
|---|---|
| 期望策略与 004 冲突裁定不一致 | 逐字段裁定直接复用 004 排序口径（priority 降序 → 严格度降序 → policyId 升序），AC-03 显式校验与 `preferredPolicyId` 一致 |
| 指令幂等键冲突 / 重试无限膨胀 | `dedupe_key` 唯一（含 `attempt`），幂等返回不写库；失败重试受 `max_retries` 限制；`SUCCESS` 后重下发重置 `retry_count` |
| 过期依赖读操作，长期无人访问时 DB 中留着「名义 PENDING」 | 所有相关读写入口统一先惰性过期；对账/列表读时按 `now` 判断，等价于已过期；H9 后续可换后台调度器 |
| 指令与设备状态在删除设备后悬挂 | 002 `delete_device` 同事务清理 `command` 与 `device_policy_state`，AC-42 覆盖 |
| 多策略在途指令并存导致状态误判 | `pendingCommandId` 取 id 最大在途；`SYNCED` 仅在无任何在途指令时成立（AC-35） |
| `appliedBody` 被当作任意 JSON 注入 | 严格 9 字段白名单 + 类型/范围校验（允许 `{}`），非对象/未知字段/类型错一律 422/`1001` |
| 指令审计写放大 | 拉取不写审计、过期不写审计、幂等重复不写；仅新建、签收、结果各 1 条（H9） |
| 演示规模下对账全量计算 | 设备为演示级；期望策略批量计算避免 N+1；千级设备压测与索引优化沿用 H9/H5 后续迭代 |

## 9. DoD

1. AC-01~AC-61 逐条满足并有对应验证记录。
2. 后端 `pytest` 全绿（001 76 + 002 46 + 003 37 + 004 46 零回归）、`ruff check .` 0 错；`0004_commands` 升降级通过；`e2e_001_smoke.py` 100/100。
3. 前端 `type-check` / `build` 0 错；真实浏览器完成下发→拉取→签收→结果→对账→漂移→重下发→对齐全流程及既有功能回归。
4. 存储/审计核对：`command`/`device_policy_state` 落库正确、TTL 边界与重试上限生效、删除设备清理无悬挂；4 个新 action 全部由真实/模拟操作触发且 detail 无敏感信息。
5. 文档同步完成（spec/plan/tasks、verification、backlog、README），commit 可追溯并推送 `origin/main`。

## 10. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| Draft v1 | 2026-12-26 | 需求沟通四项口径用户选定推荐方案（设备拉取回执 + 管理端模拟 / 六态 + TTL + 幂等键 / 双层状态 + 快照比对 + drift / 不含高危）；形成 Draft v1，AC-01~AC-61，待用户「确认」冻结为 Approved v1 |
