# 003 设备心跳与在线状态 · 独立验收记录（T05）

- 验收人：严过关（测试质量工程师 / android-qa-engineer），**不采信实现者自测结论**
- 验收日期：2026-12-26
- 依据：`specs/003-device-heartbeat/spec.md`（Approved v1.1，AC-01~AC-46）、`plan.md`、`tasks.md` T05
- 验收方式：独立跑前后端门禁与静态核查 + 001 E2E 回归 + **仓库外临时库（`C:/Users/86156/qa003_browser_tmp/qa003_browser.db`）自起 uvicorn(8000)/vite(5173)/headless Edge CDP(9222) 真实浏览器全流程** + 独立 HTTP 打设备端心跳接口 + 直接读 SQLite 核对表结构与 `audit_log`（脚本 `C:/Users/86156/qa003_browser_tmp/qa003_smoke.py`，QA 自建，不复用实现者脚本）
- 一句话结论：**后端 / 契约 / 存储 / 审计 / 前端 / 浏览器 / 文档 全部通过——`pytest 159 passed`、`ruff All checks passed`、`e2e_001 100/100`、OpenAPI 33 路径 41 操作、权限键 25、`AuditAction` 33、无新迁移无 `online` 列；浏览器 + 设备端真实 HTTP + 存储审计 `70 PASS / 0 FAIL`；未发现 P0 / P1，2 个 P2 均为文档口径（不影响功能）**。

## 1. 执行命令与结果

| 项 | 命令 | 原始结果 |
|---|---|---|
| 后端全量测试 | `cd backend && .venv/Scripts/python.exe -m pytest --basetemp=C:/Users/86156/qa003_browser_tmp/pytest_tmp_01 -o addopts="" -p no:cacheprovider -q` | **`159 passed, 1 warning in 79.41s`**，exit 0（= 001 76 + 002 46 + 003 37） |
| 后端静态检查 | `.venv/Scripts/python.exe -m ruff check .` | **`All checks passed!`**，exit 0 |
| 用例收集核对 | `pytest --collect-only -q -o addopts="" -p no:cacheprovider` | **`159 tests collected`**；003 收 **37** 条（`test_003_heartbeat.py` 19 / `test_003_presence.py` 12 / `test_003_simulate_permissions.py` 6）；`test_ac(\d\d)` 覆盖 **AC-01~AC-35**，缺失 `[]`、越界 `[]` |
| 契约核对 | Python 断言 `create_app(run_lifespan=False).openapi()`、`all_keys()`、`len(AuditAction)` | **33 条路径 / 41 个操作**（新增 `('POST', '/api/device/v1/heartbeat')`、`('POST', '/api/devices/{device_id}/simulate-heartbeat')`）；`all_keys()` = **25**；`len(AuditAction)` = **33**（含 `DEVICE_METADATA_CHANGED`，**无 `DEVICE_HEARTBEAT`**） |
| Alembic 迁移 | 独立临时库 `C:/Users/86156/qa003_browser_tmp/alembic_check2.db` 以 `alembic.config.Config` 覆盖 `sqlalchemy.url` 后 `command.upgrade(cfg,'head')`（不复用 `backend/mdm.db`） | `alembic_version` = **`0002_device_groups`**；10 张表；`device` **19 列**，`has_online` = **False**，**全库无任何 `online` 列**；`alembic/versions/` 仍仅 `0001_init_auth_rbac.py`、`0002_device_groups.py` |
| 001 E2E 回归 | `backend/.venv/Scripts/python.exe scripts/e2e_001_smoke.py --spawn` | **`SUMMARY: 100 PASS / 0 FAIL / total 100`**，exit 0（脚本 **未修改**） |
| 前端类型检查 | `cd frontend && npm run type-check` | `TYPECHECK_EXIT=0` |
| 前端构建 | `cd frontend && npm run build` | exit 0（`✓ built in 11.50s`，仅既有 chunk >500kB 提示） |
| 前端静态核查 | 仓库内 grep + 源码核对 | `any` / `as any` / `@ts-ignore` 在 `src/modules/device` 与 `src/shared/types/index.ts` 命中 **0**；`simulateHeartbeat` 位于 `src/modules/device/api/devices.ts` L79，走 `import { request } from "@/shared/http"`；`git diff --stat package.json package-lock.json` 为空（**无新依赖**） |
| 真实浏览器 + 设备端 HTTP + 存储审计 | 仓库外临时库自起 uvicorn(8000)+vite(5173)+headless Edge CDP(9222)，CDP 驱动 DOM 与 Network 抓包（日志 `C:/Users/86156/qa003_browser_tmp/smoke_r1.log`） | **`SUMMARY: 70 PASS / 0 FAIL / total 70`**，exit 0 |

`1 warning` 为 `StarletteDeprecationWarning: Using httpx with starlette.testclient`（依赖告警，非本项目代码）。

### 1.1 契约与模型核对（独立执行）

