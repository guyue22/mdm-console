# 002 设备注册与分组 · 独立验收记录（T07）

- 验收人：严过关（测试质量工程师 / android-qa-engineer），**不采信实现者自测结论**
- 验收日期：2026-12-26
- 依据：`specs/002-device-groups/spec.md`（Approved v1.1，AC-01~AC-54）、`plan.md`、`tasks.md` T07
- 验收方式：独立跑前后端门禁与静态核查 + 001 E2E 回归 + **仓库外临时库自起 uvicorn(8000)/vite(5173)/headless Edge CDP(9222) 真实浏览器全流程** + 独立 HTTP 打设备端接口 + 直接读 SQLite 文件二进制与 `audit_log` 核对（脚本 `C:/Users/86156/qa002_browser_tmp/qa002_browser_smoke.py`，QA 自建，不复用实现者脚本）
- 一句话结论：**后端 / 权限 / 存储 / 审计 / 文档 全部通过，浏览器实测 128 PASS / 0 FAIL；发现 1 个前端 P1 缺陷（AC-48「成员管理」弹窗首次打开空白，关闭再开才加载），无 P0，其余 AC 全部满足**。
- 复验状态（2026-12-26 15:31）：前端 P1-1 已修复，**修复后浏览器复验 129 PASS / 0 FAIL**，AC-01~AC-54 全部满足，**建议放行**；原始发现与首轮数字保留于 §1/§2/§6，复验证据见 §9。

## 1. 执行命令与结果

| 项 | 命令 | 原始结果 |
|---|---|---|
| 后端全量测试 | `cd backend && .venv/Scripts/python.exe -m pytest --basetemp=.qa002_pytest_tmp_02 -o addopts="" -p no:cacheprovider -q` | **`122 passed, 1 warning in 30.97s`**，exit 0（`.qa002_pytest_tmp_01` 首跑 33.84s 同为 122 passed） |
| 后端静态检查 | `.venv/Scripts/python.exe -m ruff check .` | **`All checks passed!`**，exit 0 |
| 用例收集核对 | `pytest --collect-only -q -o addopts="" -p no:cacheprovider` | `122 tests collected`；`test_ac*` 覆盖 **AC-01~AC-54 全 54 个编号**，缺失 `[]`、越界 `[]` |
| 契约核对 | Python 断言 `create_app(run_lifespan=False).openapi()`、`all_keys()`、`AuditAction` | **31 条路径 / 39 个操作**（001 的 21 + 设备端 2 + 管理端新增 16）；`all_keys()` = **25**；`len(AuditAction)` = **32** |
| Alembic 迁移 | 独立临时库 `upgrade head` / `downgrade base`（不改 001 表） | `upgrade head` 后 5 张 002 新表齐全、`device` 19 列含归属/资产/SPL 列；`downgrade base` 后仅剩 `alembic_version` |
| 001 E2E 回归 | `backend/.venv/Scripts/python.exe scripts/e2e_001_smoke.py --spawn` | **`SUMMARY: 100 PASS / 0 FAIL / total 100`**，exit 0（脚本 1 处硬编码权限数断言按 spec AC-40 由 15 改为 25，见 §7 P2-1） |
| 前端类型检查 | `cd frontend && npm run type-check` | exit 0（`vue-tsc --noEmit`） |
| 前端构建 | `cd frontend && npm run build` | exit 0（`✓ built in 7.01s`，仅既有 chunk >500kB 提示） |
| 前端静态核查 | 仓库内 grep | `any` / `@ts-ignore` 命中 **0**；`crypto.subtle` 6 处全部在 `src/shared/crypto.ts`；`console.*` 命中 **0**；`localStorage` 仅 `mdm_token` 一键（`TOKEN_STORAGE_KEY`）；注册令牌/设备令牌明文只在弹窗组件内临时持有 |
| 真实浏览器 + 设备端 API + 存储审计 | 仓库外临时库自起 uvicorn(8000)+vite(5173)+headless Edge CDP(9222)，CDP 驱动 DOM 与 Network 抓包 | **「P1-1 修复后复验」`SUMMARY: 129 PASS / 0 FAIL / total 129`**，exit 0（首轮未修复时 128 PASS / 0 FAIL，其中 1 条为 P1 缺陷记录；复验轮以 4 条 P1-1 复验断言替换该记录，见 §9） |

