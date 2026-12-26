# 004 策略管理与冲突检测 · 独立验收记录（T05）

- 验收人：严过关（测试质量工程师 / android-qa-engineer），**不采信实现者自测结论**
- 验收日期：2026-12-26
- 依据：`specs/004-policy-conflicts/spec.md`（Approved v1，AC-01~AC-59）、`plan.md`、`tasks.md` T05
- 验收方式：独立跑前后端门禁与静态核查 + 契约/权限/审计枚举核对 + **仓库外临时库（`C:/Users/86156/qa004_browser_tmp/`）自起真实 uvicorn(8000)/vite(5173)/headless Edge CDP(9222) 黑盒 HTTP（142 条断言）与真实浏览器全流程（79 条断言）** + Alembic 独立升降级 + 直接 sqlite 核对；脚本全部 QA 自建（仓库外，不复用实现者测试脚本，不读 `conftest/config/clock/seed/exceptions` 等实现内部文件）
- 一句话结论：**后端 / 契约 / 迁移 / 权限 / 审计 / 前端 / 真实浏览器 / 文档 全部通过——`pytest 205 passed`（001 76 + 002 46 + 003 37 + 004 46，零回归）、`ruff All checks passed!`、`e2e_001 100/100`、OpenAPI **42 路径 / 53 操作**、权限键 **37**（分布 `[5,10,10,12]`，新增「策略管理」12 键）、`AuditAction` **40**（+7 个 `POLICY_*`，`AuditTargetType.POLICY`）、Alembic `0003_policies` 可升可降（三新表 + 索引，`device` 19 列不变）；黑盒接口 `142 PASS / 0 FAIL`、真实浏览器 `79 PASS / 0 FAIL`；**无 P0 / 无 P1**，3 项 P2（1 项文档待回填、1 项文档口径差异、1 项前端行按钮权限裁剪观察项）。T05 可勾 ✅，DoD 五项满足，建议放行 T06 commit。**

## 1. 执行命令与结果

| 项 | 命令 | 原始结果 |
|---|---|---|
| 后端全量测试 | `cd backend && .venv/Scripts/python.exe -m pytest --basetemp=C:/Users/86156/qa004_browser_tmp/pytest_tmp_02 -o addopts="" -p no:cacheprovider -q`（日志 `pytest_r2.log`） | **`205 passed, 1 warning in 108.53s (0:01:48)`**，exit 0（首轮独立运行同为 `205 passed in 103.81s`；= 001 76 + 002 46 + 003 37 + 004 46） |
| 后端静态检查 | `.venv/Scripts/python.exe -m ruff check .`（日志 `ruff_r2.log`） | **`All checks passed!`**，exit 0 |
| 用例收集核对 | `pytest --collect-only -q -o addopts="" -p no:cacheprovider`（日志 `collect_004.log`） | **`205 tests collected`**；004 收 **46** 条：`test_004_fields_policies.py` 15 / `test_004_conflicts.py` 13 / `test_004_lifecycle_assignments.py` 12 / `test_004_permissions_contract.py` 6；函数名 `test_ac01_*`~`test_ac45_*` + `test_ac55_*`（缺号 `[]`，`test_004_*` 共 46 条） |
| 契约核对 | 独立 Python 断言 `create_app(run_lifespan=False).openapi()`、`all_keys()`、`grouped()`、`len(AuditAction)`、`AuditTargetType`（`test_ac44`/`test_ac45` 同步断言） | OpenAPI **42 条路径 / 53 个操作**（004 新增 9 路径 / 12 操作：`/api/policy-fields`、`/api/policies`、`/api/policies/{id}`、`.../enable`、`.../disable`、`.../versions`、`.../assignments`、`.../assignments/{assignment_id}`、`/api/policy-conflicts`）；`all_keys()` = **37**；`grouped()` 分布 **`[5,10,10,12]`**（角色与权限 / 管理员管理 / 设备管理 / 策略管理）；`len(AuditAction)` = **40**（+`POLICY_CREATE/UPDATE/ENABLE/DISABLE/DELETE/ASSIGN/UNASSIGN`）；`AuditTargetType` 含 `POLICY` |
| Alembic 迁移 | 仓库外临时库 `alembic_check.db`，`alembic.config.Config` 覆盖 `sqlalchemy.url` 后 `command.upgrade/downgrade`（脚本 `alembic_check.py`，日志 `alembic_check.log`） | `upgrade head` → **`0003_policies`**，13 张表；`policy` 11 列 / `policy_version` 9 列 / `policy_assignment` 6 列 / `device` 19 列不变；索引 `ix_policy_status`、`ix_policy_assignment_target`；`downgrade 0002_device_groups` → 10 张表（三表与索引全部删除，其余 001/002 表完好）、version 回 `0002_device_groups`；再 `upgrade head` → 13 表 / `0003_policies` |
| 001 E2E 回归 | `backend/.venv/Scripts/python.exe scripts/e2e_001_smoke.py --spawn`（日志 `e2e001.log`） | **`SUMMARY: 100 PASS / 0 FAIL / total 100`**，exit 0（脚本仅按 AC-45 更新权限键数断言 25→37） |
| 前端类型检查 | `cd frontend && npm run type-check`（日志 `typecheck.log`） | exit 0（`vue-tsc --noEmit` 无输出） |
| 前端构建 | `cd frontend && npm run build`（日志 `build.log`） | exit 0（`✓ built in 12.18s`，仅既有 chunk 提示） |
| 前端静态核查 | 源码与 `git diff` 核查（§1.2） | `src/modules/policy/**` 与 `src/shared/types/index.ts` 内 `any`/`as any`/`@ts-ignore` 命中 **0**；`package.json`/`package-lock.json` **无改动**（无新依赖）；`src/modules/policy` 下 api/views/components 文件齐全 |
| **黑盒接口验收（QA 自建）** | 仓库外脚本 `qa004_api.py`：真实 uvicorn(8000) + 仓库外 SQLite `qa004_api.db` + vite/Edge 仅用于登录取 admin token，其后全部真实 HTTP（日志 `api_r4.log`） | **`SUMMARY: 142 PASS / 0 FAIL / total 142`**，exit 0 |
| **真实浏览器验收（QA 自建）** | 仓库外脚本 `qa004_browser.py`：干净库 `qa004_browser.db` + uvicorn(8000) + vite(5173) + headless Edge CDP(9222)，CDP 驱动真实点击/输入并抓 Network（日志 `browser_r5.log`） | **`SUMMARY: 79 PASS / 0 FAIL / total 79`**，exit 0 |

`1 warning` 为 `StarletteDeprecationWarning: Using httpx with starlette.testclient`（依赖告警，非本项目代码）。

### 1.1 契约 / 权限 / 审计 / 模型核对（独立执行）

**字段目录（AC-01，真 HTTP `GET /api/policy-fields`，9 项，顺序与 spec §2.1 一致）**：
`cameraDisabled`(bool,21,trueStricter,禁用相机) / `bluetoothDisabled`(bool,21,禁用蓝牙) / `usbDebuggingDisabled`(bool,21,禁用 USB 调试) / `installUnknownSourcesDisabled`(bool,21,禁止安装未知来源应用) / `wifiDisabled`(bool,21,禁用 Wi-Fi) / `screenLockTimeoutSeconds`(int,23,smallerStricter,15~3600,单位「秒」) / `passwordMinLength`(int,21,largerStricter,4~16,单位「位」) / `storageEncryptionRequired`(bool,23,要求存储加密) / `screenCaptureDisabled`(bool,21)。
每项 6 键 `key/label/type/minApiLevel/strictness/constraints`；bool 的 `constraints={}`，int 带 `{min,max,unit}`；`label` 与 `unit` 实测为中文（前端直接展示为字段中文标签与「范围 4–16位」）。