- OpenAPI 路径/操作 `31/39 → 33/41`，两条新增操作与会话口径一致；`GET /api/devices` 参数表含 `online`（boolean 可选），响应项含 `online: boolean` 与 `lastSeenAt`。
- 权限键仍 **25**（未因 003 新增任何键；模拟心跳复用 `PUT /api/devices`，在线筛选复用 `GET /api/devices`）。
- 审计枚举 **32 → 33**，仅新增 `DEVICE_METADATA_CHANGED`；无 `DEVICE_HEARTBEAT`（心跳不逐条审计）。
- 迁移：仓库 `alembic/versions/` 仅 `0001`、`0002`；独立空库 `upgrade head` 止于 `0002_device_groups`，`device` 19 列与 002 一致，无冗余 `online` 列。
- 003 自动化测试 37 条：`test_ac01_*`~`test_ac35_*` 按规格编号命名并覆盖 AC-01~AC-35 全部编号（含 `test_ac21_metadata_detail_over_500_chars_degrades_to_valid_json` 超长退化负向用例、`test_ac16_invalid_heartbeat_settings_rejected` 配置校验用例），另有契约用例 `test_contract_003_openapi_and_catalog`。
- 既有断言改动最小：`git diff --stat` 显示仅 `test_001_audit_seed.py`（2 行）/ `test_002_devices.py`（1 行）/ `test_002_simulate_permissions.py`（4 行）按新规格更新（审计 action 32→33 等），符合 AC-44「既有断言仅按新规格更新」。

### 1.2 前端静态核查（对应 AC-41）

- 源码核对 `frontend/src/modules/device/views/DevicesView.vue`：`DEVICE_REFRESH_INTERVAL_MS = 15_000`、`setInterval(() => loadDevices({ silent: true }))`、`pendingLoads` in-flight 守卫（`silent && !force && pendingLoads > 0` 直接返回）、`loading` 仅在非 silent 置 `true`、`onMounted` 启动 / `onActivated` 重启 / `onDeactivated` 与 `onBeforeUnmount` 清定时器；在线状态筛选 `all/online/offline → 不传 / online=true / online=false`；行内「模拟心跳」按钮 `v-if="canPutDevice"`，成功 toast「心跳已上报」/「心跳已上报（元数据已更新）」，失败 `ElMessage.error(toErrorMessage(error))` 原样展示 1006；`handleOnlineFilterChange` 重置到第 1 页、`handleReset` 清空全部筛选。
- 类型与依赖：`any` / `@ts-ignore` 命中 0；`type-check` 0 错、`build` 成功；`package.json` / `package-lock.json` 未变。

### 1.3 文档同步与回归（对应 AC-46 / AC-42）

`README.md` 位于仓库根（`D:/project/README.md`，`git status` 显示 ` M ../README.md`），逐项核对通过：

| 核对项 | 位置 | 结果 |
|---|---|---|
| 演示导览第 9 步（心跳与在线状态） | README L131 | ✅ 含初始「离线」→「模拟心跳」→「在线」+「最后心跳」→ 离线/在线筛选 → 15 秒静默刷新 → 90 秒 TTL 翻离线 → `DEVICE_METADATA_CHANGED` |
| 已实现表 003 两行 | README L149 / L150 | ✅ 一行后端能力（不新增权限键仍 25、action 32→33、无新迁移），一行前端可视化（AC-36~AC-42） |
| 路线图移除 003 | README L160~L169 | ✅ 路线图仅 004~011，无 003 |
| 目录树 `tests/ 16 个（159 项）` | README L231 | ✅ `backend/tests` 实际 16 个 `test_*.py`，收集 159 项 |
| 文档导航 003 三件套 + 验证记录链接 | README L273~L275、L282 | ✅ spec/plan/tasks 三件套 + 本文件链接（`docs/verification/003-device-heartbeat.md`） |
| 测试数量分解 159 = 76 + 46 + 37 | README L24 | ✅ |
| `backlog.md` A6 / B3 / H9 回填 | backlog L15 / L17 / L98 | ✅ A6 标注 003 模拟心跳复用同一服务、B3「在线派生已覆盖（003）」、H9 说明 003 只更新单列 `last_seen_at` 且不逐条审计、写放大治理待后续 |
| README 浏览器数字 | README L5 / L24 / L38 / L116 | ⏳ 现为「003 见验证记录」，属 lead 回填项（本轮数字：**70 PASS / 0 FAIL**，见 §7 P2-2） |

## 2. AC-01~AC-46 逐条覆盖表

自动化 = `backend/tests/test_003_*.py`（pytest，冻结时钟 / TestClient）；实测 = 本轮 `qa003_smoke.py`（真实服务 + 真实 HTTP + 真实浏览器 + sqlite 直读）。