`1 warning` 为 `StarletteDeprecationWarning: Using httpx with starlette.testclient`（依赖告警，非本项目代码）。

### 1.1 后端契约与模型核对（独立执行）

```
openapi()['paths'] → 31 条路径 / 39 个操作
  = 001 既有 21 + 设备端 2（POST /api/device/v1/register、GET /api/device/v1/me）
  + 管理端 16：
      设备 6（GET /api/devices、PATCH /api/devices/{id}、DELETE /api/devices/{id}、
             POST /api/devices/{id}/disable|enable|retire）
      分组 6（GET/POST /api/device-groups、PUT/DELETE /api/device-groups/{id}、
             POST /api/device-groups/{id}/members、DELETE /api/device-groups/{id}/members/{device_id}）
      令牌 4（GET/POST /api/enrollment-tokens、POST /api/enrollment-tokens/{id}/revoke、
             POST /api/enrollment-tokens/{id}/simulate-register）
all_keys()          → 25（001 的 15 + 设备管理 10）
len(AuditAction)    → 32（001 的 19 + 002 的 13）
```

- 权限键 10 项新增核对（键为「方法 + 路径前缀」，与 001 同口径）：`GET /api/devices`、`PUT /api/devices`、`DELETE /api/devices`、`GET /api/device-groups`、`POST /api/device-groups`、`PUT /api/device-groups`、`DELETE /api/device-groups`、`GET /api/enrollment-tokens`、`POST /api/enrollment-tokens`、`PUT /api/enrollment-tokens`（`POST /api/device/v1/register`、`GET /api/device/v1/me` 设备端 2 操作**不在**权限目录内，符合 spec §4.9）。
- 13 个新审计 action：`ENROLLMENT_TOKEN_CREATE/REVOKE`、`DEVICE_REGISTER/UPDATE/DISABLE/ENABLE/RETIRE/DELETE`、`DEVICE_GROUP_CREATE/UPDATE/DELETE`、`DEVICE_GROUP_MEMBER_ADD/REMOVE` — 浏览器全流程后 **13/13 均由真实操作触发**（缺失 `[]`）。
- Alembic：5 张新表 `enrollment_token`、`device_group`、`device`、`enrollment_token_group`、`device_group_member`；`device` 表 19 列（含 `security_patch_level/department/owner/location/asset_no`）；001 表结构未被改动（`downgrade base` 仅剩 `alembic_version` 亦反证迁移自洽）。

### 1.2 前端静态核查（对应 AC-49）

- 新模块 API 均在 `src/modules/device/api/{devices,groups,tokens}.ts`，统一走 `src/shared/http.ts`；`package.json` 无新增依赖。
- `menus.ts` 四组：工作台(`/overview`)、**设备管理**(`/devices`、`/device-groups`、`/enrollment-tokens`，各自绑定 `GET /api/devices`、`GET /api/device-groups`、`GET /api/enrollment-tokens`)、系统管理、个人中心；`router/index.ts` 三条新路由均带 `meta.permission`。
- 设备令牌/注册令牌明文：仅存在于 `EnrollmentTokensView.vue`、`TokenCreateDialog.vue`、`SimulateRegisterDialog.vue` 的组件内临时变量（`createdToken` / `createdDeviceToken`），不写 store/localStorage/sessionStorage/URL/console。

### 1.3 文档同步与 001 回归（对应 AC-54 / AC-52）

- `specs/backlog.md`：A3/A4/A6/C1/C2/C4 已按 spec 要求标注为「已覆盖（002）/已预留/部分覆盖」。
- 根 `README.md`：已含 `/enrollment-tokens`、`/devices`、`/device-groups` 路由、目录树（`backend/app/modules/device`、`frontend/src/modules/device`）、文档导航与 `specs/002-device-groups` 引用。
- 001 回归：后端 122 项全绿（001 的 76 项用例零改动通过，仅新增 `test_001_qa_extra.py` 4 项已在 001 轮次交付）；`scripts/e2e_001_smoke.py` 100/0。

