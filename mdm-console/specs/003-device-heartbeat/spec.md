# 003 设备心跳与在线状态 — 规格说明

- 状态：Approved v1.2（2026-12-26 用户回复「确认」冻结 v1；v1.1 实施澄清 `DEVICE_METADATA_CHANGED` 的 detail 受 `audit_log.detail` 列 500 字符上限约束，超长时退化为合法 JSON；v1.2 仅把 AC-46 验证记录文件名对齐为 `003-device-heartbeat.md`，不改语义、不改表结构、不新增 AC；后续变更须版本 +1 并说明原因）
- 创建日期：2026-12-26
- 依据：`specs/000-constitution.md` v1.1、`specs/002-device-groups/spec.md` Approved v1.1、`specs/012-navigation-modularity/spec.md` Approved、`specs/backlog.md`（B3 / H9 / A6）、`docs/development-standards.md`
- 复用既有资产：`device.last_seen_at`（002 §2.3 已预留，本轮开始写入）、`device.android_version / api_level / rom / security_patch_level`、设备令牌鉴权 `get_current_device`、`app/core/clock.py`（可冻结时钟）、`app/audit.record()`（独立会话）

## 1. 背景与范围

招标要求「设备注册与分组、策略下发、管理员权限和操作日志」以及「维护不同 Android 版本的兼容性、核验公开安全补丁」。设备是否在线、最近一次上报的 Android 版本 / ROM / 安全补丁级别（SPL），是后续策略下发（005）、补丁合规（008）、版本兼容矩阵（009）与仪表盘（010）的共同输入。本 feature 建立：**设备心跳 → `last_seen_at` → 在线状态服务端派生 → 心跳携带版本/ROM/SPL 变更即更新并审计 → 管理台可见与筛选**。

**四项已确认口径（用户 2026-12-26 选定，均为推荐方案）**：
1. **在线判定：纯派生**。仅心跳更新 `device.last_seen_at`；`online = (last_seen_at != NULL) and (now - last_seen_at <= HEARTBEAT_ONLINE_TTL_SECONDS)`（默认 90 秒）。不落 `online` 冗余列、不引入后台调度任务（对应 B3 / H9）。
2. **心跳协议：带建议间隔**。`POST /api/device/v1/heartbeat`（设备令牌 Bearer）；请求体全部可选；响应返回 `serverTime` 与 `nextHeartbeatSeconds`（默认 60 秒，可配），后续调整频率无需改客户端。
3. **元数据上报：变更即更新并审计**。心跳可携带 `androidVersion / apiLevel / rom / securityPatchLevel`；与设备现值不同才更新 `device` 对应列，并写 1 条 `DEVICE_METADATA_CHANGED` 审计（含字段前后值，不含任何令牌或哈希）；值未变化不写审计。
4. **审计与可见性：心跳不逐条审计**。心跳请求本身不写审计（按 H9 避免高频写放大）；管理端 `GET /api/devices` 响应新增 `online`（派生）与既有 `lastSeenAt`，新增 `online=true|false` 筛选；**不新增权限键**（仍 25 项，沿用 `GET /api/devices` / `PUT /api/devices`）。

**配套演示入口**：与 002「模拟注册」同理（A6 的延续），管理端提供 `POST /api/devices/{id}/simulate-heartbeat`，复用同一心跳服务，供无真机时演示在线状态翻转与元数据变更；完整设备模拟器仍归 006。

**不做**（归其他 feature）：策略定义/分配/下发/回执（004/005）、设备模拟器全功能（006）、审计查询与哈希链（007）、补丁基线比对与合规判定（008）、版本兼容矩阵与分布统计（009）、仪表盘在线率汇总（010）、心跳写放大治理（Redis TTL / 时序库 / 分区表，H9 治理归后续迭代）、限流（H6）。

## 2. 数据模型

**不新增表、不新增列、不新增 Alembic 迁移**（`alembic upgrade head` 仍止于 `0002_device_groups`）：`device.last_seen_at` 与 4 个元数据列均为 002 已建。

| 既有列 | 003 中的写入规则 |
|---|---|
| `last_seen_at` | 每次成功心跳置为服务端 `clock.now()`（UTC naive）；**不刷新 `updated_at`**（高频写入不污染业务更新时间） |
| `android_version` / `api_level` / `rom` / `security_patch_level` | 仅当心跳请求中「出现且非 null」的字段与现值不同时更新；同时刷新 `updated_at` |
| `status` / 归属资产列 / `serial` / `brand` / `model` / `registered_at` | 003 不修改 |