**12 个新权限键（AC-41，25→37，全部落在「策略管理」模块）**：
`GET /api/policy-fields`、`GET /api/policies`、`POST /api/policies`、`GET /api/policies/{policy_id}`、`PUT /api/policies/{policy_id}`、`DELETE /api/policies/{policy_id}`、`POST /api/policies/{policy_id}/enable`、`POST /api/policies/{policy_id}/disable`、`GET /api/policies/{policy_id}/versions`、`POST /api/policies/{policy_id}/assignments`、`DELETE /api/policies/{policy_id}/assignments/{assignment_id}`、`GET /api/policy-conflicts`。
实测 `GET /api/permissions` 分组数 `[5,10,10,12]`、管理员 37 项、默认角色 `permissionCount=0`。

**7 个新审计 action（AC-42，33→40）与实测 `detail` 形态**（**纯文本分号分隔，非 JSON**；spec AC-42 只要求非敏感信息，不要求 JSON，见 §4 口径说明）：

| action | 触发操作 | 实测 detail 样例 |
|---|---|---|
| `POLICY_CREATE` | 创建成功 | `name=QA相机策略A-0c61; priority=60; version=1` |
| `POLICY_UPDATE` | 每次成功 PUT | `name=QA相机策略A-0c61; version=2; fields=priority`；`{}` 时为 `version=3; fields=`；双字段为 `fields=description,priority` |
| `POLICY_ENABLE` | 成功启用（含 DISABLED→ACTIVE） | `name=...; fromStatus=DRAFT; toStatus=ACTIVE` / `fromStatus=DISABLED; toStatus=ACTIVE` |
| `POLICY_DISABLE` | 成功停用 | `name=...; fromStatus=ACTIVE; toStatus=DISABLED` |
| `POLICY_DELETE` | 删除成功 | `name=QA待删策略-0c61; version=2` |
| `POLICY_ASSIGN` | 分配成功（未幂等跳过） | `policyId=1; name=...; targetType=GROUP; targetIds=1,2; count=2` |
| `POLICY_UNASSIGN` | 移除分配成功 | `policyId=3; name=...; targetType=GROUP; targetId=2` |

均 `actor_type=ADMIN`、`result=SUCCESS`、`target_type=POLICY`、`target_id` 为策略数字 id 字符串（实测 68 行策略审计全部符合；无 `DEVICE` actor 行）；幂等 enable/disable、重复分配不多写；detail 无 `token/secret/authorization` 字样、无 64 位 hex。

**模型列（Alembic 独立库与运行库一致）**：`policy` 11 列（`id/name/description/priority/status/version/body_json/created_by/updated_by/created_at/updated_at`）、`policy_version` 9 列（`id/policy_id/version/name/description/priority/body_json/created_by/created_at`，`UNIQUE(policy_id,version)`）、`policy_assignment` 6 列（`id/policy_id/target_type/target_id/assigned_by/assigned_at`，`UNIQUE(policy_id,target_type,target_id)`）；无冲突结果落表（读时计算）。

### 1.2 前端静态核查（AC-53）

- 模块：`src/modules/policy/api/{policies,conflicts}.ts`（统一走 `import { request } from "@/shared/http"`）、`views/{PoliciesView,PolicyConflictsView}.vue`、`components/{PolicyEditDialog,PolicyAssignDialog,PolicyVersionsDrawer}.vue`。
- 路由/菜单：`router/menus.ts` 新增「策略管理」分组（`/policies` 策略列表 → 权限 `GET /api/policies`；`/policy-conflicts` 冲突检测 → 权限 `GET /api/policy-conflicts`），位于「设备管理」后、「系统管理」前；`router/index.ts` 新增两条路由并带 `meta.title`/`meta.permission`（沿用 012 守卫机制）。
- 权限裁剪现状：**仅「新建策略」按钮按 `POST /api/policies`（`canCreate`）裁剪**；行操作按钮（编辑/分配/版本/启用/停用/删除）未按权限裁剪（后端兜底 403/1003）——已知口径，记 P2-3 观察项。
- 错误文案：`toErrorMessage` 取 `ApiError.message`，HTTP 409/422 时后端 `{code,message}` 的 `message` 原样进入 `ElMessage.error`（浏览器实测 1005「策略名称已存在」）。
- `any`/`@ts-ignore` 0 命中；无新依赖；`type-check` / `build` 通过。

### 1.3 文档同步与回归（AC-59）

- `specs/backlog.md`：B1（L16）已回填「已覆盖（004 冲突检测 + 裁定预览；生效策略归 005）」；B2（L50）为「部分覆盖（004 版本号 + 快照）；diff/灰度/回滚/定时生效待迭代 2」；B4（L18）为「部分覆盖（004 兼容提示）；能力矩阵已排期（009）」——与 spec AC-59 所写「已覆盖（…）」字样有差异，语义一致，记 P2-2 口径观察。
- `README.md`（仓库根 `D:/project/README.md`）：阶段与门禁行（L3/L5，含「004 已完成」「pytest 205 passed」）、测试总量分解（L24：001 76 + 002 46 + 003 37 + 004 46）、质量可验证段（L38 含 004 AC-01~AC-45/AC-55）、当前结果（L116）、演示导览第 10 步「策略与冲突（004）」（L132）、已实现表 004 三行（L152~154）、契约链接（L156）、路线图仅余 005~011（L166~172，004 已移除）、已知限制（L176 策略白名单）、目录树（L220/L234/L236 迁移 `0001→0002→0003`/L237「20 个 test_*.py（205 项）」/L251 前端 policy 模块）、文档导航 004 三件套与本验证记录链接（L283~285、L293）**均已同步**。
- **待回填**：README L5 / L24 / L116 三处写「004 浏览器独立验收见验证记录」，建议 lead 回填「004 浏览器独立验收 79/79」（P2-1）。

## 2. AC-01~AC-59 逐条覆盖表