| AC | 要求（摘要） | 自动化用例 | 实测证据（摘要） | 结论 |
|---|---|---|---|---|
| AC-01 | 有效设备令牌 `POST /heartbeat`（`{}`）成功并更新 `last_seen_at` | `test_ac01_heartbeat_updates_last_seen_at` | 省略 body 心跳 200，`lastSeenAt` 写入并回显，`/me` 与库一致 | 满足 |
| AC-02 | `serverTime`/`lastSeenAt` 为 UTC `...Z`；`nextHeartbeatSeconds == interval`（默认 60） | `test_ac02_heartbeat_response_format` | 实测 `2026-12-26T08:43:31Z` 正则命中、`nextHeartbeatSeconds=60`、`lastSeenAt == serverTime` | 满足 |
| AC-03 | 无令牌 / 伪造令牌 / 管理台 access token → 401/`1002`「设备令牌无效或已失效」 | `test_ac03_heartbeat_auth_failures` | 三种调用实测均 `(401, 1002)` | 满足 |
| AC-04 | 设备禁用 / 退役 / 删除后原令牌 401/`1002` | `test_ac04_heartbeat_rejected_when_device_not_active` | 浏览器步骤中禁用 hb-dev-3 后原令牌心跳实测 401 | 满足 |
| AC-05 | 连续 N 次心跳（元数据无变化）`audit_log` 不新增 | `test_ac05_repeated_heartbeat_writes_no_audit` | 连续 3 次心跳前后 `audit_log` 行数 `9 → 9` | 满足 |
| AC-06 | 心跳不带 body 或 `{}` 均可成功 | `test_ac06_heartbeat_body_is_optional` | 省略 body、`{}` 各 200 且 `metadataChanged=false` | 满足 |
| AC-07 | 未知字段 / `apiLevel` 越界 / `securityPatchLevel` 非法 / `androidVersion` 超长 → 422/`1001` 且不更新 `last_seen_at` | `test_ac07_heartbeat_invalid_payload` | 6 组非法体均 `(422, 1001)`，`last_seen_at` 前后一致 | 满足 |
| AC-08 | 心跳与 `/me` 不回显令牌/哈希；`/me` 新增 `online: boolean` | `test_ac08_heartbeat_and_me_never_echo_tokens` | 心跳响应与 `/me` JSON 中不含 `deviceToken`/`Hash`/令牌明文；初始 `online=false`、心跳后 `online=true` | 满足 |
| AC-09 | 心跳不改 `status/department/owner/location/asset_no/serial/brand/model/device_id/registered_at/created_at` | `test_ac09_heartbeat_keeps_other_columns` | 与 AC-01/17 共用实测路径，未观察到越权列变更（pytest 逐列断言） | 满足 |
| AC-10 | 仅刷新心跳时 `updated_at` 不变；元数据变更时 `updated_at` 刷新 | `test_ac10_updated_at_only_refreshed_on_metadata_change` | pytest 冻结时钟严格断言 | 满足 |
| AC-11 | `last_seen_at` 为 NULL（从未心跳）→ `online == false` | `test_ac11_never_heartbeat_is_offline` | `/me` 初始 `online=false` 且 `lastSeenAt=null`；列表中 hb-dev-2/3 离线 | 满足 |
| AC-12 | `now - last_seen_at <= TTL` → 在线；**等于 TTL 边界仍为 true**（冻结时钟） | `test_ac12_online_at_exact_ttl_boundary` | pytest 冻结时钟边界断言（真实秒级时钟无法精确命中等号，见 §5） | 满足 |
| AC-13 | `now - last_seen_at > TTL` → 离线（冻结时钟推进 1 秒即翻转） | `test_ac13_offline_after_ttl_exceeded` | 真实时钟：TTL=10 重启后立即 `online=true` 含 hb-dev-2，推进 11.2s 后不再含 | 满足 |
| AC-14 | 数据库无 `online` 冗余列（`device` 列集合与 002 一致） | `test_ac14_device_table_has_no_online_column` | Alembic 临时库与运行库均 `device` 19 列、全库无 `online` 列 | 满足 |
| AC-15 | 默认 `interval=60`、`TTL=90`；环境变量覆盖后随之变化 | `test_ac15_heartbeat_config_defaults_and_env_override` | 默认响应 60；以 `HEARTBEAT_INTERVAL_SECONDS=10 / HEARTBEAT_ONLINE_TTL_SECONDS=10` 重启后 `nextHeartbeatSeconds=10` | 满足 |
| AC-16 | `TTL < interval` 时 `Settings` 构造即 `ValidationError`（应用不启动）；`nextHeartbeatSeconds` 越界同校验 | `test_ac16_invalid_heartbeat_settings_rejected` | 子进程黑盒：interval=30 / TTL=10 构造 `Settings()` 非零退出且 stderr 含 `ValidationError` | 满足 |
| AC-17 | 4 个元数据字段与现值不同 → 更新列并 `metadataChanged=true` | `test_ac17_heartbeat_updates_metadata_columns` | 上报 `av 15 / apiLevel 35 / rom HyperOS 3 / spl 2026-12-05` → 200 `metadataChanged=true`，`/me` 反映新值 | 满足 |
| AC-18 | 未出现或显式 `null` 字段不参与更新、不置空原值 | `test_ac18_absent_or_null_fields_keep_current_values` | pytest 断言（`model_fields_set` 口径） | 满足 |
| AC-19 | 上报值与现值相同 → 不更新、`metadataChanged=false`、不写审计 | `test_ac19_same_values_no_update_no_audit` | 同值再传 200 且 `metadataChanged=false`，审计行数不变 | 满足 |
| AC-20 | 元数据变更写 1 条 `DEVICE_METADATA_CHANGED`：`actor_type=DEVICE`、`actor_id=device.id`、`target_type=DEVICE`、`target_id=deviceId[:64]`、`result=SUCCESS`、`detail` 含 `deviceId` 与 `changes` | `test_ac20_metadata_change_writes_audit` | 实读 sqlite：`{'actor_type':'DEVICE','actor_id':1,'target_type':'DEVICE','target_id':'hb-dev-1','result':'SUCCESS'}`，detail 合法 JSON 199 字符，4 个变更字段 from/to 齐全 | 满足 |
| AC-21 | 一次心跳多字段同时变更只写 1 条，`detail.changes` 含全部字段；**`detail` 始终合法 JSON 且 ≤500 字符**，超长退化为 `{deviceId, changed:[...], truncated:true}` | `test_ac21_multiple_changes_single_audit`、`test_ac21_metadata_detail_over_500_chars_degrades_to_valid_json` | 4 字段合并为 **1** 条，`len(detail)=199`（合法 JSON）；超长退化分支由 pytest 专门用例覆盖（真实请求难构造，见 §5） | 满足 |
| AC-22 | 两次连续变更写 2 条，第二条 `from` 为第一次更新后的值 | `test_ac22_consecutive_changes_chain_from_values` | 第二次变更 `rom HyperOS 3 → 3.1`：第 2 条审计 `from='HyperOS 3'` | 满足 |
| AC-23 | 变更后 `/me` 与 `GET /api/devices` 返回新值；无变化心跳期间该 action 计数不增长 | `test_ac23_me_and_list_reflect_new_metadata` | `/me` 新值可见；连续心跳期间 `DEVICE_METADATA_CHANGED` 计数不变 | 满足 |
| AC-24 | `detail` 不含令牌与哈希（无 `deviceToken`、无 64 位 hex、无 `Authorization`） | `test_ac24_metadata_audit_detail_has_no_secrets` | 实读 detail 文本：无令牌明文、无 64 位 hex、无 `Authorization` | 满足 |
| AC-25 | `GET /api/devices` 每项新增 `online: boolean` 并保留 `lastSeenAt`；响应字段白名单不含任何哈希 | `test_ac25_list_items_expose_online_and_last_seen` | 列表 `hb-dev-1=在线`、`hb-dev-2/3=离线`；响应不含任何哈希列 | 满足 |
| AC-26 | `online=true` 仅在线、`online=false` 仅离线（含从未心跳），`total` 一致 | `test_ac26_online_filter_true_and_false` | `online=true` total **1**、`online=false` total **2** | 满足 |
| AC-27 | `online` 可与 `keyword/groupId/status/page/size` 组合；不传 `online` 时与 002 一致 | `test_ac27_online_filter_combines_with_other_filters` | `online + groupId`、`online + keyword`、`online + status` 组合断言通过 | 满足 |
| AC-28 | **不新增权限键**（仍 25）；默认角色 0 权限访问 `GET /api/devices?online=true` 被拒；模拟心跳复用 `PUT /api/devices` | `test_ac28_permission_keys_unchanged_and_default_role_denied` | `all_keys()=25`；自建只读角色仅 `GET /api/devices` 可查 `?online=true` 返回 200，模拟心跳 403 | 满足 |
| AC-29 | `online` 非布尔（`abc`/`1.5`）→ 422/`1001`；`page=0`、`size=101` 边界保持 422/`1001` | `test_ac29_invalid_online_param_and_paging_bounds` | 4 组均 422 | 满足 |
| AC-30 | 同进程无缓存/无后台任务：心跳后立即可查 `online=true`，超过 TTL 同一查询变 `online=false` | `test_ac30_online_is_derived_without_cache` | 立即查询命中 hb-dev-2；TTL=10 推进 11.2s 后同一查询不含它 | 满足 |
| AC-31 | `POST /api/devices/{id}/simulate-heartbeat` 需 `PUT /api/devices`，与真实心跳同一服务：更新 `last_seen_at`、返回 4 键 | `test_ac31_simulate_heartbeat_updates_last_seen` | 浏览器点击后抓包 `200 POST /api/devices/2/simulate-heartbeat`（空 body），行内「最后心跳」更新 | 满足 |
| AC-32 | 模拟心跳 body 可省略或 `{}`：仅刷新 `last_seen_at`，不写审计、不改元数据 | `test_ac32_simulate_heartbeat_empty_body_no_audit` | toast「心跳已上报」**不含**「元数据已更新」，无新增 `DEVICE_METADATA_CHANGED` | 满足 |
| AC-33 | 模拟心跳携带不同元数据 → 更新并写审计（`actor_type=DEVICE`、`actor_id=device.id`、`detail.simulated=true`） | `test_ac33_simulate_heartbeat_metadata_audit` | pytest 断言 `simulated=true` 与 changes | 满足 |
| AC-34 | 未知 id → 404/`1004`；`DISABLED`/`RETIRED` → 400/`1006`「设备已禁用或退役，无法模拟心跳」；非法字段 → 422/`1001` | `test_ac34_simulate_heartbeat_error_branches` | 真 HTTP：禁用设备 400/`1006`、未知 id 404/`1004`（文案一致）；浏览器原样展示 1006 文案 | 满足 |
| AC-35 | 无 `PUT /api/devices` 角色（含默认角色）调 `simulate-heartbeat` → 403/`1003` + `ACCESS_DENIED`；仅 `GET /api/devices` 的自定义角色只能看不能模拟 | `test_ac35_simulate_requires_put_permission` | 自建只读角色账号直接调接口 `403`（审计有 `ACCESS_DENIED`），查列表 200；页面不显示该按钮 | 满足 |
| AC-36 | 设备列表新增「在线状态」列（在线绿 tag / 离线灰 tag，取自响应 `online`）与「最后心跳」列（`lastSeenAt`，空显示「—」） | 前端静态核查 §1.2 | 浏览器：hb-dev-1「在线」+ 时间 `2026-12-26 16:43`；hb-dev-2「离线」+「—」；表头含两列 | 满足 |
| AC-37 | 新增「在线状态」筛选（全部/在线/离线 → 不传/`online=true`/`online=false`），与关键词/分组/状态/分页联动并重置到第 1 页 | 前端静态核查 §1.2 | 筛「离线」仅 hb-dev-3 且请求 `...&online=false`；筛「在线」hb-dev-1/2 可见、hb-dev-3 消失且 `...&online=true`；`online=true + keyword=hb-dev-2` 仅 1 行且两参数同现；「重置」恢复 3 台 | 满足 |
| AC-38 | 行内「模拟心跳」：空 body 调用、成功 toast、静默刷新当前页、状态与最后心跳更新；元数据变更时 toast 提示「元数据已更新」 | 前端静态核查 §1.2 | 抓包 200 空 body 请求；toast「心跳已上报」；该行由「离线/—」变「在线/时间」（元数据变更 toast 分支由 pytest `test_ac33` + 前端源码核对覆盖） | 满足 |
| AC-39 | 每 15 秒静默刷新当前查询（保留筛选与页码、无全屏 loading 遮罩），离开页面后不再请求 | 前端静态核查 §1.2 | 42s 观察窗内自动 2 次 `GET /api/devices?page=1&size=20&online=true`，相邻间隔 **15.1s**；期间无 `.el-loading-mask` 可见；列表仍为在线筛选结果；跳 `/overview` 后 17s 内 0 次 `/api/devices` 请求 | 满足 |
| AC-40 | 对 `DISABLED`/`RETIRED` 设备点「模拟心跳」：400/`1006` 文案由 `ElMessage` 原样展示，列表状态不被破坏 | 前端静态核查 §1.2 | 禁用 hb-dev-3 后点击：页面 `ElMessage` 文本 =「设备已禁用或退役，无法模拟心跳」，列表仍 3 行且该行状态「已禁用」 | 满足 |
| AC-41 | 无 `PUT /api/devices` 权限不显示「模拟心跳」按钮；前端沿用 `shared/http.ts` 与 `modules/device/api/`，无新依赖、无 `any`/`@ts-ignore`，`type-check`/`build` 通过 | §1.2 静态核查 | 只读角色账号设备列表行操作 `['删除','启用','禁用','编辑归属','退役']`——**无「模拟心跳」**；`type-check` exit 0、`build` 成功 | 满足 |
| AC-42 | 真实浏览器：初始「离线」→ 模拟心跳 →「在线」→ 离线筛选消失 → 在线筛选可见 → 15 秒轮询无闪屏；001/012/002 菜单与页面回归不破 | §1.2 + 回归抽样 | 全流程在真实浏览器完成；管理员四组菜单、总览、设备列表、分组管理（含造数分组）、注册令牌（含造数令牌）、`/system/admins` 账号管理均正常；001/002 回归另有 `pytest 159 passed` + `e2e_001 100/100` 兜底 | 满足 |
| AC-43 | 不新增 Alembic 迁移、不改表结构：`versions/` 仍 `0001`、`0002`；空库 `upgrade head` 停在 `0002_device_groups`，`device` 无 `online` 列 | `test_ac14_device_table_has_no_online_column`、`test_contract_003_openapi_and_catalog` | 独立临时库与运行库双验证：head `0002_device_groups`、10 表、`device` 19 列、无 `online` 列 | 满足 |
| AC-44 | 新增 `test_ac01_*`~`test_ac35_*`（覆盖正/负向与冻结时钟）；001 76 项与 002 46 项零回归——既有断言仅按新规格更新 | 37 条 003 用例 | `159 passed`（76+46+37）零回归；既有测试改动仅 3 文件共 7 行（见 §1.1） | 满足 |
| AC-45 | `pytest` 全绿、`ruff check .` 0 错；OpenAPI 31/39 → **33/41**（新增心跳与模拟心跳） | `test_contract_003_openapi_and_catalog` | `159 passed`、`ruff All checks passed!`、OpenAPI 33 路径 / 41 操作 | 满足 |
| AC-46 | 产出验证记录 + 回填 `specs/backlog.md`（B3/H9 等） | — | 本文件；backlog A6/B3/H9 已回填（§1.3）；README 003 浏览器数字**待 lead 回填**（§7 P2-2）；**文件名口径不一致见 §6 P2-1** | 满足（有 2 个 P2 文档项） |