## 2. AC-01~AC-54 逐条覆盖表

> 证据列：`test_002_*.py::函数名` 为后端自动化用例（122 passed 中实跑）；`浏览器` 为本次真实 Edge CDP 实测断言（复验后 129 PASS）；`HTTP` 为脚本直连 8000 端口实测。

| AC | 独立证据 | 结果 |
|---|---|---|
| AC-01 | `test_002_tokens.py::test_ac01_create_enrollment_token_one_time_plaintext`；浏览器：创建弹窗明文仅一次返回（长度 43）、预绑分组下拉选择 | ✅ |
| AC-02 | `test_ac02_db_and_list_hide_plaintext_and_hash`；浏览器：列表无明文/哈希、DB 文件二进制搜不到任何明文注册令牌与设备令牌、令牌表仅 64 位 sha256 hex | ✅ |
| AC-03 | `test_ac03_token_list_derived_status`；浏览器：列表展示「有效」→「已用尽」派生状态、0/1→1/1、预绑分组 | ✅ |
| AC-04 | `test_ac04_revoke_token_idempotent`；HTTP：吊销 200/REVOKED、重复吊销幂等 200、吊销后注册 400/1006 | ✅ |
| AC-05 | `test_ac05_exhausted_token_rejected`；浏览器：模拟注册（maxUses=1）后列表状态「已用尽」 | ✅ |
| AC-06 | `test_ac06_expired_token_rejected`（冻结时钟，无真实 sleep） | ✅ |
| AC-07 | `test_ac07_token_name_unique`；HTTP：令牌重名 409/1005 | ✅ |
| AC-08 | `test_ac08_invalid_token_params`；HTTP：`expiresInMinutes` 0/10081、`maxUses` 101、未知 groupId 均 422/1001 | ✅ |
| AC-09 | `test_ac09_token_audit_actions_no_secrets`；审计核对：`ENROLLMENT_TOKEN_CREATE/REVOKE` 真实触发、detail 无明文/哈希 | ✅ |
| AC-10 | `test_ac10_enrollment_token_requires_permission`；浏览器：默认角色访问注册令牌接口 403/1003 | ✅ |
| AC-11 | `test_ac11_register_device_success`；HTTP：真实注册 200 返回 `deviceId/deviceToken/groupIds/status/registeredAt`；v1.1 重注册 `test_ac24_active_device_reregister_rotates_device_token` + 浏览器 ACTIVE 设备凭有效令牌重注册 200 换发（同 deviceId 不新增记录） | ✅ |
| AC-12 | `test_ac12_prebound_groups_written`；浏览器：预绑分组自动含该设备（成员数 1） | ✅ |
| AC-13 | `test_ac13_register_transaction_atomic`；浏览器：409 注册失败后令牌 `usedCount` 仍为 1（不消耗） | ✅ |
| AC-14 | `test_ac14_invalid_revoked_exhausted_expired_token`；HTTP：无效/吊销令牌均 400/1006「注册令牌无效或已过期」 | ✅ |
| AC-15 | `test_ac15_duplicate_device_id_rejected`；HTTP：禁用/退役设备重注册 409/1005「设备标识已存在」 | ✅ |
| AC-16 | `test_ac16_invalid_device_metadata`（deviceId 长度/字符集、apiLevel 越界、SPL 格式） | ✅ |
| AC-17 | `test_ac17_device_token_only_hash_stored`；浏览器：DB 无明文、设备表 64 位 sha256、退役后哈希已轮换（不等于签发过的两个令牌哈希） | ✅ |
| AC-18 | `test_ac18_device_me_endpoint`；HTTP：/me 200 返回主数据+groupIds；无令牌/伪造令牌/管理台 access token 均 401/1002 | ✅ |
| AC-19 | `test_ac19_disable_retire_revokes_device_token`；浏览器：禁用后旧令牌 401/1002、启用不恢复、重注册后旧 401 新 200 且保留分组归属 | ✅ |
| AC-20 | `test_ac20_device_register_audit`；审计核对：真实注册 `actor_type=DEVICE`、`actor_id=device.id`（INTEGER）、`target_id`≤64、detail 含完整 deviceId 且无敏感 | ✅ |
| AC-21 | `test_ac21_list_devices_filters`；HTTP：keyword（品牌/资产号）命中、`status=ACTIVE` 仅 2 台在网、`status=RETIRED` 仅退役设备、`groupId` 过滤 | ✅ |
| AC-22 | `test_ac22_device_response_whitelist`；HTTP：/me 与列表响应不含 `deviceTokenHash` 等敏感列 | ✅ |
| AC-23 | `test_ac23_patch_device_fields`；HTTP：PATCH 改 serial/department/owner/location/assetNo 成功；未知字段 422/1001（extra=forbid） | ✅ |
| AC-24 | `test_ac24_status_transitions` + `test_ac24_disabled_device_reregister_rejected`；浏览器：设备行禁用（二次确认）→「已禁用」、启用 → 状态回到 ACTIVE（UI 与 API 一致）、退役（二次确认）→「已退役」 | ✅ |
| AC-25 | `test_ac25_delete_device_clears_members`；浏览器：设备行删除（二次确认）→ 列表移除、分组成员数 2→1 | ✅ |
| AC-26 | `test_ac26_unknown_device_404`；HTTP：未知设备 id 404/1004 | ✅ |
| AC-27 | `test_ac27_device_audit_actions`；审计核对：`DEVICE_UPDATE/DISABLE/ENABLE/RETIRE/DELETE` 全部真实触发 | ✅ |
| AC-28 | `test_ac28_asset_columns_and_nullable_spl`；浏览器：归属/资产为空显示「—」不阻塞注册、设备列表展示研发部/张工/A-301/ASSET-0001 | ✅ |
| AC-29 | `test_ac29_group_crud`；浏览器：新建分组弹窗（入口/三字段/取消）、编辑分组弹窗（回填/保存/落库/成员数不变）、空分组删除；HTTP：PUT 更新说明+ruleJson、未知分组 404/1004 | ✅ |
| AC-30 | `test_ac30_group_name_unique_and_nonempty_delete`；浏览器：有成员分组删除 → `ElMessage` 原样「该分组下仍有设备，无法删除」且未被删除；HTTP：重名 409/1005 | ✅ |
| AC-31 | `test_ac31_many_to_many`；HTTP：批量加入成员 memberCount=2；浏览器：成员管理弹窗首开即加载（候选 2 台 / 组内 1 台）、加入 qa-member-a 保存后成员数 2 且含 qa-member-a/b | ✅（P1-1 修复后复验通过） |
| AC-32 | `test_ac32_add_members_idempotent`；HTTP：重复批量加入 `added=0`、memberCount 仍 2 | ✅ |
| AC-33 | `test_ac33_remove_member_and_404`；HTTP：移出 200、移出后 groupId 过滤同步减少、移出不存在成员 404/1004 | ✅ |
| AC-34 | `test_ac34_rule_json_validation`；HTTP：创建/更新非法 ruleJson 422/1001；浏览器：分组表显示「已配置（预留，当前不生效）」、保存 ruleJson 不自动归组 | ✅ |
| AC-35 | `test_ac35_devices_filter_by_group`；HTTP：`groupId` 过滤 2→1 台同步减少 | ✅ |
| AC-36 | `test_ac36_group_audit_actions`；审计核对：分组增删改与成员增删 5 个 action 全部真实触发（含浏览器编辑触发的 `DEVICE_GROUP_UPDATE`） | ✅ |
| AC-37 | `test_ac37_simulate_shares_register_service`；浏览器：模拟注册弹窗调用 `{id}/simulate-register` 成功、与真实注册同一响应结构 | ✅ |
| AC-38 | `test_ac38_generated_sim_device_id`；浏览器：未传 deviceId 自动生成 `SIM-<12 位大写十六进制>`（实测 `SIM-0490EEDF19B9`） | ✅ |
| AC-39 | `test_ac39_sim_device_token_only_hash`；浏览器：设备令牌仅结果弹窗返回一次、DB 仅哈希 | ✅ |
| AC-40 | `test_ac40_permission_catalog_25`；契约核对：`all_keys()` = 25 | ✅ |
| AC-41 | `test_ac41_admin_all_default_zero`；浏览器：默认角色仅见「工作台/个人中心」、访问 `/api/devices` 与注册令牌接口 403/1003 | ✅ |
| AC-42 | `test_ac42_role_permission_immediate_effect` | ✅ |
| AC-43 | 浏览器：管理员四组菜单 `['工作台','设备管理','系统管理','个人中心']`，`/overview` `/enrollment-tokens` `/devices` 展开/高亮/标题均正确；默认角色仅两组；`menus.ts` 配置驱动 | ✅ |
| AC-44 | 浏览器：默认角色直访 `/devices`、`/device-groups`、`/enrollment-tokens` 均提示「无权限」并回 `/overview` | ✅ |
| AC-45 | 浏览器：创建令牌弹窗明文仅一次（含复制按钮与「我已保存，关闭」）、列表无明文/哈希；刷新后不可再取 | ✅ |
| AC-46 | 浏览器：模拟注册入口在令牌页、设备令牌仅一次、结果弹窗含「前往设备列表」、设备列表可见新设备与字段 | ✅ |
| AC-47 | 浏览器：设备行禁用/启用/退役/删除均二次确认（主按钮「确定」）、编辑归属弹窗回填并保存落库、状态中文标签「启用/已禁用/已退役」；HTTP：keyword/status/groupId 筛选与分页参数 | ✅ |
| AC-48 | 浏览器：分组新建/编辑/删除弹窗、有成员 1006 文案原样展示；**「成员管理」弹窗首次打开即加载（发出全量 + 带 groupId 的 `GET /api/devices`、候选 2 台 / 成员 1 台回显）、保存成员落库、关闭重开再次加载** | ✅（P1-1 修复后复验通过） |
| AC-49 | 静态核查：`src/modules/device/api/` 三文件走 `shared/http.ts`、无新依赖、无 `any`/`@ts-ignore`、`crypto.subtle` 仅在 `shared/crypto.ts` | ✅ |
| AC-50 | 浏览器：四组菜单与权限守卫不破；`e2e_001_smoke.py` 100/0；后端 001 76 项零回归 | ✅ |
| AC-51 | `test_ac51_alembic_upgrade_and_downgrade`；独立临时库 upgrade/downgrade 实测 5 表升降、001 表未动 | ✅ |
| AC-52 | `pytest` 122 passed（`test_ac01_*`~`test_ac42_*` + `test_ac51_alembic_*` + `test_ac52_all_32_audit_actions_covered`）；001 零回归 | ✅ |
| AC-53 | `npm run type-check`/`build` exit 0；浏览器 1007 回归：不刷新 SPA 重启 uvicorn 轮换临时 RSA 密钥后提交改密 → 首次 400/1007 → 自动重取公钥重试 200（两次密文不同、请求体无明文密码） | ✅ |
| AC-54 | `specs/backlog.md` 与根 `README.md` 已同步核对；本记录 `docs/verification/002-device-groups.md` 产出 | ✅ |