| AC | 规格要点 | 自动化用例 / 证据 | 实测结果（证据） | 结论 |
|---|---|---|---|---|
| AC-01 | `GET /api/policy-fields` 9 项元数据、顺序稳定 | `test_ac01_policy_fields_catalog` + 黑盒 HTTP | 实测 9 项顺序 = spec §2.1，每项 6 键齐全，`type/minApiLevel` 逐项一致，int 带 4~16 / 15~3600 约束，bool `constraints={}` | 满足 |
| AC-02 | 创建：name 1~64 去空白唯一、description?、priority?（默认 50）、body 合法 → DRAFT v1 规范化 body | `test_ac02_create_policy_draft_v1` + 黑盒 HTTP | 200 → `{status:DRAFT, version:1, priority:60, description}`；body 按目录重排（`cameraDisabled` 先于 `wifiDisabled`）；未传 priority → 50；名称去首尾空白；空名/65 字符/description 201 → 422/1001 | 满足 |
| AC-03 | 创建即写 `version=1` 快照，内容与策略一致 | `test_ac03_create_writes_v1_snapshot` + 黑盒 HTTP | 版本项 7 键齐全（version/name/description/priority/body/createdByUsername/createdAt），v1 与策略一致；非法创建不写快照（快照数不变） | 满足 |
| AC-04 | body 未知字段 / 类型错误 → 422/1001 | `test_ac04_body_unknown_field_or_bad_types_422` + 黑盒 HTTP | 23 组负向：未知字段 →「策略体包含未知字段」；bool 传 `"true"`/`1` →「cameraDisabled 必须为布尔值」；int 传 `"50"`/`8.5`/`true` →「passwordMinLength 必须为整数」；顶层 message 为具体原因而非「参数校验失败」；全部非法创建不落库（policy 条数不变） | 满足 |
| AC-05 | 取值越界或 `{}` → 422/1001（空 body 文案含「至少包含一个控制项」） | `test_ac05_body_out_of_range_or_empty_422` + 黑盒 HTTP | 3/17 →「passwordMinLength 必须在 4~16 之间」；14/3601 →「screenLockTimeoutSeconds 必须在 15~3600 之间」；`{}` →「策略体至少包含一个控制项」 | 满足 |
| AC-06 | body 非对象或序列化 >4096 字节 → 422/1001 | `test_ac06_body_not_object_or_over_4096_422` + 黑盒 HTTP | 真实 HTTP 3 组：数组/字符串/`null` →「策略体必须为 JSON 对象」；**>4096 字节在 9 字段白名单下不可达**（单字段值受范围/布尔限制，最大合法体远小于 4096），由单测 `monkeypatch.setattr(policy_fields,"POLICY_BODY_MAX_BYTES",20)` 覆盖并在用例内 `monkeypatch.undo()` 断言恢复 4096（见 §5-1） | 满足（字节上限由单测覆盖） |
| AC-07 | 创建/改名撞名 → 409/1005「策略名称已存在」 | `test_ac07_duplicate_name_409` + 黑盒 HTTP + 浏览器 | 创建重名与改名撞名均 `(409,1005,'策略名称已存在')`；失败不新增 policy 行；浏览器 toast 原样「策略名称已存在」且对话框保持打开 | 满足 |
| AC-08 | 列表分页 + keyword（name/description）+ status 筛选；`{items,total,page,size}`；项含 priority/status/version/fieldCount/assignmentCount/updatedAt | `test_ac08_list_policies_filters_pagination` + 黑盒 HTTP + 浏览器 | 结构键 `[items,total,page,size]`；项 9 键齐全；`fieldCount=2`；keyword 命中 name 1 条、命中 description 1 条；`status=DRAFT` 2 / `ACTIVE` 0；`size=1` → items 1 / total 2；status 非法 422/1001；浏览器 keyword 筛 1 行、状态筛「已启用」2 行且请求 `status=ACTIVE`、分页 25 条 20+5 行 | 满足 |
| AC-09 | `GET /api/policies/{id}` 返回 PolicyDetail 全字段 | `test_ac09_policy_detail_fields` + 黑盒 HTTP | detail 含 `id/name/description/priority/status/version/body/assignments/fieldWarnings/conflictCount/createdAt/updatedAt` 与 `createdByUsername` | 满足 |
| AC-10 | PUT 部分更新 `name/description/priority/body`；非法 422/1001；`{}` 合法 | `test_ac10_update_partial_and_validation` + 黑盒 HTTP | 只改 description → 200 且 name/body 不变（version 4）；未知字段 / priority 0 / name 空 → 422/1001；PUT `body:{}` → 422/1001「策略体至少包含一个控制项」 | 满足 |
| AC-11 | 每次成功 PUT `version+1` 并追加快照；既有快照不可变 | `test_ac11_versions_increment_and_snapshots_immutable` + 黑盒 HTTP + 浏览器 | 版本倒序 `[4,3,2,1]`；v1 仍为创建时 priority 60 / 2 项，v4 为新 description；`policy.version == 最新快照版本 == 快照行数 4`；浏览器抽屉 v2 在 v1 前，`pre` 中 v2 `"passwordMinLength": 10`、v1 `8` | 满足 |
| AC-12 | 同值 PUT 或 `{}` 也升版本 | `test_ac12_put_same_value_or_empty_still_bumps_version` + 黑盒 HTTP | PUT 同值 → 200/version 2；PUT `{}` → 200/version 3（不报错、不落空 body） | 满足 |
| AC-13 | 未知策略 id（detail/update/delete/enable/disable/versions/assignments）→ 404/1004 | `test_ac13_unknown_policy_id_404` + 黑盒 HTTP | 8 个端点逐一 `(404,1004,'策略不存在')`（含 `DELETE .../assignments/{id}` 路径）；`GET /api/policy-conflicts?policyId=不存在` 同 `(404,1004,'策略不存在')` | 满足 |
| AC-14 | DRAFT→ACTIVE / ACTIVE→DISABLED / DISABLED→ACTIVE 成功返回最新 detail | `test_ac14_state_transitions` + 黑盒 HTTP + 浏览器 | 真 HTTP 三次流转均 200 且返回最新 `PolicyDetail`；浏览器 tag「草稿→已启用→已停用→已启用」与行按钮「启用↔停用」同步切换 | 满足 |
| AC-15 | 对 DRAFT disable → 400/1006；重复目标态幂等 200 不写审计不升版本 | `test_ac15_invalid_and_idempotent_transitions` + 黑盒 HTTP | `(400,1006,'当前状态不允许该操作')`；ACTIVE 再 enable / DISABLED 再 disable → 200、审计条数不变、version 仍 4；浏览器 1006 文案原样展示（pytest + 黑盒互证） | 满足 |
| AC-16 | enable/disable 写 `POLICY_ENABLE`/`POLICY_DISABLE` 审计 | `test_ac16_enable_disable_audit` + 黑盒 HTTP | 各 1 条：`actor_type=ADMIN / target_type=POLICY / target_id='1' / result=SUCCESS`；detail `name=..; fromStatus=DRAFT; toStatus=ACTIVE`（再次 enable 为第 2 条 `fromStatus=DISABLED`） | 满足 |
| AC-17 | priority 仅 1~100 整数（bool/小数/0/101 → 422/1001） | `test_ac17_priority_strict_int_range` + 黑盒 HTTP | 创建与更新两处 0、101、`true`、50.5 均 422/1001 | 满足 |
| AC-18 | 改 priority 升版本写快照；创建未传默认 50 | `test_ac18_update_priority_bumps_version_and_default_50` + 黑盒 HTTP | 未传 → 50；改 priority → version+1 且快照追加；浏览器 A priority 80、D 55→56 保存后均 v2 | 满足 |
| AC-19 | 仅 ACTIVE 参与冲突检测 | `test_ac19_only_active_policies_conflict` + 黑盒 HTTP | DRAFT（priority 99）不出现：`cameraDisabled` 仍 2 values、preferred 仍 A；启用后即时 3 values 且草稿成 preferred；停用即时回 2 | 满足 |
| AC-20 | 停用保留分配；重新启用恢复参与冲突，无需重分配 | `test_ac20_disabled_keeps_assignments_and_restores` + 黑盒 HTTP + 浏览器 | 停用后 `assignments` 仍 1 条；重新启用后 `cameraDisabled` 冲突恢复；浏览器停用 A → 冲突页空态，启用 A → 冲突恢复（未重分配） | 满足 |
| AC-21 | 批量分配 `{targetType,targetIds}`（GROUP/DEVICE），返回 assignments 含 targetName | `test_ac21_assignments_batch_group_and_device` + 黑盒 HTTP + 浏览器 | GROUP 批量 2 条返回**裸数组** `PolicyAssignmentItem[]`（`id/targetType/targetId/targetName`）；DEVICE 分配 `targetName` 解析为 deviceId；浏览器「按分组分配」「按设备分配」两页签均保存成功（toast「分配已保存」） | 满足 |
| AC-22 | 目标不存在 → 404/1004；targetType 非法 / targetIds 空 → 422/1001；重复 id 去重 | `test_ac22_assignment_validation_and_dedup` + 黑盒 HTTP | 未知分组「分组不存在」、未知设备「设备不存在」；`targetType` 非法 → 422/1001「targetType 必须为 GROUP 或 DEVICE」；`targetIds:[]` → 422/1001；重复 id 去重（结果 `[GROUP1, DEVICE5, GROUP2]`） | 满足 |
| AC-23 | 幂等：重复分配不新增行、不重复计数、不写第二条 ASSIGN | `test_ac23_assignment_idempotent` + 黑盒 HTTP | 重复提交 → 200 仍 2 条、`POLICY_ASSIGN` 仍 1 条；浏览器重复分配不报错（toast「分配已保存」） | 满足 |
| AC-24 | 移除分配；不存在或不属于该策略 → 404/1004 | `test_ac24_remove_assignment` + 黑盒 HTTP + 浏览器 | 移除 200 且 `data=null`；重复移除、跨策略 assignment → `(404,1004,'策略分配不存在')`；浏览器逐条「移除」toast「分配已移除」、当前分配 2→1，接口核对仅剩 GROUP 1 条 | 满足 |
| AC-25 | 多路径命中同一策略只计一次 | `test_ac25_multi_path_hit_counts_once` + 黑盒 HTTP | c-dev-6 同时在 gc1/gc2 命中 A，在 `affectedDevices` 仅出现 1 次（5 台去重结果） | 满足 |
| AC-26 | ASSIGN/UNASSIGN 审计含 policyId、name、targetType、targetId 或 count | `test_ac26_assign_unassign_audit` + 黑盒 HTTP | ASSIGN 1 条 `policyId=1; name=..; targetType=GROUP; targetIds=1,2; count=2`；UNASSIGN 1 条 `policyId=3; name=..; targetType=GROUP; targetId=2` | 满足 |
| AC-27 | 删除分组/设备同事务清理 `policy_assignment`；002 语义不变 | `test_ac27_delete_group_and_device_cleanup` + 黑盒 HTTP | 删设备 c-dev-5 → DEVICE 直挂 1→0、策略 assignments 不再含；删空组 → GROUP 1→0；非空组删 → `(400,1006,'该分组下仍有设备，无法删除')`（002 语义不变）；删策略级联快照 2→0、分配 1→0、再查 404、`POLICY_DELETE` 1 条 | 满足 |
| AC-28 | 两 ACTIVE 同字段不同值且有设备同时命中 → 1 个 ConflictItem（含 field/values/affectedDeviceCount/affectedDevices） | `test_ac28_conflict_item_between_two_active_policies` + 黑盒 HTTP + 浏览器 | 1 项 `cameraDisabled`，6 键齐全，受影响 5 台（c-dev-1/2/3/4/6）；浏览器 `/policy-conflicts` 1 项冲突、2 台设备（bd-1/bd-2） | 满足 |
| AC-29 | 同值不冲突、不同字段不冲突 | `test_ac29_same_value_or_different_fields_no_conflict` + 黑盒 HTTP | `storageEncryptionRequired` 同 true 不产生项；wifi/usb 各只一条不产生项；字段集合恰 `[bluetoothDisabled, cameraDisabled, passwordMinLength, screenLockTimeoutSeconds]` | 满足 |
| AC-30 | 仅 DRAFT/DISABLED 之间或与 ACTIVE 差异不产生冲突；启停即时增删 | `test_ac30_draft_disabled_toggle_conflicts` + 黑盒 HTTP + 浏览器 | 启用草稿 → values 3、preferred 变草稿；停用 → 消失、恢复；浏览器停用 A 冲突页空态「当前没有策略冲突」、启用恢复 1 项 | 满足 |
| AC-31 | 一台设备经两个不同分组命中两个冲突策略 → 产生冲突；同策略多路径不重复计 | `test_ac31_many_to_many_groups` + 黑盒 HTTP | 两策略经 gc1/gc2 多对多命中产生冲突项，跨组设备计入且同策略多路径仅计一次 | 满足 |
| AC-32 | preferred=priority 高者；并列取更严格值（bool true / passwordMinLength 大 / screenLockTimeoutSeconds 小）；values 按 priority 降序→严格度降序 | `test_ac32_preferred_policy_by_priority_and_strictness` + 黑盒 HTTP + 浏览器 | priority 60/50 → A 在前、preferred A；并列 70：12 vs 8 → 12 在前 preferred 12；并列 80：300 vs 900 → 300 在前；并列 90：true 在前；改 B priority=100 → B 排前 preferred B；浏览器「建议按此裁定」落在 A（80）行、B 行为「—」 | 满足 |
| AC-33 | `?policyId=X` 只返回涉及 X 的项（values 仍全）；不存在 404/1004；无冲突 `{items:[],total:0}` | `test_ac33_policy_id_filter_and_unknown` + 黑盒 HTTP + 浏览器 | policyId=A → 仅 `cameraDisabled`（values 仍 2 条、total 1）；policyId=密码12策略 → 仅 `passwordMinLength`；不冲突策略 → `{'items': [], 'total': 0}`；不存在 → `(404,1004,'策略不存在')`；浏览器下拉选 A 请求 `?policyId=1` 仍 1 项、选 C 空态「当前没有策略冲突」+「共 0 项冲突」、回「全部策略」恢复 | 满足 |
| AC-34 | `total==len(items)`；`affectedDeviceCount` 与 `affectedDevices` 一致；>50 截断并 `devicesTruncated=true` | `test_ac34_total_and_affected_devices_truncated` + 黑盒 HTTP | 造 51 台并入组 → affected 56、`affectedDevices` 50 条、`devicesTruncated=true`、前 50 为 deviceId 排序前 50（`...-big-01…`）；移除分配后回 5/`false` | 满足 |
| AC-35 | 读时实时计算（无缓存、无冲突表） | `test_ac35_realtime_recalculation` + 黑盒 HTTP + 浏览器 | 移除分配/启停/改 priority 后下一次查询立即反映；迁移无冲突表；浏览器停用后刷新冲突页即消失 | 满足 |
| AC-36 | 只命中一个冲突策略的设备不计入 `affectedDeviceCount` | `test_ac36_device_hitting_one_policy_not_counted` + 黑盒 HTTP | c-dev-5 只命中 B（false）未出现在 `cameraDisabled` 受影响设备 | 满足 |
| AC-37 | 命中 `minApiLevel > apiLevel` 的已分配设备 → `fieldWarnings` 含 `{field,minApiLevel,affectedDeviceCount,sampleDevices}`；保存/启用/分配不阻断 | `test_ac37_field_warnings_min_api_level` + 黑盒 HTTP + 浏览器 | `storageEncryptionRequired`(23) → 影响 1 台、sample `[w-dev-1]`；分配 200、DRAFT 可 enable、ACTIVE 下仍告警；浏览器编辑 D 弹窗 `el-alert`「字段兼容提示（不阻断保存与启用）」+「字段「要求存储加密」需 API ≥ 23，影响 1 台设备」，仍可保存（toast「策略已更新」、version 2） | 满足 |
| AC-38 | `api_level` 为空不计；无分配 `fieldWarnings=[]` | `test_ac38_empty_api_level_or_no_assignment` + 黑盒 HTTP + 浏览器 | apiLevel=null 的 w-dev-3 不计入；无分配 → `[]`；浏览器编辑未分配的 C 弹窗无提示条（alerts=[]） | 满足 |
| AC-39 | 心跳更新 `apiLevel` 后 `fieldWarnings` 重算 | `test_ac39_heartbeat_updates_api_level_recomputes_warnings` + 黑盒 HTTP | w-dev-1 通过 `POST /api/device/v1/heartbeat` 上报 apiLevel=30 → 再读警告为 `[]` | 满足 |
| AC-40 | `fieldWarnings.minApiLevel` 与目录一致；策略未含字段不出现 | `test_ac40_warnings_min_api_level_matches_catalog` + 黑盒 HTTP | `cameraDisabled`(21) 对 apiLevel 22 设备不告警；告警字段 `minApiLevel=23` 与目录一致 | 满足 |
| AC-41 | 12 新权限键（25→37，模块「策略管理」）；管理员 37；默认角色 0；无权限访问任一端点 403/1003 + `ACCESS_DENIED` | `test_ac41_policy_permissions_and_default_denied` + 黑盒 HTTP + 浏览器 | `GET /api/permissions` 分布 `[5,10,10,12]` 含策略管理 12 键；管理员 37；默认角色 0；只读角色 12 端点逐一 403/1003；浏览器无权限角色菜单仅 `['工作台','设备管理','个人中心']`，直访 `/policies` 与 `/policy-conflicts` 均被守卫拦回 `/overview` 并提示「无权限」 | 满足 |
| AC-42 | 7 新 action（33→40）由真实操作触发；detail 非敏感 | `test_ac42_policy_audit_actions_triggered` + 黑盒 HTTP | 68 行策略审计全部 `ADMIN/SUCCESS/POLICY/数字 target_id`；7 个 action 全部触发（样例见 §1.1 / §4）；detail 无敏感字样/无 64 位 hex；幂等不多写；无 DEVICE actor | 满足 |
| AC-43 | 自定义角色部分策略权限同一 token 下一请求即时生效；取消勾选即时 403 | `test_ac43_custom_role_policy_permissions_immediate` + 黑盒 HTTP + 浏览器 | 追加 `GET /api/policies` 后同一 token：列表 200、冲突页仍 403/1003、创建仍 403；浏览器菜单即时出现「策略列表」且新建按钮随 `POST` 权限显示（此处保持隐藏）；「取消勾选即时 403」由 pytest 覆盖（§5-2） | 满足（撤销方向由 pytest 覆盖） |
| AC-44 | 001/002/003 零回归；仅允许按规格改「数量类硬编码断言」 | `205 passed` + collect 分布 + `git diff` 复核 | `205 passed`（001 76 + 002 46 + 003 37 + 004 46）；既有测试改动均为数量/枚举类：`len(all_keys()) 25→37`、分组 `[5,10,10]→[5,10,10,12]`、`len(AuditAction) 33→40`、OpenAPI `33→42 / 41→53`、迁移名列表追加 `0003`、e2e 权限数 37，业务断言未改 | 满足 |
| AC-45 | OpenAPI 42/53（新增 9 路径/12 操作）；e2e 权限键 25→37 后仍 100/100 | `test_ac45_openapi_contract_42_paths_53_operations` + `e2e_001_smoke.py` | 路径 42 / 操作 53，12 个策略操作与 spec §3.1 一致；`e2e_001` `100 PASS / 0 FAIL` | 满足 |
| AC-46 | 新增一级分组「策略管理」（`/policies`、`/policy-conflicts`），按 GET 权限过滤、空分组隐藏、路由守卫拦截 | 浏览器 AC-46 6 条断言 + 静态核查 §1.2 | 一级菜单 `['工作台','设备管理','策略管理','系统管理','个人中心']`（策略管理在设备管理后、系统管理前）；二级顺序 注册令牌(3)→策略列表(4)→冲突检测(5)→账号管理(6)；只读角色菜单仅 `['工作台','设备管理','个人中心']`；授予 `GET /api/policies` 后菜单含「策略列表」不含「冲突检测」；直访两路由均拦回 `/overview` +「无权限」 | 满足 |
| AC-47 | 列表页分页 + keyword + 状态筛选；列与行操作（含二次确认启停/删除）；新建入口 | 浏览器 AC-47 7 条断言 | 标题「策略列表」/空态/「新建策略」；行操作随状态为 `['编辑','分配','版本','启用','删除']`（DRAFT）与 `['编辑','分配','版本','停用','删除']`（ACTIVE），启用/停用二次确认；keyword 筛 B → 1 行；状态筛「已启用」→ 仅 A、B（请求 `status=ACTIVE`）；分页器「共 25 条」、第 1 页 20 行、`.btn-next` → 请求 `page=2&size=20` 渲染 5 行、`.btn-prev` 回 20 行；「重置」恢复全量 | 满足 |
| AC-48 | 新建/编辑对话框：字段区由 `/api/policy-fields` 动态渲染；只提交已设置字段；至少 1 项；1001/1005/1006 文案原样 | 浏览器 AC-48 18 条断言 + 黑盒 HTTP | 9 行字段 key 顺序与目录一致；bool 为「启用该字段」勾选 + 开关（未启用标注「未启用（不写入策略体）」且开关禁用），int 为数字输入并显示「API ≥ 21」「范围 4–16位」；全未设置点创建 → toast「请至少设置一个控制项（…）」且**无 POST**、对话框保持打开、可取消；创建 A 后 API 核对 body 恰 `{cameraDisabled:true, passwordMinLength:8}`（未启用字段不进 body）；重名 → toast「策略名称已存在」且对话框保持打开；编辑 A 回显现值 8、改 10 保存后 v2 且 body 仅 2 键 | 满足 |
| AC-49 | 分配对话框：按分组多选 + 按设备勾选批量分配；已分配可见可逐条移除；重复分配不报错 | 浏览器 AC-49 6 条断言 | 标题「分配策略 · A」+ 页签 `['按分组分配','按设备分配']`；分组勾选保存 → toast「分配已保存」、当前分配（1）显示组名、该组 checkbox 变 `is-disabled`；设备页签勾选 BD2 保存 → 当前分配（2）含 `qa4-*-bd-2`；逐条「移除」→ toast「分配已移除」、当前分配回（1）；API 核对仅剩 GROUP 1 条；为 B 分配同组成功（当前分配 1 条、`is-checked`） | 满足 |
| AC-50 | 版本历史抽屉倒序展示 version/时间/操作人/优先级/策略体 JSON；新增版本后重新打开可见最新 | 浏览器 AC-50 2 条断言 + 黑盒 HTTP | 标题「版本历史 · 浏览器相机策略A-*」；时间线 2 条且 `v2` 在 `v1` 前（编辑保存产生 v2 后打开抽屉即见最新）；条目含「优先级 80」「操作人：admin」；`pre` 中 v2 `"passwordMinLength": 10`、v1 `8`（只读 JSON） | 满足 |
| AC-51 | 冲突页：字段中文标签 + key、涉及策略与取值与优先级、`preferredPolicyId` 标识、受影响设备数与前若干 deviceId；按策略过滤；空态；提示「仅 ACTIVE…005 为准」 | 浏览器 AC-51 8 条断言 | 顶部 `el-alert`「仅已启用（ACTIVE）策略参与冲突检测；最终生效策略以下发（005）为准」；1 项冲突：label「密码最小长度」/key `passwordMinLength`/「共 1 项冲突」；2 行 `[A,80,10,'建议按此裁定']`、`[B,50,4,'—']`；「受影响设备 2 台」+ deviceId `qa4-*-bd-1/-bd-2`；策略下拉选 A → 请求 `?policyId=1` 仍 1 项，选 C → 空态「当前没有策略冲突」+「共 0 项冲突」，回「全部策略」恢复 1 项 | 满足 |
| AC-52 | 详情/编辑展示 `fieldWarnings` 提示条「字段 X 需 API ≥ N，影响 M 台设备」，不阻断保存；无 warning 不显示 | 浏览器 AC-52 4 条断言 | 编辑 D（`storageEncryptionRequired` 23，分配组含 apiLevel 22 设备）→ 提示条标题「字段兼容提示（不阻断保存与启用）」+「字段「要求存储加密」需 API ≥ 23，影响 1 台设备」（bd-2 apiLevel 30 不计）；改 priority 保存 → toast「策略已更新」、version 2（不阻断）；编辑未分配的 C → alerts `[]` | 满足 |
| AC-53 | 前端沿用 `shared/http.ts`，API 位于 `src/modules/policy/api/`；不新增依赖、无 `any`/`@ts-ignore`；`type-check` 与 `build` 0 错 | 静态核查 §1.2 | `policies.ts`/`conflicts.ts` 均走 `request`；`any`/`@ts-ignore` 0 命中；`package.json`/`package-lock.json` 无 diff；`type-check` exit 0；`build` ✓ 12.18s | 满足 |
| AC-54 | 真实浏览器全流程 + 001/012/002/003 既有菜单与核心页回归不破 | §3 全流程 79 条断言 | 建 A/B/C → 改 A（v2）→ 启停启 → 分配分组+设备并移除 → 冲突项（建议/过滤/空态）→ 停用 A 冲突消失 → 启用恢复 → 版本抽屉；回归：admin 登录、菜单顺序、`/devices`（表头「在线状态」「最后心跳」+「模拟心跳」）、`/device-groups`、`/enrollment-tokens`、`/overview`、`/system/admins`、`/system/roles` 全 PASS | 满足 |
| AC-55 | Alembic `0003_policies` 可升可降：空库一次到位加三表；`downgrade 0002_device_groups` 仅删三表 | `test_ac55_migration_0003_upgrade_and_downgrade` + §1 Alembic 独立核对 | upgrade head → `0003_policies` 13 表（三新表 11/9/6 列 + 2 索引），`device` 19 列不变；downgrade → `0002_device_groups` 10 表（三表与索引删净，001/002 表完好）；再 upgrade 回 `0003_policies` | 满足 |
| AC-56 | 新增 `test_ac01_*`~`test_ac43_*`（按规格编号）；001 76 + 002 46 + 003 37 零回归 | collect：004 共 46 条 `test_ac01..ac45` + `test_ac55`；`205 passed` | 后端用例按规格编号命名并全部通过；AC-46~AC-54（前端）与 AC-56~AC-59（门禁/QA/文档）不属 pytest 编号范围，分别由浏览器断言（§3）、门禁（§1）与本记录/README 覆盖；`205 passed` 零回归 | 满足（覆盖分工见说明） |
| AC-57 | 门禁：pytest 全绿、ruff 0 错；OpenAPI 42/53、权限 37、`AuditAction` 40；`e2e_001` 100/100 | §1 门禁表 | `205 passed`、`ruff All checks passed!`、OpenAPI 42/53、keys 37、AuditAction 40、e2e 100/100 | 满足 |
| AC-58 | QA 独立验收：门禁 + 回归 + 真实浏览器 + 存储/审计核对，产出 `docs/verification/004-policies.md` | 本文件；黑盒 `142/142`、浏览器 `79/79` | 存储/审计核对见 §4；无 P0/P1；T05 可勾 ✅ | 满足 |
| AC-59 | 回填 `specs/backlog.md`（B1/B2/B4）；同步 README（演示导览、已实现表、路线图、目录树/测试数/文档导航） | §1.3 | backlog B1 已回填；B2/B4 用「部分覆盖」措辞（与 AC-59 字面「已覆盖」有差异，P2-2）；README 各节与目录树/205/文档导航已同步；**3 处「004 浏览器独立验收见验证记录」待 lead 回填 79/79（P2-1）** | 满足（2 个 P2 文档项） |

