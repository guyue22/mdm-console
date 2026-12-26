# 005 策略下发与回执对账 — 技术方案

- 规格：`specs/005-command-reconciliation/spec.md`（Draft v1，待确认冻结）
- 依据：004 的 `policy/policy_fields.py`（`POLICY_FIELDS`）、`policy/conflicts.py`（命中关系与裁定排序）、`device/presence.py`（`is_online`）、002 设备鉴权 `device_auth.py` 与 `service.delete_device`

## 1. 关键决策

| # | 决策 | 理由 |
|---|---|---|
| 1 | 新增独立业务域 `app/modules/command/`（不塞进 `policy/`） | 指令与对账是 005 的独立领域（设备端协议 + 管理端下发/模拟/对账），按业务域分包延续 012；对账需要读 `policy` 的字段目录与命中关系，用函数调用而非跨模块 API 复用 |
| 2 | 期望策略读时计算，不落表；设备实际快照落 `device_policy_state` | 与 004 冲突检测同源（实时反映策略/分配/启停变化）；实际生效只认设备最近一次成功回执，必须落库留痕 |
| 3 | 指令过期「读时惰性推进」而非后台调度 | 沿用 003 无后台任务/无定时器的演示形态；所有指令读写入口统一调用 `expire_overdue(db, now=clock.now(), device_id=None)` |
| 4 | 幂等键含 `attempt`：`APPLY_POLICY:<devicePk>:<payloadHash[:16]>:<attempt>` | `dedupe_key` 需唯一；同内容在途幂等返回、终态后允许新 attempt；失败/过期重试受 `max_retries` 约束，`SUCCESS` 后重下发重置 `retry_count` |
| 5 | 双层回执：无 `result` = 签收（→ACKED）；有 `result` = 结果（→SUCCESS/FAILED） | 对应 backlog B3「下发成功 ≠ 生效」：`PULLED`（已下发）≠ `ACKED`（设备已收到）≠ `SUCCESS`（已应用） |
| 6 | `simulate-ack` 成功且省略 `appliedBody` 时默认取 `payload.desiredBody` | 管理台一键模拟「设备按期望成功应用」；显式传 `appliedBody` 可模拟漂移（浏览器验收需要）；真实设备端 `ack` 仍强制携带 `appliedBody` |
| 7 | 新模块「指令与对账」7 个权限键（总 37→44，分布 `[5,10,10,12,7]`）；新增 4 个审计 action（40→44）+ `AuditTargetType.COMMAND` | 权限按业务模块分组（权限树展示清晰）；设备端 2 端点沿用设备令牌鉴权、不占权限键（同 002/003） |
| 8 | 审计 actor 区分真实与模拟：设备端回执 `DEVICE`；管理端模拟 `ADMIN` + `detail.simulated=true` | 延续 002 设备端审计 `actor_type=DEVICE` 与 003 模拟心跳 `simulated=true` 口径；幂等/拉取/过期不写审计（H9 降噪） |
| 9 | `appliedBody` 校验复用 004 字段白名单校验，但允许空对象 `{}` | 设备可能没有任何生效策略；未知字段/类型错/越界仍 422/`1001` |
| 10 | 002 `delete_device` 同事务清理 `command` 与 `device_policy_state`（局部 import，不单独写审计） | 与 004 清理 `policy_assignment` 同模式，避免悬挂；不改变 002 既有返回与错误语义 |

## 2. 后端文件清单

### 2.1 修改（既有文件）

| 文件 | 改动 |
|---|---|
| `app/core/config.py` | 新增 `COMMAND_TTL_SECONDS=300`（10~86400）、`COMMAND_MAX_RETRIES=3`（0~5）、`COMMAND_POLL_INTERVAL_SECONDS=30`（5~600） |
| `app/core/exceptions.py` | 新增 `MSG_COMMAND_NOT_FOUND="指令不存在"`、`MSG_COMMAND_BAD_TRANSITION="当前状态不允许该操作"`、`MSG_COMMAND_DEVICE_NOT_ACTIVE="设备当前状态不允许下发指令"`、`MSG_COMMAND_RETRY_EXHAUSTED="重试次数已达上限"`、`MSG_COMMAND_SUCCESS_NEEDS_BODY="应用成功回执必须携带 appliedBody"`、`MSG_COMMAND_FAILED_NEEDS_MESSAGE="应用失败回执必须携带 errorMessage"` |
| `app/core/permissions.py` | 新增 `MODULE_COMMAND = "指令与对账"` 与 7 个权限键（sort 501~507），`PERMISSION_CATALOG` 追加 7 项（总数 44） |
| `app/models/enums.py` | `CommandType`（`APPLY_POLICY`）、`CommandStatus`（6 态）、`ReconcileStatus`（`SYNCED/PENDING/DRIFTED`）；`AuditAction` +4（40→44）；`AuditTargetType` +`COMMAND` |
| `app/models/__init__.py` | 注册 `Command`、`DevicePolicyState` |
| `app/main.py` | 装配 command 模块路由（设备端 + 管理端），保持 001~004 不变 |
| `app/modules/device/service.py` | `delete_device` 同事务删除该设备的 `command` 与 `device_policy_state`（局部 import `cleanup_command_for_device`，不为清理写审计） |
| `scripts/e2e_001_smoke.py` | 权限键数断言 37→44 |
| `app/core/constants.py`（视需要） | 新增 `DEFAULT_COMMAND_TTL_SECONDS` 等常量（若与 config 默认值重名则直接取配置） |

