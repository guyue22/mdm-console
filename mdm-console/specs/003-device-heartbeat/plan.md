# 003 设备心跳与在线状态 — 技术方案（plan）

- 对应规格：`specs/003-device-heartbeat/spec.md`（Approved v1.1）
- 依赖：002 设备域模块（`app/modules/device/`、`device.last_seen_at` 列、设备令牌鉴权）；无新依赖、无新迁移。

## 1. 关键设计

1. **在线派生唯一入口**：新增 `app/modules/device/presence.py`
   - `is_online(last_seen_at: datetime | None, now: datetime | None = None) -> bool`：`last_seen_at is not None and (now or clock.now()) - last_seen_at <= timedelta(seconds=get_settings().HEARTBEAT_ONLINE_TTL_SECONDS)`。
   - 所有读取点（`device_item()`、`portal_me()`、`list_devices()` 的 `online` 过滤、`heartbeat()` 响应）只调用它，禁止在别处手写比较；禁止落库、禁止缓存。
2. **配置**：`Settings` 增加 `HEARTBEAT_INTERVAL_SECONDS: int = 60`、`HEARTBEAT_ONLINE_TTL_SECONDS: int = 90`（均 `Field(ge=10, le=3600)`），`@model_validator(mode="after")` 校验 `TTL >= INTERVAL`，违反抛 `ValueError`（`Settings` 构造失败 → 应用启动失败）。测试可直接实例化 `Settings(...)` 断言，也可用 `monkeypatch.setenv` + 清 `get_settings.cache_clear()`。
3. **心跳服务**（`app/modules/device/service.py`）：
   - `heartbeat(db, device, payload, *, session_factory, ip, simulated=False) -> HeartbeatResult`：
     1. `now = clock.now()`；构造 `updates = {f: v for f in payload.model_fields_set if (v := getattr(payload, f)) is not None}`（仅出现且非 null）。
     2. 对比 `device.<col>` 现值，收集 `changes = {camel: {"from": old, "to": new}}`；有变化则 `setattr` + `updated_at = now`。
     3. 恒写 `device.last_seen_at = now`（不刷新 `updated_at`）。
     4. 有变更时 `audit.record(..., action=AuditAction.DEVICE_METADATA_CHANGED, actor_type=ActorType.DEVICE, actor_id=device.id, target_type=AuditTargetType.DEVICE, target_id=device.device_id[:64], detail=<json>)`：detail 先按 `{"deviceId", "changes", 可选 "simulated": true}` 以 `ensure_ascii=False, separators=(",", ":")` 序列化；若长度 > 500（`audit_log.detail` 列上限），改用 `{"deviceId", "changed": [变更字段名...], 可选 "simulated": true, "truncated": true}`，保证落库 detail 是合法 JSON 且 ≤ 500 字符（`audit.describe()` 不用于此 action）。
     5. 返回 `HeartbeatResult(server_time=to_iso(now), next_heartbeat_seconds=settings.HEARTBEAT_INTERVAL_SECONDS, last_seen_at=to_iso(now), metadata_changed=bool(changes))`。
   - `simulate_heartbeat(db, device_pk, payload, *, actor, session_factory, ip)`：查设备（无 → 404/`1004`）；`status != ACTIVE` → 400/`1006` `MSG_DEVICE_NOT_HEARTBEATABLE`；调用 `heartbeat(..., simulated=True)`。
4. **响应 `online`**：`device_item()` 增 `online=is_online(row.last_seen_at)`；`portal_me()` 同理。
5. **列表过滤**：`list_devices(..., online: bool | None = None)`：
   - 条件：`cutoff = clock.now() - timedelta(seconds=TTL)`；`online is True` → `Device.last_seen_at.is_not(None) & (Device.last_seen_at >= cutoff)`；`online is False` → `or_(Device.last_seen_at.is_(None), Device.last_seen_at < cutoff)`；与 keyword / groupId / status 的既有条件 AND 组合；count 与 list 同条件。
6. **路由**：
   - `POST /api/device/v1/heartbeat`：`payload: HeartbeatRequest | None = None`（缺省与 `{}` 等价），`device: Device = Depends(get_current_device)`。
   - `GET /api/devices` 增 `online: Annotated[bool | None, Query()] = None`。
   - `POST /api/devices/{id}/simulate-heartbeat`：`Depends(_perm_put)`（复用 `PUT /api/devices`），`payload: HeartbeatRequest | None = None`。
7. **审计**：`AuditAction.DEVICE_METADATA_CHANGED` 追加在 002 段之后；`AuditTargetType.DEVICE` 复用；`audit.record` 独立会话不变。
8. **测试时钟**：沿用既有 `monkeypatch` 冻结 `clock.now()` 的方式（与 002 AC-06 同法），禁止真实 sleep。