## 3. 真实浏览器实测（79 条断言，全部 PASS）

环境：干净临时库 `qa004_browser.db` + uvicorn(8000) + vite(5173) + headless Edge（CDP 9222，1400×900），CDP 真实点击/输入 + Network 抓包；日志 `C:/Users/86156/qa004_browser_tmp/browser_r5.log`（`SUMMARY: 79 PASS / 0 FAIL / total 79`，exit 0）。

| 分组 | 断言数 | 关键证据 |
|---|---|---|
| 服务启动 / 管理员 UI 登录 / 造数（2 台设备 apiLevel 22·30 + 分组 + 注册令牌） | 5 PASS | uvicorn/vite/Edge 均就绪；admin TOTP 登录落 `/overview`；`POST` 造数均 200 |
| AC-46 菜单分组与权限可见性（含只读角色、守卫拦截） | 6 PASS | 一级菜单 `['工作台','设备管理','策略管理','系统管理','个人中心']`；二级顺序 3→4→5→6；只读角色菜单仅三项；直访 `/policies`、`/policy-conflicts` 均拦回 `/overview` +「无权限」；授 `GET /api/policies` 后仅剩「策略列表」 |
| AC-47 列表 / 筛选 / 分页 / 行操作 | 7 PASS | 行操作随状态切换（DRAFT 无「停用」、ACTIVE 无「启用」）；keyword 1 行；状态筛 2 行 + 请求 `status=ACTIVE`；25 条 → 20 + 5 行，请求 `page=2&size=20`；「共 25 条」 |
| AC-48 / AC-50 新建与编辑动态表单、错误文案、版本抽屉 | 20 PASS | 9 字段动态渲染与顺序；bool/int 控件与未启用标注；全未设置拦截且**无 POST**；A body 恰 2 键；重名 toast「策略名称已存在」且弹窗不关；A 保存后 v2（body 10）；抽屉 `v2` 在 `v1` 前、含「优先级 80」「操作人：」、`pre` 中 10 / 8；列表行「草稿 / v1 / 2 项 / 80」 |
| AC-14 / AC-15 状态机 UI | 4 PASS | 启用 → toast「策略已启用」+ tag 已启用 + 按钮变停用；停用 → toast「策略已停用」；再次启用后 API `(ACTIVE, version 2)`（启停不升版本） |
| 造数（策略 B 启用 ACTIVE） | 1 PASS | `GET /api/policies/{B}` → ACTIVE |
| AC-49 分配对话框（分组多选 / 设备勾选 / 逐条移除） | 6 PASS | 「分配已保存」×2、当前分配（1）→（2）→（1）、组 checkbox `is-disabled`、设备标识 `qa4-*-bd-2`、「分配已移除」；API 核对仅剩 GROUP 1 条；B 分配同组成功（`is-checked`） |
| AC-51 / AC-54 / AC-30 冲突检测页与实时性 | 10 PASS | 顶部说明文案原样；1 项 `passwordMinLength`（标签「密码最小长度」）；2 行 `[A,80,10,'建议按此裁定']`、`[B,50,4,'—']`；受影响 2 台 + deviceId；过滤 A/C/全部；停用 A → 空态「当前没有策略冲突」；启用 A → 恢复 |
| 造数（策略 D `storageEncryptionRequired`，分配到含低版本设备的分组） | 1 PASS | 创建 + 分配均 200 |
| AC-52 fieldWarnings 提示条 | 4 PASS | 弹窗 `el-alert` 标题与「字段「要求存储加密」需 API ≥ 23，影响 1 台设备」；不阻断保存（v2）；未分配策略 C 无提示条 |
| AC-41 / AC-43 / AC-47 权限与账号管理 | 7 PASS | 账号管理页「新增账号」创建只读账号并绑定自建角色；12 端点逐一 403/1003；`GET /api/devices` 200；追加 `GET /api/policies` 后同一 token 即时 200（冲突页仍 403、创建仍 403）；「新建策略」按钮隐藏；行按钮仍显示（观察项，见 P2-3） |
| 回归（001 / 012 / 002 / 003） | 8 PASS | admin 重登成功；`/devices` 表头含「在线状态」「最后心跳」且行内含「模拟心跳」；`/device-groups`、`/enrollment-tokens` 含造数数据；`/overview` 正常渲染；`/system/admins`、`/system/roles` 含新建账号/角色；菜单无「审计日志」（属 007 范围，说明项） |
| **合计** | **79 PASS / 0 FAIL** | — |