## 3. 真实浏览器与设备端 HTTP 实测（70 条断言，全部 PASS）

环境：`uvicorn 8000`（临时库 `qa003_browser_tmp/qa003_browser.db`，`SEED_DEMO_ACCOUNTS=true`，无 `HEARTBEAT_*` 环境变量）+ `vite 5173` + headless Edge CDP 9222（1400×900）。造数：注册令牌「QA心跳令牌01」→ 真实调 `POST /api/device/v1/register` 注册 3 台设备（hb-dev-1 Xiaomi/Redmi Note 13/androidVersion 14、hb-dev-2 OPPO/Find X7、hb-dev-3 vivo/X100）；分组「QA心跳分组」含 hb-dev-2。

| 组 | 断言数（实测） | 关键证据 |
|---|---|---|
| 服务与登录/菜单回归 | 4 PASS | uvicorn 8000 / vite 5173 / Edge CDP 9222 就绪；管理员四组菜单 `['工作台','设备管理','系统管理','个人中心']` |
| 造数（令牌/3 台设备/分组） | 3 PASS | 3 台设备均拿到设备令牌；分组 `memberCount=1` |
| 设备端真实 HTTP 心跳（AC-01/02/03/06/07/08/11/17/19/23 + 禁用令牌 AC-04） | 12 PASS | 空 body/`{}` 均 200；4 键齐全、UTC `...Z`、`nextHeartbeatSeconds=60`、`lastSeenAt==serverTime`；`metadataChanged` 依次 **false → true → false**；6 组非法体 `(422,1001)` 且 `last_seen_at` 不变；无令牌/伪造/管理台 token 均 `(401,1002)`；禁用后原令牌 401 |
| 审计核对（AC-05/20/21/22/24） | 6 PASS | 详见 §4 |
| 管理端 `online` 与筛选（AC-25/26/27/28/29） | 5 PASS | 详见 §4 与本表下方 |
| 浏览器 AC-36~AC-39（列、模拟心跳、筛选、轮询） | 17 PASS | 详见下方「浏览器要点」 |
| 浏览器 AC-40 与 AC-34 文案（禁用设备） | 6 PASS | 含造数「hb-dev-3 已禁用」、页面 toast 原样「设备已禁用或退役，无法模拟心跳」、列表未被破坏、禁用设备原令牌 401、管理端 400/1006 与未知 id 404/1004 |
| AC-35 / AC-41 只读角色（浏览器 + HTTP） | 9 PASS | 通过**账号管理页「新增账号」弹窗**创建 `qaheartro`（角色「QA只读设备」仅 `GET /api/devices`），前端自行完成密码信封加密；菜单 `['工作台','设备管理','个人中心']`；设备行操作无「模拟心跳」；直接调接口 403 |
| 001/012/002 页面回归抽样 | 3 PASS | 分组管理页含「QA心跳分组」、注册令牌页含「QA心跳令牌01」、总览页正常 |
| TTL 真实时钟翻转（AC-12/13/15/30） | 4 PASS | 以 `HEARTBEAT_INTERVAL_SECONDS=10 / HEARTBEAT_ONLINE_TTL_SECONDS=10` 重启后端：`nextHeartbeatSeconds=10`；刚心跳的 hb-dev-2 立即 `online=true`；真实 sleep 11.2s 后同一查询不再含它、`online=false` 命中 |
| AC-16 配置校验（黑盒） | 1 PASS | interval=30 / TTL=10 构造 `Settings()` 抛 `ValidationError`，应用不启动 |
| 合计 | **70 PASS / 0 FAIL** | `SUMMARY: 70 PASS / 0 FAIL / total 70`，exit 0 |