## 3. 真实浏览器 / 设备端 HTTP 实测补充

- **管理员**：四组菜单 → `/enrollment-tokens` 创建注册令牌（预绑「QA预绑分组」）→ 明文弹窗仅一次 → 行内「模拟注册」→ 自动 `SIM-0490EEDF19B9`、设备令牌仅一次 → 前往 `/devices` → 设备行显示品牌/型号/Android/ROM/SPL/状态「启用」、空归属显示「—」→ `/device-groups` 预绑分组成员数 1。
- **设备端独立鉴权**：`POST /api/device/v1/register`（真实注册 qa-member-a/b、qa-delete-me）与 `GET /api/device/v1/me`（Bearer 设备令牌）全部通过；`/me` 无令牌/伪造/管理台 access token → 401/1002。
- **v1.1 重注册**：禁用（UI 二次确认）→ 旧令牌 401/1002 → 启用（UI）→ 状态回到 ACTIVE → 用有效注册令牌重注册 200 换发新令牌、旧 401 新 200 且保留 `groupIds=[1]`；禁用/退役设备重注册 409/1005 且不消耗令牌次数。
- **分组/成员**：新建弹窗、编辑弹窗（回填/保存/落库）、成员管理弹窗（加入 qa-member-a → 成员数 2）、删除有成员（1006 文案原样）/删除空分组；`ruleJson` 非法 422/1001、合法只存不解释。
- **设备行 UI**：编辑归属（回填 + 保存 → 列表「测试部」、API 落库）、退役（二次确认 →「已退役」）、删除（二次确认 → 行移除、分组成员 2→1）。
- **默认角色（0 权限）**：仅「工作台/个人中心」，直访三新路由提示「无权限」回 `/overview`，API 403/1003。
- **1007 回归**：见 AC-53。
- **脚本自建问题（非产品缺陷，已在脚本侧修正）**：① 持久化 Edge profile 残留上轮 `mdm_token` 导致 `/login` 被守卫重定向 `/overview`（登录前 `localStorage.clear()`）；② 点击「启用」后等待条件 `'启用'` 与按钮文案同形 → 误判已激活，与后续重注册竞态（改为「含 启用 且不含 已禁用」+ API 轮询 ACTIVE）；③ Element Plus 关闭动画期间旧 `.el-message-box` 仍在 DOM → 第二次确认点到了旧框（只认 `width>0` 的可见框，并等其消失）；④ `el-transfer` 的 `v-model` 只收右侧已加入项，勾选后需点「加入」（补点中间按钮）。