**无 `online` 列**：在线状态在任何读取点用同一纯函数 `is_online(last_seen_at, now)` 派生，禁止缓存到 DB 或进程内存。

## 3. API 契约

统一响应 `{code, message, data}`、分页 `{items,total,page,size}`、错误码沿用 `0 / 1001~1007 / 5000`（**不新增错误码**），请求模型继承 `ApiModel`（camelCase、`extra="forbid"`）。

### 3.1 设备端（`/api/device/v1/*`，设备令牌 Bearer，独立于管理台 RBAC）

| 方法与路径 | 鉴权 | 请求 | 响应 |
|---|---|---|---|
| `POST /api/device/v1/heartbeat` | `Authorization: Bearer <deviceToken>` | body 可省略或 `{}`；可选 `{androidVersion?, apiLevel?, rom?, securityPatchLevel?}` | `{serverTime, nextHeartbeatSeconds, lastSeenAt, metadataChanged}` |
| `GET /api/device/v1/me` | 同上 | 无 | 002 既有字段 + 新增 `online: boolean` |

- 鉴权失败（无令牌 / 伪造 / 管理台 access token / 设备已删除）与设备 `DISABLED` / `RETIRED` → 401 / `1002`「设备令牌无效或已失效」（沿用 `get_current_device`，不新增错误分支）。
- 心跳请求体字段约束：`androidVersion ≤ 32`、`apiLevel 20~40`、`rom ≤ 64`、`securityPatchLevel` 匹配 `^\d{4}-(0[1-9]|1[0-2])-(01|05)$`（与 002 §3.1 注册校验同源）；未知字段（如 `batteryLevel`）→ 422 / `1001`。
- `nextHeartbeatSeconds` = `HEARTBEAT_INTERVAL_SECONDS`；`serverTime` = 本次心跳服务端时间（UTC ISO `...Z`）；`lastSeenAt` = 写入后的 `last_seen_at`；`metadataChanged` 表示本次是否发生元数据更新。

### 3.2 管理端（受 001 动态角色授权；**不新增权限键**，权限目录仍 25 项）

| 方法与路径 | 权限键 | 变更说明 |
|---|---|---|
| `GET /api/devices` | `GET /api/devices`（既有） | 查询参数新增 `online?: boolean`；每项响应新增 `online: boolean`（`lastSeenAt` 002 已有） |
| `POST /api/devices/{id}/simulate-heartbeat` | `PUT /api/devices`（既有） | **新增端点**：管理端模拟心跳。body 可省略，字段同 §3.1；调用与真实心跳同一服务，返回同 §3.1 响应结构 |

- `online` 筛选与 `keyword / groupId / status / page / size` 可任意组合；`online=true` 仅返回在线设备，`online=false` 仅离线（含从未心跳）；不传时行为与 002 完全一致。
- `online` 传非布尔值（如 `online=abc`）→ 422 / `1001`。
- 模拟心跳：未知设备 id → 404 / `1004`；设备 `DISABLED` / `RETIRED` → 400 / `1006`「设备已禁用或退役，无法模拟心跳」；无 `PUT /api/devices` 权限 → 403 / `1003` + `ACCESS_DENIED`。

## 4. 业务规则