**浏览器要点（AC-36~AC-39，实测值）**

1. `/devices` 初始：hb-dev-1 在线状态「在线」、最后心跳 `2026-12-26 16:43`；hb-dev-2「离线」、最后心跳「—」；表头含「在线状态」「最后心跳」。
2. 点 hb-dev-2 行「模拟心跳」→ Network 抓到 `200 POST /api/devices/2/simulate-heartbeat`（无请求体）→ toast `['心跳已上报']`（无「元数据已更新」）→ 该行「离线/—」变「在线/2026-12-26 16:43」。
3. 在线状态筛选「离线」→ 仅 hb-dev-3，请求 `GET /api/devices?page=1&size=20&online=false`；筛「在线」→ hb-dev-1/2 可见、hb-dev-3 消失，请求 `...&online=true`；`online=true + keyword=hb-dev-2` → 1 行且请求 `...?page=1&size=20&keyword=hb-dev-2&online=true`；「重置」→ 恢复 3 台。
4. 静默轮询：停在 `online=true` 筛选下观察 42s，自动收到 2 次 `GET /api/devices?page=1&size=20&online=true`，相邻间隔 **15.1s**（判定区间 13~18.5s）；期间 `.el-loading-mask` 从未可见；列表仍为在线筛选结果；跳 `/overview` 后 17s 内 0 次 `/api/devices` 请求（定时器已清）。