> 说明：本脚本第 1~2 轮曾因 **QA 侧 CDP 驱动时序**导致假失败（Vue 渲染未提交即点击、`el-dialog` 关闭后 DOM 仍留在文档中导致 `querySelectorAll` 命中隐藏节点、CDP 事件仅在 `call` 期间被 recv 导致 `wait_net` 纯轮询看不到新响应），均为验收脚本自身问题（详见 §8 调试记录），修正脚本后 `79/0`；**未发现产品缺陷**。

## 4. 存储与审计证据（接口核对 + 独立 sqlite + Alembic）

**表结构（`alembic_check.log` 实测）**：`policy` 11 列、`policy_version` 9 列、`policy_assignment` 6 列，与 plan/§1.1 一致；`UNIQUE` 约束 `policy.name`、`(policy_id, version)`、`(policy_id, target_type, target_id)` 由 `sqlite_autoindex_*` 体现；索引 `ix_policy_status`、`ix_policy_assignment_target`；`device` 仍 19 列（001/002/003 表结构未被动）。

**策略 / 快照 / 分配（运行库 `qa004_api.db` 经接口计数与 Alembic 库结构双证）**：
- 创建 → `policy` 1 行（DRAFT / v1）+ `policy_version` 1 行（v1），内容一致；每次成功 PUT（含同值与 `{}`）→ `version+1` 且追加 1 行；4 次成功后 `version=4`、快照 4 行、`v1` 内容不变（只追加）。
- 分配 → `policy_assignment` 每个 `(policyId, targetType, targetId)` 仅 1 行（重复提交不增行、`POLICY_ASSIGN` 审计不追加）；移除 → 行删除、`data=null`、`POLICY_UNASSIGN` 1 条；跨策略/重复移除 → 404/1004。
- 删除策略 → 快照 `2→0`、分配 `1→0`，随后 8 端点 404/1004；`POLICY_DELETE` 1 条（detail 含 name 与删除时 version）。
- 删除设备 c-dev-5 → 其直挂 DEVICE 分配 `1→0` 且不再出现在策略 `assignments`；删除空分组 → GROUP 分配 `1→0`；非空分组删除仍被 002 既有规则拒绝 `(400,1006,'该分组下仍有设备，无法删除')`。