1. **在线派生（唯一口径）**：`online = last_seen_at is not None and (now - last_seen_at) <= timedelta(seconds=HEARTBEAT_ONLINE_TTL_SECONDS)`；`now - last_seen_at == TTL` 视为在线（闭区间）；`now` 一律取自 `clock.now()`，测试冻结时钟即可验证。
2. **心跳语义**：每次成功心跳必写 `last_seen_at`（覆盖旧值）并返回 §3.1 响应；心跳不改变 `status`，禁用/退役设备心跳被鉴权拒绝（401/1002）。
3. **元数据合并**：只有请求中**出现且非 null**（`model_fields_set`）的字段参与比较；未传或显式 `null` 的字段保持原值、不置空。值相同不写库、不写审计；至少一个字段变化才算 `metadataChanged=true`，此时 `updated_at = now`。
4. **元数据审计**：每次心跳至多写 1 条 `DEVICE_METADATA_CHANGED`（多字段变更合并），detail 结构 `{deviceId, changes: {<field>: {from, to}}, simulated?: true}`——`from/to` 为字段名对应值（可为 null），**不含任何令牌、哈希或请求头**。`audit_log.detail` 列上限 500 字符（001 建表，不改列）：序列化后的 JSON **必须 ≤ 500 字符且为合法 JSON**；当其超过 500 字符（如 deviceId 接近 128 字符且 4 字段同时变更）时，退化为 `{"deviceId": <原值>, "changed": [<变更字段名...>], "simulated"?: true, "truncated": true}`（只保留字段名、不保留值，仍只写 1 条），由 `audit.record()` 的 500 字符截断仅作最后防线、心跳 detail 不应触发截断。
5. **模拟心跳**：`simulate_heartbeat(device_pk, payload)` 与 `heartbeat(device, payload)` 共用同一实现；模拟时 `simulated=true` 仅体现在审计 detail；其余（`last_seen_at`、`metadataChanged`、响应结构）与真实心跳一致；对非 ACTIVE 设备直接 400/1006，不走设备令牌鉴权。
6. **配置**：`HEARTBEAT_INTERVAL_SECONDS` 默认 `60`（范围 10~3600）、`HEARTBEAT_ONLINE_TTL_SECONDS` 默认 `90`（范围 10~3600）；**TTL 必须 ≥ interval**，违反时 `Settings` 校验失败（启动即报错，不静默运行）。
7. **兼容性**：`GET /api/devices` 响应仅新增 `online` 字段，既有字段与分页结构不变；`002` 全部端点、权限键（25）、设备端 `register`/`me` 语义不变（`me` 仅增 `online`）；`scripts/e2e_001_smoke.py` 不需修改。

## 5. 审计事件（扩展 `AuditAction`，独立会话写入）

新增 1 个 action：`DEVICE_METADATA_CHANGED`（全量 32 → 33；不新增 `DEVICE_HEARTBEAT`，心跳不逐条审计）。

- 触发方：设备端心跳（`actor_type = DEVICE`、`actor_id = device.id`）或管理端模拟心跳（同为 `actor_type = DEVICE`，`detail.simulated = true`，与 002 模拟注册口径一致）。
- `target_type = DEVICE`、`target_id = deviceId[:64]`、`result = SUCCESS`、`detail` 见 §4.4。
- 001 的 19 个与 002 的 13 个 action 不变；`test_001_audit_seed.py` 中 `len(AuditAction) == 32` 按本规格改为 33（唯一允许的 001 测试数值变更）。

## 6. 前端规格（延续 012 模块化与 002 `modules/device`）

### 6.1 模块与文件（不新增模块目录、不新增依赖）

| 文件 | 改动 |
|---|---|
| `src/shared/types/index.ts` | `DeviceItem` 增 `online: boolean`；新增 `HeartbeatResult`、`SimulateHeartbeatPayload` |
| `src/modules/device/api/devices.ts` | `listDevices` 参数增 `online?: boolean`；新增 `simulateHeartbeat(id, payload?)`（`POST /api/devices/{id}/simulate-heartbeat`） |
| `src/modules/device/views/DevicesView.vue` | 新增「在线状态」「最后心跳」两列；新增在线状态筛选；行操作「模拟心跳」；15 秒静默轮询刷新 |

### 6.2 页面要点

- **在线状态列**：`online === true` → 绿色 `el-tag`「在线」，否则灰色「离线」；`lastSeenAt` 为空显示「—」，否则按既有时间格式显示。
- **筛选**：在线状态下拉（全部 / 在线 / 离线）映射到 `online` 查询参数（全部不传），与 keyword / 分组 / 状态筛选一起触发第 1 页查询。
- **模拟心跳**：行操作按钮仅对 `can('PUT /api/devices')` 显示；点击后直接以空 body 调 `simulateHeartbeat`（不弹表单）；成功 toast「心跳已上报」/ 元数据变化时 toast「心跳已上报（元数据已更新）」并静默刷新当前页；后端 1006 文案原样 `ElMessage` 展示；失败不破坏当前列表。
- **自动刷新**：`setInterval` 15 秒（常量 `DEVICE_REFRESH_INTERVAL_MS = 15000`）静默调用当前查询（保留筛选与页码、不显示全屏 loading、不闪表格）；`onBeforeUnmount` 与 `onDeactivated` 清除定时器，避免离开页面后继续请求；请求进行中不叠发（复用加载状态守卫或 in-flight 标记）。

## 7. 用户故事与验收标准

### US-01 设备心跳（AC-01~AC-10）