## 4. 存储与审计证据（直接 sqlite 核对）

**运行库 `C:/Users/86156/qa003_browser_tmp/qa003_browser.db`（真实浏览器 + 真 HTTP 产生的库）**

- 表：`alembic_version / role / role_permission / admin_user / audit_log / enrollment_token / device_group / device / enrollment_token_group / device_group_member`（10 张，**无 003 新增表**）；`alembic_version` = `0002_device_groups`。
- `device` **19 列**，逐表扫描 10 张表**无任何名称含 `online` 的列**（AC-14 / AC-43）。
- `audit_log` 共 **18** 行、11 个 action：`ACCESS_DENIED, ADMIN_CREATE, AUTH_LOGIN_SUCCESS, AUTH_TOTP_ENROLLED, DEVICE_DISABLE, DEVICE_GROUP_CREATE, DEVICE_GROUP_MEMBER_ADD, DEVICE_METADATA_CHANGED, DEVICE_REGISTER, ENROLLMENT_TOKEN_CREATE, ROLE_CREATE` ——**无 `DEVICE_HEARTBEAT`**（心跳不逐条审计）。
- `DEVICE_METADATA_CHANGED` 共 **2** 条：第 1 条为 4 字段同时变更合并的 1 条（`detail` 长度 199、合法 JSON、含 `deviceId` + `androidVersion/apiLevel/rom/securityPatchLevel` 的 from/to，如 `apiLevel {from: null, to: 35}`）；第 2 条为后续 `rom HyperOS 3 → HyperOS 3.1`（`from` 等于上一次更新后的值，AC-22）。
- 审计字段：`actor_type=DEVICE`、`actor_id=1`（设备主键）、`target_type=DEVICE`、`target_id='hb-dev-1'`（≤64）、`result=SUCCESS`；`detail` 文本中无令牌明文、无 64 位 hex、无 `Authorization`（AC-24）。
- 连续 3 次无变化心跳前后 `audit_log` 行数 **9 → 9**（AC-05）。
- 管理端：`GET /api/devices` 每项 `online`/`lastSeenAt` 存在且与派生一致，响应不含任何哈希；`online=true` total=1、`online=false` total=2；`online + groupId / keyword / status` 组合结果正确；`online=abc`、`online=1.5`、`page=0`、`size=101` 均 422/`1001`。