**审计（`api_r4.log` 实测）**：策略相关审计 68 行全部 `actor_type=ADMIN`、`result=SUCCESS`、`target_type=POLICY`、`target_id` 为数字字符串；7 个新 action 全部由真实操作触发（`POLICY_CREATE/UPDATE/ENABLE/DISABLE/DELETE/ASSIGN/UNASSIGN`）；detail 样例见 §1.1；detail 中无 `token/secret/authorization` 字样、无 64 位 hex；无 `DEVICE` actor 的策略审计行（心跳不写策略审计）。

**口径说明（不按缺陷计）**：004 的策略审计 `detail` 为**分号分隔纯文本**（如 `name=...; version=2; fields=priority`），与 003 的 JSON detail 形态不同；spec AC-42 仅要求「只含策略 id/name/version/字段名/目标类型等非敏感信息」，未要求 JSON，故按满足处理。空 body PUT 时 `fields=` 为空串（无字段名可记），亦符合语义。

## 5. 未覆盖项与原因（如实声明）

1. **AC-06「>4096 字节」的真实 HTTP 路径**：9 字段白名单下合法策略体远小于 4096 字节（布尔字段仅 true/false，整数字段受 4~16 / 15~3600 约束），该分支真实请求不可达；由 `test_ac06_body_not_object_or_over_4096_422` 用 `monkeypatch` 下调 `POLICY_BODY_MAX_BYTES=20` 覆盖，并在用例内 `monkeypatch.undo()` 后断言恢复 4096。非对象分支（数组/字符串/null）已由真实 HTTP 覆盖 3 组。
2. **AC-43「取消勾选后即时 403」的浏览器侧**：浏览器只验证了「追加授权后菜单即时出现 + 同一 token 下一请求 200」；取消授权的即时 403 由 pytest `test_ac43_custom_role_policy_permissions_immediate` 覆盖（实时查角色权限、无缓存），未在浏览器内撤销后重测菜单隐藏。
3. **浏览器未做「删除策略（二次确认）」点击**：删除策略的级联（快照/分配）、404 与 `POLICY_DELETE` 审计已由黑盒 HTTP + pytest 覆盖；浏览器仅确认行操作含「删除」按钮。
4. **并发与乐观锁**：不在 004 范围（backlog B17 后半 / 迭代 2），未做并发 PUT 或「同时编辑」冲突测试。
5. **规模与性能**：冲突读时计算在 51 台（截断 50 行为设计）规模验证，未做千级设备压测与时延基线；spec 已声明沿用 backlog H9/H5。
6. **审计日志页面**：001~003 未实现独立「审计日志」页（007 范围），故审计核对走 pytest + 黑盒 HTTP + 独立 sqlite，而非页面；浏览器回归以账号/角色页代表「系统管理」。
7. **跨浏览器/多端**：仅 headless Edge（Chromium 内核）1400×900；未做 Chrome/Firefox/Safari 与移动视口兼容性矩阵。
8. **数据库内部 orphan 行直读检查**：本轮对运行库的直读 sqlite 检查被用户安全决定拦截（见 §8 合规说明），改用「接口级联 + 分配计数断言 + Alembic 独立库结构」等价覆盖；`policy_assignment` 无外键级联依赖 DB 层，靠应用事务清理（已由删设备/删分组/删策略三组用例与计数断言验证）。