## 4. 存储与审计证据（直接读文件与 sqlite）

- `qa002_browser.db` 二进制搜 9 个明文令牌样本（注册令牌 token1~4、吊销令牌、设备令牌 1/2 与两台设备令牌）→ **0 命中**；3 个 sha256 样本（token1、token4、qa-member-a 设备令牌）→ **全部命中**，且令牌表/设备表 `token_hash`、`device_token_hash` 均为 64 位小写 hex。
- `audit_log`：002 新增 13 action 全部出现；001 的 `AUTH_LOGIN_SUCCESS`、`ACCESS_DENIED` 仍可触发；`DEVICE_REGISTER` 行实况：`('ADMIN',1,'SIM-0490EEDF19B9')`（模拟，管理员触发）、`('DEVICE',1,'SIM-0490EEDF19B9')`（重注册）、`('DEVICE',2,'qa-member-a')`、`('DEVICE',3,'qa-member-b')`、`('DEVICE',4,'qa-delete-me')` — 真实注册 `actor_type=DEVICE` 且 `actor_id`=设备整数主键；`target_id`≤64；管理端设备操作 `actor_type=ADMIN`。
- `detail` 全表扫描：不含任何明文注册令牌/设备令牌/哈希（`([], [])`）；模拟注册行 detail 带 `simulated=True`、重注册行带 `reEnrolled=True`。