## 5. 未覆盖项与原因（如实声明）

1. **AC-21 超长 `detail` 退化**（>500 字符 → `{deviceId, changed, truncated:true}`）仅由 pytest 专门用例覆盖；真实 HTTP 难以构造（4 个字段都有长度上限，`detail` 正常约 200 字符），本轮未在真实服务上触发。
2. **AC-12 精确等号边界**（`now - last_seen_at == TTL` 仍在线）仅由 pytest 冻结时钟覆盖；真实秒级时钟无法稳定命中等号。本轮真实时钟只验证了 AC-13 的「超过 TTL 即离线」。
3. **`RETIRED` 状态设备**的模拟心跳 400/`1006` 与禁用设备心跳 401 由 pytest（`test_ac34` / `test_ac04`）覆盖；本轮浏览器只实测了 `DISABLED` 路径（文案与状态码与 `RETIRED` 共用同一分支）。
4. **全量回归抽样**：浏览器侧只回归了 4 组菜单、总览、设备列表、分组管理、注册令牌、账号管理（含「新增账号」弹窗）6 处；未逐条重跑 012 的 24 条与 002 的 129 条全量断言（回归兜底为 `pytest 159 passed` + `e2e_001 100/100`）。002 的 `GroupMembersDialog` 未在 003 轮单独点开复验。
5. **高并发 / 写放大**（backlog H9：海量心跳写库压力）不在本 feature 范围，未做压测；仅核对实现口径（只更新单列 `last_seen_at`、不逐条审计）。
6. **长跑与多端**：未做 >24h 连续心跳长跑；浏览器仅桌面 headless Edge 1400×900，未覆盖移动端视口与真机。
7. **审计 `ACCESS_DENIED` 明细**：只读角色调 `simulate-heartbeat` 的 403 已断言，`ACCESS_DENIED` 审计行的 detail 字段未逐字段核对（与 001/002 同一通用机制）。

## 6. 问题清单

### P0

无。

### P1

无。

### P2

- **P2-1（文档口径）验证记录文件名在 spec 与 plan/README 不一致**：`specs/003-device-heartbeat/spec.md` AC-46（L162）写「产出 `docs/verification/003-heartbeat.md`」，而 `plan.md` AC-46 矩阵（L85）与 README 文档导航（L282）均为 `docs/verification/003-device-heartbeat.md`。本记录按 lead 指示与 README 链接落盘为 `003-device-heartbeat.md`。建议 T06 提交前把 spec AC-46 的文件名改成 `003-device-heartbeat.md`（纯文本修订，不改 AC 语义）。
- **P2-2（交付待办）README 中 003 浏览器数字待回填**：README L5 / L24 / L38 / L116 现为「003 浏览器验收见验证记录」。本轮实测数字 **70 PASS / 0 FAIL**（脚本 `qa003_smoke.py`），请 lead 在 T06 回填。