- **AC-01** 持有效设备令牌调 `POST /api/device/v1/heartbeat`（body `{}`）成功：`device.last_seen_at` 更新为服务端当前时间，响应 `{serverTime, nextHeartbeatSeconds, lastSeenAt, metadataChanged:false}`。
- **AC-02** 响应中 `serverTime`、`lastSeenAt` 为 UTC ISO（`YYYY-MM-DDTHH:MM:SSZ`）；`nextHeartbeatSeconds == HEARTBEAT_INTERVAL_SECONDS`（默认 60）。
- **AC-03** 无令牌、伪造令牌、使用管理台 access token 调心跳均 401 / `1002`「设备令牌无效或已失效」。
- **AC-04** 设备被禁用、退役或删除后，原设备令牌心跳 401 / `1002`。
- **AC-05** 连续 N 次心跳（元数据无变化）`audit_log` 不新增任何记录（心跳不逐条审计）。
- **AC-06** 心跳请求不带 body 或 body 为空对象 `{}` 均可成功（均可省略）。
- **AC-07** 心跳请求字段非法：未知字段（如 `batteryLevel`、`foo`）、`apiLevel` 越界（19 / 41）、`securityPatchLevel` 非法格式、`androidVersion` 超长 → 422 / `1001`，且不更新 `last_seen_at`。
- **AC-08** 心跳响应与 `GET /api/device/v1/me` 响应不回显任何令牌或哈希；`me` 新增 `online: boolean`，其值与在线派生规则一致。
- **AC-09** 心跳不修改 `status`、`department`、`owner`、`location`、`asset_no`、`serial`、`brand`、`model`、`device_id`、`registered_at`、`created_at`。
- **AC-10** 仅刷新心跳（元数据未变）时 `updated_at` 不变；发生元数据变更时 `updated_at` 刷新为本次心跳时间。

### US-02 在线状态派生（AC-11~AC-16）

- **AC-11** `last_seen_at` 为 NULL（从未心跳）时 `online == false`。
- **AC-12** `now - last_seen_at <= HEARTBEAT_ONLINE_TTL_SECONDS` 时 `online == true`；`now - last_seen_at == TTL` 边界仍为 `true`（冻结时钟）。
- **AC-13** `now - last_seen_at > HEARTBEAT_ONLINE_TTL_SECONDS` 时 `online == false`（冻结时钟推进 1 秒即翻转为离线）。
- **AC-14** 数据库无 `online` 冗余列：`device` 表列集合与 002 一致（不新增迁移、不新增列）。
- **AC-15** 默认配置 `HEARTBEAT_INTERVAL_SECONDS=60`、`HEARTBEAT_ONLINE_TTL_SECONDS=90`；通过环境变量覆盖后 `nextHeartbeatSeconds` 与在线判定阈值随之变化（如 interval=30、TTL=45）。
- **AC-16** `HEARTBEAT_ONLINE_TTL_SECONDS < HEARTBEAT_INTERVAL_SECONDS` 时 `Settings` 校验失败（构造即抛 `ValidationError`，应用不启动）；`nextHeartbeatSeconds` 配置超出 [10, 3600] 同样校验失败。

### US-03 心跳元数据上报与审计（AC-17~AC-24）

- **AC-17** 心跳携带 `androidVersion` / `apiLevel` / `rom` / `securityPatchLevel` 且与现值不同 → `device` 对应列更新为上报值，响应 `metadataChanged=true`。
- **AC-18** 请求中未出现或显式为 `null` 的字段不参与更新、不置空原值（仅 `model_fields_set` 中且非 null 的字段生效）。
- **AC-19** 上报字段值与现值完全相同（或全部为 null）→ 不更新元数据、`metadataChanged=false`、不写审计。
- **AC-20** 元数据变更写 1 条 `DEVICE_METADATA_CHANGED` 审计：`actor_type=DEVICE`、`actor_id=device.id`、`target_type=DEVICE`、`target_id=deviceId[:64]`、`result=SUCCESS`；`detail` 含 `deviceId` 与 `changes`（字段名 → `{from, to}`）。
- **AC-21** 一次心跳多个字段同时变更 → 只写 1 条审计，`detail.changes` 包含全部变更字段；`detail` 始终为**合法 JSON 且长度 ≤ 500 字符**（超过 500 字符时退化为 `{deviceId, changed:[字段名...], truncated:true}` 合法 JSON，仍只 1 条，不含值）。
- **AC-22** 元数据连续两次变更 → 写 2 条审计，第二条的 `from` 为第一次更新后的值。
- **AC-23** 元数据变更后 `GET /api/device/v1/me` 与 `GET /api/devices` 返回新值；无变化心跳期间该 action 审计计数不增长。
- **AC-24** `DEVICE_METADATA_CHANGED` 的 `detail` 不含任何令牌与哈希（无 `deviceToken`、无 64 位 hex 串、无 `Authorization`），仅字段名与前后值。