### 2.2 新增

| 文件 | 职责 |
|---|---|
| `alembic/versions/0004_commands.py` | `revision="0004_commands"`、`down_revision="0003_policies"`：建 `command`（19 列，`UNIQUE(dedupe_key)`，索引 `(device_id, status)`）与 `device_policy_state`（6 列，`UNIQUE(device_id)`）；downgrade 仅删两表与索引 |
| `app/modules/command/schemas.py` | 请求/响应模型：`DeployCommandRequest{ttl_seconds?, max_retries?}`、`AckCommandRequest{result?, applied_body?, error_message?}`、`CommandListItem/CommandDetail`、`CommandSourceItem`、`CommandPayload`、`DeviceCommandItem/PullCommandsResponse`、`EffectivePolicyDetail`、`ReconciliationItem`、`ReconciliationQuery` |
| `app/modules/command/desired.py` | `compute_desired(db, device)` 与批量 `compute_desired_for_devices(db, devices)`：复用 `policy_fields.POLICY_FIELDS`、命中关系（ACTIVE 策略经 `policy_assignment` GROUP→`device_group_member` 展开 ∪ DEVICE 直挂，按 `(device_pk, policy_id)` 去重）、排序键 `(priority 降序, 严格度降序, policyId 升序)`；返回 `(desiredBody, sources)` 与规范化 `payload` / `payloadHash`（`json.dumps(sort_keys=True, separators=(",",":"))` + `hashlib.sha256`） |
| `app/modules/command/service.py` | `expire_overdue()`（惰性过期，`finished_at=expires_at`）、`deploy_command()`（状态/幂等/重试/`dedupe_key`/审计）、`pull_commands()`（设备端拉取：过期→取 PENDING→置 PULLED）、`pull_one()`（模拟拉取）、`ack_command()`（设备/模拟共用：签收/结果/终态幂等/审计/upsert 状态）、`list_commands()`、`get_command()`、`get_effective_policy()`、`list_reconciliations()`、`cleanup_command_for_device()`、`_reconcile(device, desired, state, commands)`（派生 `driftFields` 与 `reconcileStatus`） |
| `app/modules/command/api/device_commands.py` | `GET /api/device/v1/commands`、`POST /api/device/v1/commands/{command_id}/ack`（设备令牌依赖沿用 `device.device_auth`；未知/非本设备指令 404/1004） |
| `app/modules/command/api/commands.py` | 7 个管理端端点（§3.2）：列表/详情/下发/simulate-pull/simulate-ack/effective-policy/policy-reconciliations，权限依赖用 `require_perm(P_GET_COMMANDS)` 等常量 |
| `app/modules/command/api/__init__.py` | 聚合两个 router（`api_router`），供 `main.py` 注册（延续 002 聚合器模式，避免 `api.py` 与 `api/` 同名遮蔽） |
| `app/modules/command/__init__.py` | 包标记 |
| `tests/support_005.py` | 005 测试 helper：建策略/分配/下发/拉取/回执/对账查询、冻结时钟推进、权限客户端 |
| `tests/test_005_desired_commands.py` | AC-01~AC-12 |
| `tests/test_005_ttl.py` | AC-13~AC-17 |
| `tests/test_005_device_protocol.py` | AC-18~AC-27 |
| `tests/test_005_simulate_admin.py` | AC-28~AC-33 |
| `tests/test_005_reconciliation.py` | AC-34~AC-42 |
| `tests/test_005_permissions_contract.py` | AC-43~AC-47 |

### 2.3 既有测试需同步的数量类硬编码（仅限这些）