## 5. 未覆盖项与原因

1. 浏览器未逐一点击的 UI 等价路径：注册令牌「吊销」按钮、成员管理弹窗内「右→左移出」、设备列表分页控件翻页 —— 对应后端/API 行为已分别用真实 HTTP 与自动化用例覆盖（AC-04/AC-33/AC-21）。
2. 兼容性：仅 headless Edge（Chromium，1280×900）实测，未覆盖 Firefox/Safari 与移动端窄屏。
3. 性能/内存基线：002 无性能 AC，未做并发注册压测与 SQLite WAL 多进程压力测试（`test_ac13` 已覆盖事务原子性）。
4. AC-06 过期只能用冻结时钟单测（spec 禁止真实 sleep），浏览器未制造真实过期。
5. 未做「同一 deviceId 并发注册」竞态压测（单进程串行路径已覆盖事务回滚）。

## 6. 问题清单

### P0
- 无。

### P1
- **P1-1（前端，AC-48）「成员管理」弹窗首次打开不加载数据（空白）**
  - 复现：`/device-groups` 在页面加载后首次点任一分组「成员管理」，弹窗标题正确但显示「候选设备 0/0 无数据」「组内成员 0/0 无数据」，无任何 `GET /api/devices` 请求（CDP Network 抓包证实）；点「取消」再点一次即正常加载并保存成员。
  - 根因：`DeviceGroupsView.vue` L266-271 `<GroupMembersDialog v-if="membersGroup" v-model="membersVisible" :group="membersGroup" />`，`handleMembers()` 同一 tick 内先 `membersGroup.value = row` 再 `membersVisible.value = true`；子组件首次挂载时 `visible` 已为 `true`，`watch(visible)` 不触发 → `loadData()` 不执行（`GroupMembersDialog.vue` L68-72）。关闭后重开（false→true）才会加载。
  - 影响：首次使用成员管理功能不可用（需关闭重开绕过）；不产生数据错误。**建议修法（二选一）**：子组件改为 `watch(visible, next => { if (next) void loadData() }, { immediate: true })` 或在 `onMounted` 中 `if (visible.value) loadData()`；或父组件先置 `membersVisible = true` 再置 `membersGroup` / 不用 `v-if` 而常驻挂载。
  - 证据：本次浏览器日志第 92-100 行（首次 `items:0` 且无 `/api/devices` 请求 → 取消 → 重开 → 候选设备加载 → 勾选「加入」→ 保存 → 成员数 2 落库）。
  - **已修复并复验通过（2026-12-26 15:31；修复：`watch(visible, next => next && loadData(), { immediate: true })` + `loadData()` 开头 `if (!props.group || loading.value) return` 守卫；commit 由 lead 统一提交）**：复验轮**首次**点「成员管理」即发出 `GET /api/devices?page=1&size=100` 与 `GET /api/devices?page=1&size=100&groupId=2`，穿梭框候选 2 台（SIM-…RETIRED、qa-member-a）、组内 1 台（qa-member-b）并回显；加入 qa-member-a 保存后 `memberCount=2` 落库；关闭重开再次发出两条请求且右侧回显 2 个成员。详见 §9。