## 2. 后端文件改动清单

| 文件 | 改动 |
|---|---|
| `app/core/config.py` | 新增 2 个配置 + `model_validator`（TTL ≥ interval）；`Settings` 字段注释标明 003 |
| `.env.example` | 追加 `HEARTBEAT_INTERVAL_SECONDS=60`、`HEARTBEAT_ONLINE_TTL_SECONDS=90` 及「TTL 必须 ≥ interval」说明 |
| `app/models/enums.py` | `AuditAction` 新增 `DEVICE_METADATA_CHANGED`（全量 33） |
| `app/core/exceptions.py` | 新增 `MSG_DEVICE_NOT_HEARTBEATABLE = "设备已禁用或退役，无法模拟心跳"` |
| `app/modules/device/presence.py`（新） | `is_online()` 唯一派生入口 |
| `app/modules/device/schemas.py` | 新增 `HeartbeatRequest`（4 个可选字段，复用 002 校验约束：`api_level ge=20 le=40`、`SPL_PATTERN`、长度）；新增 `HeartbeatResult`；`DeviceItem` / `DevicePortalMeResponse` 增 `online: bool` |
| `app/modules/device/service.py` | `heartbeat()`、`simulate_heartbeat()`；`device_item()` / `portal_me()` 增 `online`；`list_devices()` 增 `online` 过滤 |
| `app/modules/device/api/device_portal.py` | 新增 `POST /api/device/v1/heartbeat` |
| `app/modules/device/api/devices.py` | `list_devices` 增 `online` 查询参数；新增 `POST /api/devices/{id}/simulate-heartbeat` |
| `tests/test_003_heartbeat.py`（新） | 设备端心跳：AC-01~AC-10、AC-17~AC-24（含审计 detail、冻结时钟、负向鉴权与 422） |
| `tests/test_003_presence.py`（新） | 在线派生与配置：AC-11~AC-16、AC-25~AC-30（列表 online 字段/筛选/组合/非法值/无缓存） |
| `tests/test_003_simulate_permissions.py`（新） | 模拟心跳与权限：AC-31~AC-35；权限目录仍 25；OpenAPI 33/41；AuditAction 33 |
| `tests/test_001_audit_seed.py` | `len(list(AuditAction)) == 32` → `33`（唯一允许的 001 数值改动） |
| `tests/test_002_*.py` | 仅当白名单断言精确比对 `DeviceItem` 键集合时补 `online`（不弱化任何既有断言） |
| `scripts/e2e_001_smoke.py` | **不改**（权限仍 25、审计触发仍 19；跑 100/100 作为回归） |
| `alembic/` | **不改**（无新迁移） |

新增测试函数命名：`test_acNN_<slug>`（NN = 003 规格 AC 编号），文件内用注释标 `# AC-NN`。

## 3. 前端文件改动清单

| 文件 | 改动 |
|---|---|
| `src/shared/types/index.ts` | `DeviceItem` 增 `online: boolean`；新增 `HeartbeatResult { serverTime; nextHeartbeatSeconds; lastSeenAt; metadataChanged }`、`SimulateHeartbeatPayload { androidVersion?; apiLevel?; rom?; securityPatchLevel? }` |
| `src/modules/device/api/devices.ts` | `listDevices` 查询参数增 `online?: boolean`（仅 `true/false` 时拼接）；新增 `simulateHeartbeat(id: number, payload?: SimulateHeartbeatPayload)` → `POST /api/devices/${id}/simulate-heartbeat`（`payload ?? {}`） |
| `src/modules/device/views/DevicesView.vue` | ① 筛选区新增在线状态下拉（`onlineFilter: "" | "true" | "false"`），变化时 `page=1` 并查询；② 表格新增「在线状态」列（`el-tag` 绿「在线」/灰「离线」）与「最后心跳」列（`lastSeenAt`，空显示「—」）；③ 行操作新增「模拟心跳」（`v-if="canPutDevice"`，复用现有权限判断方式），点击调 `simulateHeartbeat(row.id)` → 成功 `ElMessage`（`metadataChanged` 为 true 时提示含「元数据已更新」）→ 调 `loadData({ silent: true })`；失败 `toErrorMessage` 原样 toast；④ 15 秒轮询：`const DEVICE_REFRESH_INTERVAL_MS = 15_000`，`onMounted` 起 `setInterval`，`onBeforeUnmount`/`onDeactivated` 清除；轮询调 `loadData({ silent: true })`（不置全屏 loading、不清空表格、复用 in-flight 守卫防叠发、保留当前筛选与页码） |
| `src/modules/device/components/*` | 不改（模拟心跳不弹表单） |