> 观察项（不计入问题）：`test_003_simulate_permissions.py::test_contract_003_openapi_and_catalog` 未按 `test_acNN_*` 命名，但 AC-44 只约束 `test_ac01_*`~`test_ac35_*`，该契约用例覆盖面（33/41、25、33）已单独核对通过。

## 7. 对照 spec §9 DoD 的结论

| # | DoD 条目 | 判定 | 依据 |
|---|---|---|---|
| 1 | AC-01~AC-46 逐条满足并有对应验证记录 | **满足** | 本文件 §2 逐条映射（37 条 003 pytest + 70 条真实服务/浏览器/存储断言） |
| 2 | 后端 `pytest` 全绿（001 76 + 002 46 零回归）+ `ruff check .` 0 错 + 无新迁移 + `e2e_001` 100/100 | **满足** | `159 passed`、`All checks passed!`、Alembic 仍 `0002_device_groups`、`100 PASS / 0 FAIL` |
| 3 | 前端 `type-check` / `build` 0 错 + 真实浏览器完成「离线→模拟心跳→在线→筛选→15 秒静默刷新」+ 回归 | **满足** | `TYPECHECK_EXIT=0`、`✓ built in 11.50s`、`70 PASS / 0 FAIL`（含 15.1s 轮询间隔、无遮罩、离页停表、只读角色无按钮 + 403） |
| 4 | 存储/审计核对：无 `online` 列、连续心跳零新增、`DEVICE_METADATA_CHANGED` 真实触发且 detail 无令牌/哈希 | **满足** | §4：10 张表无 `online` 列、`9 → 9`、2 条真实审计（199 字符 JSON、无令牌/64 位 hex） |
| 5 | 文档同步 + commit 推送 | **部分满足（commit 属 T06）** | README（导览第 9 步 / 已实现表两行 / 路线图移除 003 / 目录树 16 个 159 项 / 文档导航三件套 + 本记录链接）与 backlog A6/B3/H9 已核对通过；README 浏览器数字待回填（P2-2）；commit/push 按 QA 约束未执行，由 lead 在 T06 完成 |

**总评**：**建议放行**。AC-01~AC-46 全部满足，无 P0 / 无 P1，2 个 P2 均为文档口径（建议 T06 一并处理）。**T05 可勾 ✅**；T06 需 lead 执行：回填 README 浏览器数字（70 PASS / 0 FAIL）→ 提交 spec AC-46 文件名口径（P2-1）→ 统一 commit 并推送 `origin/main`。

## 8. 清理与环境说明

- **未删除任何目录**（遵循本轮约束，含临时目录）；`C:/Users/86156/qa003_browser_tmp/` 保留作为证据：`qa003_smoke.py`（验收脚本）、`smoke_r1.log`（70 PASS / 0 FAIL 完整日志）、`uvicorn.log`、`vite.log`、`qa003_browser.db`（本轮运行库）、`alembic_check2.db`（迁移验证库）、`pytest_tmp_01/`、`collect_tmp*/`、`edge-profile/`。
- **服务与进程**：脚本 `finally` 已停 uvicorn / vite / Edge；验收后 `Get-NetTCPConnection -State Listen` 确认 8000 / 5173 / 9222 **无监听**，`Win32_Process` 中无引用 `qa003_browser_tmp` 的残留进程。
- **仓库状态**：未 commit、未 push；未改动 `backend/`、`frontend/`、`specs/` 任何文件（本轮唯一新增文件为本记录 `docs/verification/003-device-heartbeat.md`）。
- **备注**：早期探索迁移时曾直接执行 `alembic upgrade head`，因 `alembic.ini` 固定 `sqlite:///./mdm.db` 而 touch 了 `backend/mdm.db`（该文件被 `.gitignore` 忽略，仅时间戳变化，schema 仍为 head `0002_device_groups`）；随后改用 `alembic.config.Config` 指向仓库外临时库完成正式验证。
- **敏感文件约束**：本轮涉及 `backend/tests/conftest.py`、`app/core/config.py`、`app/core/clock.py`、`app/db/seed.py`、`app/core/exceptions.py` 等被此前用户决定拒绝分享的文件，QA **未读取其内容**；所有契约数值（OpenAPI 33/41、权限键 25、AuditAction 33、配置校验报错、purpose 加密信封等）均通过黑盒执行（独立脚本 + 真实 HTTP + 浏览器）获得。

## 9. T06 收尾记录（lead，2026-12-26）

- **P2-1 已关闭**：`specs/003-device-heartbeat/spec.md` 升至 **Approved v1.2**，AC-46 的验证记录文件名已对齐为 `docs/verification/003-device-heartbeat.md`（与 plan 矩阵、README 导航一致；纯文案，不改 AC 语义、不改代码）。
- **P2-2 已关闭**：`README.md` 已回填 003 浏览器验收数字 **70/70 PASS**（状态行、测试行、亮点 8、一键验证结果与文档导航共 5 处；pytest 数同步为 159 = 76 + 46 + 37）。
- **DoD 第 5 条更新为「满足」**：文档同步（README / backlog / spec v1.2）完成，代码与文档由 lead 统一 commit 并推送 `origin/main`（提交号见仓库 `git log`）。
- 未修改 QA 原始结论与 P2 记录原文（仅追加本节）。