- 权限键总数 37→44、模块数 4→5、模块分布 `[5,10,10,12]`→`[5,10,10,12,7]`、`MODULE_COMMAND` 存在：`test_001_audit_seed.py`、`test_001_auth_me_password.py`、`test_001_roles.py`、`test_002_simulate_permissions.py`、`test_003_presence.py`、`test_003_simulate_permissions.py`。
- `AuditAction` 40→44、`AuditTargetType.COMMAND`、OpenAPI 路径 42→51 / 操作 53→62、迁移 head `0004_commands`（链 `["0001","0002","0003","0004"]`）：`test_003_simulate_permissions.py`、`test_001_audit_seed.py`。
- 002 删除设备清理断言若涉及相关计数按 AC-42 同步。

## 3. 关键实现要点（后端）

1. **惰性过期统一入口**：`service.expire_overdue(db, now=None, device_id=None)`：
   `UPDATE command SET status='EXPIRED', finished_at=expires_at WHERE status='PENDING' AND expires_at <= :now`（`device_id` 可选过滤）；调用方无需逐条循环；测试用冻结 `clock.now()` 推进到 `expiresAt` 精确断言闭区间。
2. **期望计算批量防 N+1**：`list_reconciliations` 一次查询全部设备、一次查询全部 ACTIVE 策略、一次查询全部分配与组成员、一次查询全部在途/最新指令、一次查询全部 `device_policy_state`，内存按 `(device_pk, policyId)` 去重后逐设备裁定。
3. **指令下发事务**：`deploy_command` 先 `expire_overdue(device_id)`，再按 `payload_hash` 查该设备最新一条历史指令（`ORDER BY id DESC LIMIT 1`），按规则决定「幂等返回 / 建新 attempt / 1006 上限」；新建与 `COMMAND_CREATE` 审计在同一业务事务后写审计（审计独立会话，失败不影响业务回滚语义同 001）。
4. **回执状态机**（`ack_command(db, command, payload, actor, simulated, session_factory, ip)`）集中一处，设备端与管理端模拟共用：
   - 终态（SUCCESS/FAILED）→ 幂等返回；`EXPIRED` / `PENDING` 或（`PULLED` 收到 `result`）→ 400/1006；签收 `PULLED→ACKED`；结果 `ACKED→SUCCESS/FAILED`；校验顺序：Pydantic（`result` 枚举）→ 状态机 → `appliedBody`/`errorMessage` 业务校验（状态机优先，先 1006 后 1001，测试固定该顺序）。
5. **`appliedBody` 校验**：复用 004 `policy_fields` 的字段校验函数并加 `allow_empty=True`；非 dict → 422/1001「策略体必须为 JSON 对象」；未知 key →「策略体包含未知字段」；类型/越界复用原文案。
6. **`CommandDetail` 填充**：`deviceId` 取 `device.device_id`（业务标识）、`createdByUsername` 取管理员用户名；`payload` 反序列化自 `payload_json`；`appliedBody` 反序列化自 `applied_body_json`。
7. **对账派生**：`driftFields` 以 `POLICY_FIELDS` 顺序遍历 `set(desired) | set(applied)`；`reconcileStatus` 优先级 `PENDING > DRIFTED > SYNCED`；`pendingCommandId` = 该设备在途（PENDING/PULLED/ACKED）指令 id 最大值；`latestCommand` = 该设备 id 最大的指令。
8. **`CommandDetail` 返回时机**：设备端 `ack` 返回 `CommandDetail`（含 payload 快照，便于设备端排障；不含任何令牌）；`simulate-pull/ack` 与 `deploy` 返回同一模型。

## 4. 前端文件清单

| 文件 | 改动 |
|---|---|
| `src/shared/types/index.ts` | 新增 005 类型：`CommandStatus`、`CommandType`、`ReconcileStatus`、`CommandPayload`、`CommandSourceItem`、`CommandListItem`、`CommandDetail`、`PullCommandsResponse`、`EffectivePolicyDetail`、`ReconciliationItem`、相关请求类型 |
| `src/modules/command/api/commands.ts` | `listCommands`、`getCommand`、`deployCommand`、`simulatePull`、`simulateAck` |
| `src/modules/command/api/reconciliations.ts` | `listReconciliations`、`getEffectivePolicy` |
| `src/modules/command/views/CommandsView.vue` | 指令中心：筛选/分页/表格/状态 tag/行操作/下发按钮 |
| `src/modules/command/views/ReconciliationView.vue` | 生效与对账：筛选/分页/表格/状态 tag/漂移字段标签/行操作「查看差异」「下发/重下发」 |
| `src/modules/command/components/CommandDeployDialog.vue` | 下发指令弹窗（设备选择 + ttlSeconds + maxRetries） |
| `src/modules/command/components/CommandSimulateAckDialog.vue` | 模拟结果弹窗（按期望成功 / 自定义 appliedBody / 失败 + errorMessage） |
| `src/modules/command/components/CommandDetailDrawer.vue` | 指令详情抽屉（时间线、期望字段与来源、appliedBody、errorMessage） |
| `src/modules/command/components/ReconcileDetailDrawer.vue` | 对账详情抽屉（期望 vs 实际字段对照表 + 最近指令） |
| `src/router/menus.ts` | 「策略管理」分组追加两项：`/commands` 指令中心、`/policy-reconciliation` 生效与对账（权限键见 spec §6.1） |
| `src/router/index.ts` | 两条懒加载路由（`meta.permission` 对应 `GET /api/commands`、`GET /api/policy-reconciliations`） |