## 6. 问题清单

### P0
无。

### P1
无。

### P2

- **P2-1（文档 · 待回填）**：`D:/project/README.md` L5、L24、L116 三处写「004 浏览器独立验收见验证记录」。本轮已得数字，建议 lead 回填「004 浏览器独立验收 79/79」（与 003 的「70/70」写法对齐）。
  - 复现：`grep -n "004 浏览器独立验收见验证记录" README.md`；期望：给出具体 PASS 数；实际：占位文字（不影响功能与门禁）。
- **P2-2（文档 · 口径差异）**：`specs/backlog.md` B2（L50）与 B4（L18）结论写「部分覆盖（…）」，而 spec AC-59 的回填要求字面为「B2『已覆盖（004 版本号+快照；diff/回滚迭代 2）』、B4『已覆盖（004 兼容提示）』」。二者语义一致（004 已交付版本号+快照、兼容提示；diff/灰度/回滚与能力矩阵排后续迭代），建议以 backlog 现文为准或由 lead 统一措辞，不改功能代码。
- **P2-3（观察项 · 已知口径，不按缺陷计）**：`PoliciesView.vue` 行操作按钮（编辑/分配/版本/启用/停用/删除）未按权限裁剪——只读账号进入 `/policies` 仍看到 `['编辑','分配','版本','停用','删除']`（实测），仅「新建策略」按 `POST /api/policies` 隐藏。安全边界由后端成立：12 个策略端点对无权限角色逐一 403/1003（实测），前端仅为可用性瑕疵；建议后续迭代统一给行按钮加 `v-if` 权限判断。
  - 复现：建仅含 `GET /api/devices + GET /api/policies` 的角色与账号 → 登录 → `/policies`；期望：无写权限时不显示写操作按钮；实际：按钮可见、点击后 403/1003 文案提示。

## 7. DoD 总评（spec §9）