### US-04 管理端在线可见性（AC-25~AC-30）

- **AC-25** `GET /api/devices` 每项新增 `online: boolean`（与设备端同一派生函数）并保留 `lastSeenAt`；响应字段白名单不含任何哈希。
- **AC-26** `GET /api/devices?online=true` 只返回在线设备；`online=false` 只返回离线（含从未心跳）设备；`total` 与筛选结果一致。
- **AC-27** `online` 可与 `keyword`、`groupId`、`status`、`page`、`size` 组合，结果与单独筛选语义一致；不传 `online` 时结果与 002 完全一致。
- **AC-28** **不新增权限键**：`GET /api/permissions` 仍 25 项（`GET /api/devices`、`PUT /api/devices` 负责新筛选与模拟心跳）；默认角色仍 0 权限，访问 `GET /api/devices?online=true` 与 `simulate-heartbeat` 均 403 / `1003` + `ACCESS_DENIED`。
- **AC-29** `online` 传非布尔值（`abc`、`1.5`）→ 422 / `1001`；`page=0`、`size=101` 等既有边界保持 422 / `1001`。
- **AC-30** 同一进程内无缓存/无后台任务：心跳后立即查询 `online=true` 命中；冻结时钟推进超过 TTL 后同一查询变为 `online=false`。

### US-05 模拟心跳入口（AC-31~AC-35）

- **AC-31** `POST /api/devices/{id}/simulate-heartbeat` 需 `PUT /api/devices` 权限，调用与真实心跳同一服务：更新 `last_seen_at`、返回 `{serverTime, nextHeartbeatSeconds, lastSeenAt, metadataChanged}`。
- **AC-32** 模拟心跳 body 可省略或 `{}`：仅刷新 `last_seen_at`，不写审计；随机值不改变任何元数据列。
- **AC-33** 模拟心跳携带与现值不同的元数据 → 更新列并写 `DEVICE_METADATA_CHANGED`：`actor_type=DEVICE`、`actor_id=device.id`、`detail.simulated=true`、`detail.changes` 含变更字段前后值。
- **AC-34** 模拟心跳未知设备 id → 404 / `1004`；`DISABLED` / `RETIRED` 设备 → 400 / `1006`「设备已禁用或退役，无法模拟心跳」；非法字段 → 422 / `1001`。
- **AC-35** 无 `PUT /api/devices` 权限的角色（含默认角色）调 `simulate-heartbeat` → 403 / `1003` + `ACCESS_DENIED`；仅具备 `GET /api/devices` 的自定义角色也只能看不能模拟。

### US-06 前端（AC-36~AC-42）

- **AC-36** 设备列表新增「在线状态」列（在线绿色 tag / 离线灰色 tag，取自响应 `online`）与「最后心跳」列（`lastSeenAt`，空显示「—」）。
- **AC-37** 设备列表新增「在线状态」筛选（全部 / 在线 / 离线 → 分别不传 / `online=true` / `online=false`），与 keyword、分组、状态、分页联动且重置到第 1 页。
- **AC-38** 行操作新增「模拟心跳」：点击后以空 body 调 `simulateHeartbeat`，成功 toast 并静默刷新当前页，该行「在线状态」变为「在线」、「最后心跳」更新；元数据变更时后续请求可见新值。
- **AC-39** 设备列表每 15 秒静默刷新当前查询（保留筛选与页码、不出现全屏 loading 遮罩）；离开页面（组件卸载）后定时器被清除，不再发请求。
- **AC-40** 在 `DISABLED` / `RETIRED` 设备上点「模拟心跳」，后端 400/`1006` 文案「设备已禁用或退役，无法模拟心跳」由 `ElMessage` 原样展示，列表状态不被破坏。
- **AC-41** 无 `PUT /api/devices` 权限时「模拟心跳」按钮不显示；前端沿用 `src/shared/http.ts` 与 `src/modules/device/api/`，不引入新依赖，无 `any` / `@ts-ignore`，`type-check` 与 `build` 0 错。
- **AC-42** 真实浏览器实测：初始「离线」→ 点「模拟心跳」→「在线」→ 切「离线」筛选该行消失 → 切「在线」筛选可见 → 15 秒轮询静默刷新无闪屏；001/012/002 既有菜单、分组、令牌、权限回归不破。