约束：只用 Element Plus 既有组件（`el-tag`、`el-select`、`el-option`、`el-button`），不新增依赖；无 `any` / `@ts-ignore`；所有请求走 `src/shared/http.ts`。

## 4. 验证设计（QA 独立验收）

- 后端门禁：`pytest`（122 + 003 新增）、`ruff check .`；`alembic upgrade head` 仍止于 `0002`；`openapi()` 断言 33 路径 / 41 操作；`all_keys()` 25；`len(AuditAction)` 33。
- 001 回归：`scripts/e2e_001_smoke.py --spawn` 100/100（脚本不改）。
- 002 回归：既有 002 测试全绿 + 浏览器抽测（设备列表/分组/令牌）。
- 冻结时钟验证：AC-12/13（TTL 边界与翻转）、AC-30（列表派生）用 `monkeypatch` 替换 `clock.now`。
- 真实浏览器（仓库外临时库 + uvicorn + vite + headless Edge CDP）：AC-36~AC-42——离线→模拟心跳→在线、在线/离线筛选、15 秒静默刷新（观察 Network 只发 GET 无全屏遮罩）、无权限角色不显示按钮且接口 403、001/012/002 菜单回归。
- 存储/审计核对：`device` 表列集合无 `online`；连续 3 次心跳 `audit_log` 增量 0；带元数据变更心跳后 `audit_log` 增 1 条 `DEVICE_METADATA_CHANGED` 且 detail 无令牌/哈希。

## 5. AC 覆盖矩阵

| AC | 覆盖方式 | 责任 |
|---|---|---|
| AC-01~AC-10 | `test_003_heartbeat.py`（`test_ac01_*` ~ `test_ac10_*`） | 后端 |
| AC-11~AC-16 | `test_003_presence.py`（`test_ac11_*` ~ `test_ac16_*`，冻结时钟 + 配置实例化） | 后端 |
| AC-17~AC-24 | `test_003_heartbeat.py`（`test_ac17_*` ~ `test_ac24_*`，含审计 detail 核对） | 后端 |
| AC-25~AC-30 | `test_003_presence.py`（`test_ac25_*` ~ `test_ac30_*`） | 后端 |
| AC-31~AC-35 | `test_003_simulate_permissions.py`（`test_ac31_*` ~ `test_ac35_*`）+ 契约断言（25 权限 / 33 action / 33 路径 41 操作） | 后端 |
| AC-36~AC-42 | 前端门禁（type-check/build）+ 真实浏览器 CDP 实测 | UI + QA |
| AC-43 | QA 检查 `alembic/versions/` 仅 0001/0002、`upgrade head` 后 `device` 无 `online` 列 | QA |
| AC-44~AC-45 | QA 独立跑 pytest/ruff/OpenAPI/`e2e_001_smoke.py` | QA |
| AC-46 | QA 产出 `docs/verification/003-device-heartbeat.md`；lead 回填 backlog 与 README | QA + lead |

## 6. 实施顺序与分工

1. T01 lead：spec 冻结 + plan/tasks（本文件）。
2. T02 后端（android-backend-engineer）：按 §2 实现 + 测试，自验 `pytest`/`ruff` 全绿，回报改动与数字（**不 commit**）。
3. T03 前端（android-ui-engineer）：按 §3 实现，自验 `type-check`/`build` 0 错（**不 commit**）。
4. T04 lead：文档同步（backlog、README）。
5. T05 QA（android-qa-engineer）：独立验收 + 复验至放行，产出验证记录（**不 commit**）。
6. T06 lead：统一 commit + push `origin/main`。

后端与前端文件集不重叠，可并行；QA 依赖 T02~T04 完成。

## 7. 风险与回退

- 风险：`DeviceItem` 增字段导致 002 精确键集合断言失败 → 允许仅补 `online` 键，不改其它断言；若发现 002 行为变化，以「不传 online 时结果与 002 一致」为回归判据（AC-27）。
- 风险：`simulate-heartbeat` 路径与 `PATCH /api/devices/{id}` 等既有路由冲突 → 路径为 `POST /api/devices/{device_id}/simulate-heartbeat`，与 002 的 `POST /api/devices/{id}/disable|enable|retire` 同构，无冲突。
- 风险：轮询与用户操作并发 → in-flight 守卫 + 静默刷新；组件卸载清定时器，浏览器实测 Network 确认离开页面后无请求。
- 回退：本 feature 无迁移、无新表，回退只需还原代码与配置项，数据无影响。