约定：沿用 `PoliciesView.vue` 的 `auth.hasPerm(...)` 显隐模式（写操作按钮按对应权限裁剪——本轮新增页面执行该约定）；字段中文标签复用 004 的标签来源（`GET /api/policy-fields` 或前端静态映射，实施时优先复用已有映射）。

## 5. AC 覆盖矩阵（计划）

| AC 组 | 后端测试文件 | 浏览器（QA） | 备注 |
|---|---|---|---|
| AC-01~AC-12 期望与下发 | `test_005_desired_commands.py` | AC-50/AC-56 下发、重下发 | 幂等/重试/上限/非 ACTIVE 设备全走 HTTP |
| AC-13~AC-17 TTL 与惰性过期 | `test_005_ttl.py` | AC-56 过期 | 冻结 `clock.now()` 精确边界 |
| AC-18~AC-27 设备端拉取与回执 | `test_005_device_protocol.py` | AC-56 模拟入口等价流程 | 真实设备令牌 HTTP（`Authorization: Bearer`） |
| AC-28~AC-33 模拟与查询 | `test_005_simulate_admin.py` | AC-49~AC-52 | 审计 actor=ADMIN + `simulated=true` |
| AC-34~AC-42 对账与漂移 | `test_005_reconciliation.py` | AC-53/AC-54/AC-56 | 删除设备级联在 pytest 覆盖 |
| AC-43~AC-47 权限/审计/契约 | `test_005_permissions_contract.py` | AC-48/AC-56 无权限路径 | 数量断言集中在契约用例 |
| AC-48~AC-56 前端 | `type-check`/`build` + 浏览器断言 | QA `005` 浏览器脚本 | 沿用 QA CDP 工具链 |
| AC-57~AC-61 迁移/文档/DoD | Alembic 独立临库检查 + QA 核对 | — | 文档在 T04/T06 回填 |

## 6. 测试与门禁口径

- 新测试命名 `test_acNN_<slug>`（AC-01~AC-45 逐条对应、允许一测覆盖多条相近 AC；无缺号）；冻结时钟边界用 `monkeypatch` 替换 `clock.now`。
- 预计新增 ~50 项（实际数由后端回报），全量 pytest 目标为 205 + 新增（零回归）。
- 门禁：`pytest` 全绿、`ruff check .` 0 错、`type-check`/`build` 0 错、`e2e_001_smoke.py` 100/100、OpenAPI 51 路径 / 62 操作、权限 44（`[5,10,10,12,7]`）、`AuditAction` 44、`AuditTargetType.COMMAND`、迁移 `0004_commands` 升→降→再升。

## 7. 实施顺序与依赖

1. 先建 `0004_commands` 与模型/枚举/权限/异常/配置（后端）、前端类型与 API（前端）——前后端可并行。
2. 后端：`desired.py` → `service.py`（过期/下发/拉取/回执/对账/清理）→ 设备端与管理端路由 → `main.py` 装配 → `tests/` 新用例 + 既有数量断言同步 → `e2e_001_smoke.py` 37→44。
3. 前端：`shared/types` → `modules/command/`（api → components → views）→ 菜单/路由 → `type-check`/`build`。
4. 联调：后端门禁全绿后启动本地 8000/5173 做一轮冒烟，再交 QA T05 独立验收。
5. 文档：T04 由 lead 同步 backlog 与 README 结构；T06 由 lead 汇总回填数字、commit/push。

## 8. 风险与取舍

- 惰性过期在「写到一半被读」的边界：`expire_overdue` 用单条 `UPDATE ... WHERE status='PENDING' AND expires_at<=now`，与后续 `PENDING` 查询同事务执行，避免拉取到已过期指令。
- SQLite 并发写：本 feature 增加 `command` 写路径，仍为演示级单实例（H2/H9 后续迭代）。
- 测试数量断言扩散：仅改数量类硬编码，不动语义断言；由 `test_005_permissions_contract.py` 集中钉住 44/51/62/44/迁移链。