### US-07 质量与文档（AC-43~AC-46）

- **AC-43** 不新增 Alembic 迁移、不改表结构：仓库 `alembic/versions/` 仍为 `0001`、`0002`；空库 `upgrade head` 停在 `0002_device_groups`，`device` 表无 `online` 列。
- **AC-44** 后端新增自动化测试 `test_ac01_*` ~ `test_ac35_*`（按本规格编号命名，覆盖正/负向与冻结时钟）；001 的 76 项与 002 的 46 项零回归——既有断言仅按本规格更新两处：`test_001_audit_seed.py` 的 `len(AuditAction)` 32→33、设备响应白名单新增 `online`。
- **AC-45** 后端门禁 `pytest` 全绿、`ruff check .` 0 错；OpenAPI 契约由 31 路径 / 39 操作变为 **33 路径 / 41 操作**（新增 `POST /api/device/v1/heartbeat` 与 `POST /api/devices/{id}/simulate-heartbeat`）；权限键仍 25、AuditAction 33；`scripts/e2e_001_smoke.py` 不需改动且 100/100 通过。
- **AC-46** 产出 `docs/verification/003-device-heartbeat.md`（门禁、AC 覆盖、浏览器实测、存储/审计核对、DoD）；回填 `specs/backlog.md`（B3 在线派生「已覆盖（003）」、H9 心跳写放大备注 003 已做到「不逐条写库状态字段/不逐条审计」其余仍待迭代、A6 注明已提供模拟心跳）；同步 `README.md`（演示导览新增 003 步骤、已实现表新增「心跳与在线状态」行、路线图移除 003、目录树与测试数）。

## 8. 边界与风险

| 风险 | 缓解 |
|---|---|
| 心跳高频写 `last_seen_at` 造成 SQLite 写放大 | 演示规模可接受；心跳只做单列 UPDATE、不写审计、不刷新 `updated_at`；H9 治理（Redis TTL / 时序库 / 批量写）留待后续迭代，spec 与文档如实声明 |
| 纯派生导致「离线」只能在下一次读取时体现，无法事件化告警 | 本轮定位即「读取时派生」；离线事件/告警属 007/010 与运维迭代，不虚构 |
| TTL 配置小于心跳间隔造成设备反复在线/离线抖动 | `Settings` 强制 `TTL ≥ interval`，违反即启动失败；`.env.example` 给出说明 |
| 管理端将 `online` 误当可信设备状态做安全决策 | 文档明确 `online` 仅为最近心跳的新鲜度，不代表合规或可信（合规检测见 backlog C5） |
| 模拟心跳被误用于伪造在线 | 仅具 `PUT /api/devices` 权限的管理员可用；审计 detail 标 `simulated=true`，真实心跳无此字段 |

## 9. DoD

1. AC-01~AC-46 逐条满足并有对应验证记录。
2. 后端 `pytest` 全绿（001 76 + 002 46 零回归）、`ruff check .` 0 错；无新迁移（`alembic upgrade head` 仍止于 0002）且 `e2e_001_smoke.py` 100/100。
3. 前端 `type-check` / `build` 0 错；真实浏览器完成「离线 → 模拟心跳 → 在线 → 筛选 → 15 秒静默刷新」与 001/012/002 回归。
4. 存储/审计核对：`device` 表无 `online` 列；连续心跳 `audit_log` 零新增；元数据变更 `DEVICE_METADATA_CHANGED` 真实触发且 detail 无令牌/哈希。
5. 文档同步完成（backlog 回填、README 更新），commit 可追溯并推送 `origin/main`。

## 10. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1 | 2026-12-26 | 用户确认四项口径（在线纯派生 / 心跳带建议间隔 / 元数据变更即审计 / 心跳不逐条审计且不新增权限键）并回复「确认」，冻结为 Approved v1；AC-01~AC-46 |
| v1.1 | 2026-12-26 | 实施澄清：`DEVICE_METADATA_CHANGED` 的 detail 受 001 `audit_log.detail` 列 500 字符上限约束——正常长度保留 `changes` 前后值；超长退化为 `{deviceId, changed:[字段名...], truncated:true}` 合法 JSON（AC-21 措辞同步，§4.4 补充规则）。不改表结构、不新增 AC |
| v1.2 | 2026-12-26 | 验收后文档澄清：AC-46 验证记录文件名由 `003-heartbeat.md` 对齐为实际落盘的 `003-device-heartbeat.md`（与 plan 矩阵、README 导航一致）；纯文案，不改语义 |