### P2
- **P2-1（测试脚本维护）** `scripts/e2e_001_smoke.py` 原断言 `/api/auth/me` 权限数 `== 15`，因 002 AC-40 扩至 25 而失败（`[016]` 1 项 Fail）。已按 spec 口径改为 25 并复跑 100/0；属脚本硬编码，非产品缺陷（001 原 15 项仍包含在内）。
- **P2-2（环境说明，非本轮缺陷）** 开发默认 `JWT_SECRET` 固定 + `admin id=1` 固定，使上一轮签发的 access token 在新库中仍能通过 `/api/auth/me`；生产必须配置 `JWT_SECRET`。测试侧已在登录前 `localStorage.clear()` 规避持久化 Edge profile 的残留 token。
- **P2-3（内部文档）** `docs/test-cases.md`（内部版）尚未补 002 用例条目，是否合入由主理人决定。
- **P2-4（既有）** `vite build` chunk >500kB 提示，属 001 既有，不影响构建结果。

## 7. 对照 spec §9 DoD 的结论

| # | DoD 条款 | 判定 |
|---|---|---|
| 1 | AC-01~AC-54 逐条满足并有验证记录 | **满足（AC-01~AC-54 全部满足，P1-1 已修复并复验）**：原 P1-1 修复后复验通过，AC-31/AC-48 改判满足，见 §9 |
| 2 | pytest 全绿（001 76 项零回归）+ ruff 0 错 + Alembic 升降级 | **满足**（122 passed、ruff All checks passed、upgrade/downgrade 实测） |
| 3 | 前端 type-check/build 0 错 + 真实浏览器全流程覆盖 AC-43~AC-50 与 1007 回归 | **满足**（首轮 128 PASS/0 FAIL 发现 P1-1；修复后复验 129 PASS/0 FAIL） |
| 4 | 存储核对：DB 搜不到明文令牌；13 新 action 真实触发且 detail 无敏感 | **满足** |
| 5 | 文档同步与提交推送 | 文档同步**满足**（backlog/README 核对通过）；git commit/推送**未执行**（本轮要求不 commit，由主理人统一提交） |

**总评**：**建议放行**（P1-1 已修复并复验通过，AC-01~AC-54 全部满足；首轮曾因 P1-1 判定「有条件满足」，历史结论保留于上文与 §6）。