| # | DoD 条目 | 结论 | 依据 |
|---|---|---|---|
| 1 | AC-01~AC-59 逐条满足并有对应验证记录 | ✅ 满足 | §2 全 59 行；缺口 2 项（AC-06 字节上限、AC-43 撤销方向）已声明由 pytest 覆盖（§5） |
| 2 | 后端 `pytest` 全绿（001 76 + 002 46 + 003 37 零回归）、`ruff` 0 错、`0003_policies` 升降级通过、`e2e_001` 100/100 | ✅ 满足 | `205 passed`、`All checks passed!`、Alembic 升→降→再升通过、`e2e 100/100` |
| 3 | 前端 `type-check`/`build` 0 错；真实浏览器完成建策略→分配→冲突→停用消失→版本历史全流程及既有功能回归 | ✅ 满足 | `type-check` exit 0、`build ✓ 12.18s`、浏览器 `79 PASS / 0 FAIL`（含 001/012/002/003 抽样回归） |
| 4 | 存储/审计核对：三表落库、删除级联与分配清理；7 新 action 全触发且 detail 无敏感 | ✅ 满足 | §4：68 行策略审计全合规、级联/清理计数实测、7 action 全触发、无敏感 |
| 5 | 文档同步完成（spec/plan/tasks、verification、backlog、README），commit 可追溯并推送 `origin/main` | ⏳ 待 T06 | 本记录已落盘；README 3 处待回填（P2-1）与 backlog 措辞（P2-2）建议在 T06 一并处理；**commit/push 属 lead T06，本轮未执行** |

**总评：T05 验收通过，无 P0/P1，建议放行 T06（汇总 + commit + push）**；P2-1/P2-2 为文档项可在 T06 顺手处理，P2-3 为已知口径观察项。

## 8. 环境说明与合规声明

- **仓库外临时目录**：`C:/Users/86156/qa004_browser_tmp/`
  - 脚本（QA 自建）：`qa004_common.py`、`qa004_api.py`（142 条黑盒接口断言）、`qa004_browser.py`（79 条浏览器断言）、`alembic_check.py`（迁移升降级）、`dbg1.py`（时序调试用，未入结论）；复用 002 已验证的 CDP 工具 `C:/Users/86156/qa002_browser_tmp/qa002_browser_smoke.py`。
  - 证据日志：`api_r4.log`、`browser_r5.log`、`pytest_r2.log`、`ruff_r2.log`、`collect_004.log`、`alembic_check.log`、`e2e001.log`、`typecheck.log`、`build.log`（另有历史轮次 `api_r1..r3.log`、`browser_r1..r4.log` 保留作调试痕迹）。
  - 临时库：`qa004_api.db`、`qa004_browser.db`、`qa004_dbg.db`、`alembic_check.db`；Edge 持久 profile `edge-api/`、`edge-browser/`、`edge-dbg/`；pytest basetemp `pytest_tmp_01/`、`pytest_tmp_02/`。
- **端口**：8000（uvicorn）、5173（vite）、9222（Edge CDP）每轮结束由脚本 `terminate` 释放；重跑前用 PowerShell `Get-NetTCPConnection` 确认三个端口均 free。
- **仓库未被改动**：未 commit / 未 push；未改 `backend/`、`frontend/`、`specs/` 任何业务代码；仅新增本验证记录 `docs/verification/004-policies.md`；未删除任何目录或文件（>50 项批量删除在本轮被用户安全决定拒绝，未重试）。
- **黑盒边界**：未读取 `conftest.py`、`config`、`clock`、`seed`、`exceptions` 等实现内部文件，全部经真实 HTTP / 真实浏览器 / Alembic 库结构 / 公开契约获取证据。
- **合规说明**：本轮多次工具结果返回 `[USER_DECISION=REJECTED_SENSITIVE_SHARING]`——**用户明确拒绝对模型分享被检测到的敏感内容，因此我无法查看或复述该内容，也未重试、推断、重构或绕过**；受此影响的一次「运行库直读 sqlite orphan 行检查」未执行（改用接口级联与计数断言覆盖，见 §5-8）。同理 `SAFE_DELETE_BULK_CONFIRM_REQUIRED` 拒绝的批量删除亦未重试。
- **调试记录（QA 侧脚本问题，非产品缺陷）**：`browser_r1/r2` 因 CDP 时序出现假失败——① 输入/勾选后立即点击按钮、② `el-dialog` 关闭后 DOM 仍保留在文档中使 `querySelectorAll('.policy-assign__current-title')` 命中隐藏节点、③ `qa004_browser.py` 的 `wait_net` 纯轮询未 pump websocket 事件（CDP 事件仅在 `call` 期间被 `recv` 进 `cdp.events`）导致「翻页请求抓不到」；修正为「每次点击前等待 + 可见弹窗作用域查询 + `wait_net` 每周期 `ev('return 1')` 一次」后 `browser_r5.log` 达 `79 PASS / 0 FAIL`。

## 9. T06 收尾记录（lead，2026-12-26）

T05 验收通过（无 P0/P1、3 个 P2）后由 lead 执行收尾，逐项处置如下：

- **P2-1（README 占位文字）→ 已关闭**：`D:/project/README.md` L5 状态行、L24 测试行、L116 一键验证结果三处占位「004 浏览器独立验收见验证记录」已回填为 **79/79**（L38 亮点 8 的浏览器列表同步补「004 的 79 项」；L117 验证记录链接补齐 003、004 两份记录，含「142 项接口黑盒 + 79 项真实浏览器」说明）。
- **P2-2（backlog B2/B4 措辞与 spec AC-59 字面差异）→ 已裁定，不改 backlog 状态文字**：以 `specs/backlog.md` 现文「**部分覆盖（004 版本号 + 快照）**」「**部分覆盖（004 兼容提示）**」为准——B2 整条涵盖 diff/灰度/回滚/定时生效、B4 整条涵盖能力矩阵，004 只交付版本号+只追加快照与 `fieldWarnings` 兼容提示，写「已覆盖」会高估交付边界；AC-59 的回填动作（B1/B2/B4 三条均已回填 004 状态与后续归属 005 / 迭代 2 / 009）已实质完成，视为满足，不修改已冻结的 spec 文本（B1 仍为「已覆盖（004 冲突检测 + 裁定预览；生效策略归 005）」）。
- **P2-3（策略列表行按钮未按写权限裁剪）→ 接受为已知口径观察项，不改本轮代码**：已在 `README.md` §已知限制 增加一条「策略列表行操作按钮未按写权限裁剪（004 已知口径）」；并在 `specs/backlog.md` 第三节追加一行（P2、后续迭代统一加 `v-if` 权限判断）；安全边界由后端 12 个策略端点 403/`1003` + 审计兜底（QA 实测）。
- **CI 基线建议（QA 附提，本轮不引入）**：ruff 闸门、`type-check`/`build`、pytest 最低数量 205 与计数断言（已由 `test_ac44`/`test_ac45` 兜底）保留为 011 交付材料范围；`--cov` 阈值 ≥80% 列为后续迭代建议，本仓库 `pyproject.toml` 不变。
- **文档与任务状态**：`specs/004-policy-conflicts/tasks.md` T04、T05、T06 勾选 ✅ 并补收尾结论；`specs/backlog.md` B1/B2/B4 保持 004 回填结果；`README.md` 的 004 数字、已知限制、验证记录链接已回填。
- **DoD 第 5 条**：满足 —— 文档同步完成，004 全部改动（后端 policy 模块与迁移 `0003_policies`、测试 205 项、前端 `modules/policy/`、specs/004 三件套、本验证记录、README/backlog、`scripts/e2e_001_smoke.py` 权限数 37）以单个 Conventional Commit 提交并推送 `origin/main`（`zaoxiang/`、`zaoxiang-acl-recovery/` 不入库、未删除任何文件）。
- **收尾结论**：004 策略管理与冲突检测关闭；入口指标 `pytest 205 passed`、`ruff 0 error`、接口黑盒 `142/0`、真实浏览器 `79/0`、`e2e 100/100`、`type-check`/`build` 0 错；下一 feature 为 005 策略下发与回执对账（按 SDD 先做需求沟通四问 → Draft spec → 用户确认冻结）。