## 8. 清理与环境说明

- 自起服务：uvicorn(8000)、vite(5173/5174)、headless Edge(9222) 已全部停止（收尾用 `Get-NetTCPConnection -State Listen` 复核 8000/5173/5174/9222 无监听）。
- 已删除：`C:/Users/86156/qa002_mig.db`（迁移验证临时库）。
- **未能删除**：`C:/Users/86156/qa002_browser_tmp`（验收脚本、日志、临时库 `qa002_browser.db` 与 71MB 的 Edge profile，共 2068 项）——批量删除（>50 项）触发确认，用户明确拒绝该次删除；按规则未重试、未换方式绕过，目录原样保留，待主理人/用户决定后续处理。
- 未触碰任何历史残留目录（`backend/.qa002_pytest_tmp_01`/`_02`、`.qa_pytest_tmp_*`、`.qa012_pytest_tmp_01`、`C:/Users/86156/qa012_browser_tmp`）；未执行 git commit；未修改 `backend/`、`frontend/` 业务代码与 `specs/`。
- 仓库内唯一改动：`scripts/e2e_001_smoke.py` 1 处断言（15→25），见 P2-1。
- P1-1 复验轮（2026-12-26 15:31）：仅重建仓库外临时库、重跑浏览器脚本并追加更新本记录；**未删除任何文件或目录**（遵守用户对批量删除的拒绝决定，未重试/未绕过），未做 git commit / push；复验轮未改仓库内任何代码（仓库内改动仍仅 `scripts/e2e_001_smoke.py` 1 处断言）。

## 9. P1-1 修复后复验记录（2026-12-26 15:31，追加）

- 触发：前端按 P1-1 建议修复 `frontend/src/modules/device/components/GroupMembersDialog.vue`（`loadData()` 开头 `if (!props.group || loading.value) return` 守卫；`watch(visible, next => next && loadData(), { immediate: true })`）。
- 复验方式：沿用首轮仓库外独立环境（新临时库 `qa002_browser.db` 重建；uvicorn 8000 + vite 5173 + headless Edge CDP 9222；CDP 抓 Network 与 DOM），重跑完整 002 浏览器脚本（仅把首轮记录缺陷的 1 条断言替换为 4 条 P1-1 复验断言，其余断言未改）。

| 项 | 命令 | 结果 |
|---|---|---|
| 前端类型检查 | `cd frontend && npm run type-check` | exit 0 |
| 前端构建 | `cd frontend && npm run build` | exit 0（`✓ built in 11.92s`，仅既有 chunk 提示） |
| 完整浏览器复验 | `backend/.venv/Scripts/python.exe -u C:/Users/86156/qa002_browser_tmp/qa002_browser_smoke.py`（> `smoke_r16.log`） | **`SUMMARY: 129 PASS / 0 FAIL / total 129`**，exit 0 |

复验关键证据（`smoke_r16.log` 第 92-101 行）：
- 首次打开（未关闭重开）即加载：`首次打开「成员管理」即加载：候选 2 台（左）、组内 1 台（右=qa-member-b）` ← `{'left': 2, 'right': 1, 'rightText': 'qa-member-b（ACTIVE）', ...}`。
- 首开网络请求：`首次打开发出 GET /api/devices（全量候选 + 带 groupId 成员请求各一）` ← `['…/api/devices?page=1&size=100', '…/api/devices?page=1&size=100&groupId=2']`。
- 加入并保存：勾选左侧 qa-member-a → 点「加入」→「保存成员」→ toast「分组成员已更新」→ API `memberCount=2`，成员 `qa-member-a`、`qa-member-b`。
- 关闭后重开：再次发出上述两条请求，右侧回显 2 个成员；`loading` 守卫不阻塞重开加载（无空白、无需二次打开）。
- 未发现新缺陷（新增 P0/P1/P2 = 0）；本轮未改后端，后端 `pytest 122 passed` / OpenAPI 39 操作结论沿用 §1（未变）。

**复验结论**：P1-1 已修复并复验通过（关闭）；AC-31、AC-48 由「有条件满足」改判 **满足**，AC-01~AC-54 全部满足；**建议放行**。
