# 001 认证与角色权限 · 独立验收记录

- 验收人：严过关（测试质量工程师 / android-qa-engineer），**不采信实现者自测**
- 验收日期：2026-12-25
- 被验收代码：`b713748`（feat 001 前后端实现）；验收时仓库 HEAD = `ff61def`（spec/plan 文档）
- 验收方式：独立重跑门禁 → 抽查测试质量并补用例 → 独立 E2E 脚本（不复用 `backend/tests` 的 helper）→ 直接查 DB 与密钥 → 前端只读复核
- 一句话结论：**通过（2 条 P1 文档类问题待处理，无 P0）**，见 §8

## 1. 环境与命令

环境：Windows + git-bash；Python 3.13.14（`backend/.venv/Scripts/python`）；Node/npm（frontend 依赖已装）；SQLite 临时库。

| 目的 | 命令 | 原始结果 |
|---|---|---|
| 后端全量单测 | `cd backend && .venv/Scripts/python -m pytest -o addopts="" -p no:cacheprovider --basetemp=.qa_pytest_tmp_NN -q` | `71 passed, 1 warning in 13.30s`，exit 0 |
| 后端静态检查 | `.venv/Scripts/python -m ruff check .` | `All checks passed!`，exit 0 |
| 独立 E2E 冒烟 | `backend/.venv/Scripts/python scripts/e2e_001_smoke.py --spawn` | `100 PASS / 0 FAIL`，exit 0 |
| 前端类型检查 | `cd frontend && npm run type-check` | exit 0 |
| 前端构建 | `cd frontend && npm run build` | exit 0（仅 chunk >500kB 提示） |

说明：`-o addopts=""` 用于让汇总行显示（`pyproject.toml` 已带 `addopts="-q"`，命令行再加 `-q` 会静默汇总）；`--basetemp` 放仓库内、`-p no:cacheprovider`，避开 pytest 清理系统 Temp 目录（本机沙箱不允许）。

## 2. 门禁结果

### 2.1 后端

- 基线（补测前）：`67 passed, 1 warning in 12.80s`；warning = `StarletteDeprecationWarning: Using httpx with starlette.testclient`（依赖告警，非本项目代码）
- 本次验收新增 `backend/tests/test_001_qa_extra.py` **4 个用例**（只加断言，**未改任何实现代码**），补完重跑：**`71 passed, 1 warning in 13.30s`**
- `ruff check .`：`All checks passed!`（line-length=100，E/F/I/B/UP/SIM）
- AC 编号核对：补测前 59 个 `test_ac*` 用例（含参数化）覆盖 AC-01~AC-54 全 54 个编号，无缺号；补测后 63 个
- 抽查文件（≥3）：`test_001_auth_login.py`、`test_001_auth_mfa.py`、`test_001_admins.py`、`test_001_roles.py`、`test_001_auth_me_password.py`、`test_001_crypto_unit.py`、`test_001_audit_seed.py` —— 断言对象是**行为契约**（状态码 + 1001/1002/1003/1005/1006/1007 码 + 逐字文案 + `failed_login_count/auth_version/totp_bound_at` 落库 + 审计行），不是实现细节

| 新增用例（test_001_qa_extra.py） | 对应 AC | 补的是哪个漏测 |
|---|---|---|
| `test_ac48_missing_cipher_fields_rejected` | AC-48 后半段 | 原测试只覆盖「传明文 password」，**没测缺密文字段**；现 4 个密码提交接口（登录/新增/重置/改密）缺字段 → 422/1001 且 `data.errors` 非空 |
| `test_ac34_disabled_account_rejected_after_disable` | AC-34 | `core/deps.py` 的 DISABLED 分支（pv 一致仍拒绝）此前**无人测**；现断言：禁用使 `auth_version+1`→旧 token 401「登录已失效，请重新登录」；另造 pv 一致的 token→401「未认证或凭证无效」 |
| `test_ac52_unknown_username_runs_dummy_verify` | AC-52 | 防计时枚举此前只有「文案一致」的间接断言；现 spy `hasher.dummy_verify`：用户名不存在必走 1 次、存在则 0 次，且两种失败响应字段集/码/文案完全同构 |
| `test_ac23_list_admins_paging_and_keyword_edges` | AC-23 | 未覆盖 page 越界与检索注入；现 page=99→items=[] 且 total 不变；keyword 无命中 total=0；`' OR '1'='1`→total=0（不放大量级、不回显哈希） |

### 2.2 前端（只读核对 + 运行，**前端 0 改动**）

- `npm run type-check`（vue-tsc --noEmit）exit 0；`npm run build` exit 0（`✓ built in 6.17s`，仅 `index-*.js 1,151.60 kB` 超 500kB 的打包提示，非阻塞）
- `package.json` dependencies 仅 `axios / element-plus / pinia / qrcode / vue / vue-router`；全仓库 grep `jsencrypt|node-forge|crypto-js|tweetnacl|openpgp|bcrypt|libsodium` 命中 **0**（AC-63：不引第三方加密库）
- grep `@ts-ignore|@ts-expect-error|: any|<any>` 命中 **0**（符合 development-standards §3.9）
- 明文密码核对：`api/auth.ts` 登录体 `{username, credential}`；`types` 中 `CreateAdminPayload` 仅 `passwordCipher`、`ResetPasswordPayload` 仅 `newPasswordCipher`、`ChangePasswordPayload` 仅两个 `*Cipher`；`utils/crypto.ts` 只用 `crypto.subtle`(RSA-OAEP)+`crypto.getRandomValues`，非安全上下文直接抛错不降级（AC-63 / AC-64）

### 2.3 AC-01~AC-54 覆盖表（按 spec 编号，非按测试函数自述编号）

| AC | 测试函数（真实存在的用例） | 结果 |
|---|---|---|
| AC-01 | test_ac01_login_totp_required | ✅ |
| AC-02 | test_ac02_login_wrong_password | ✅ |
| AC-03 | test_ac03_login_unknown_username | ✅ |
| AC-04 | test_ac04_login_lockout_after_five_failures | ✅ |
| AC-05 | test_ac05_login_locked_ignores_correct_password | ✅ |
| AC-06 | test_ac06_login_lock_expires_and_resets_counter | ✅ |
| AC-07 | test_ac07_login_disabled_account | ✅ |
| AC-08 | test_ac08_mfa_verify_success | ✅ |
| AC-09 | test_ac09_login_totp_setup | ✅ |
| AC-10 | test_ac10_otpauth_uri_format | ✅ |
| AC-11 | test_ac11_mfa_setup_binds_totp | ✅ |
| AC-12 | test_ac12_login_after_bind_returns_totp_required | ✅ |
| AC-13 | test_ac13_mfa_token_expired（+ test_ac17 accessToken 冒充分支） | ✅ |
| AC-14 | test_ac14_mfa_token_single_use | ✅ |
| AC-15 | test_ac15_mfa_token_burned_after_five_wrong_codes | ✅ |
| AC-16 | test_ac16_totp_step_replay_rejected | ✅ |
| AC-17 | test_ac17_scope_separation | ✅ |
| AC-18 | test_ac18_change_password_wrong_current | ✅ |
| AC-19 | test_ac19_change_password_rule_violations | ✅ |
| AC-20 | test_ac20_change_password_success | ✅ |
| AC-21 | test_ac21_me_shape_no_secret | ✅ |
| AC-22 | test_ac22_me_permissions | ✅ |
| AC-23 | test_ac23_list_admins + test_ac23_list_admins_paging_and_keyword_edges（QA 补） | ✅ |
| AC-24 | test_ac25_create_admin（测试自述编号为 AC-25） | ✅ |
| AC-25 | test_ac26_update_admin_display_name（自述 AC-26） | ✅ |
| AC-26 | test_ac27_change_admin_role（自述 AC-27） | ✅ |
| AC-27 | test_ac29_disable_admin（自述 AC-29） | ✅ |
| AC-28 | test_ac28_enable_admin_idempotent（自述 AC-28） | ✅ |
| AC-29 | test_ac33_delete_admin（自述 AC-33） | ✅ |
| AC-30 | test_ac30_reset_password | ✅ |
| AC-31 | test_ac31_unlock_admin | ✅ |
| AC-32 | test_ac32_reset_totp | ✅ |
| AC-33 | test_ac34_unauthorized_cases（403 段）+ test_roles_require_permission | ✅ |
| AC-34 | test_ac34_unauthorized_cases + test_ac34_disabled_account_rejected_after_disable（QA 补） | ✅ |
| AC-35 | test_ac35_permissions_catalog | ✅ |
| AC-36 | test_ac37_list_roles（自述 AC-37） | ✅ |
| AC-37 | test_ac36_create_role（自述 AC-36） | ✅ |
| AC-38 | test_ac38_admin_role_immutable + test_ac39_update_role + test_ac41_default_role_editable | ✅ |
| AC-39 | test_ac40_delete_role（自述 AC-40） | ✅ |
| AC-40 | test_ac41_default_role_editable + test_ac42_default_role_when_role_omitted | ✅ |
| AC-41 | test_ac22_me_permissions（isAdmin 返回全部 15 项）+ 全套 test_admins/test_roles 用 admin_token 放行（管理员角色无 role_permission 行仍全放行） | ✅（间接） |
| AC-42 | test_ac42_default_role_when_role_omitted | ✅ |
| AC-43 | test_ac43_public_key_endpoint | ✅ |
| AC-44 | test_ac44_valid_envelope_roundtrip + test_ac44_login_invalid_envelope_returns_1007[3 参数] + E2E 009/014 | ✅ |
| AC-45 | test_ac45_invalid_credential_no_failure_count + test_ac44_envelope_invalid_branches_raise_1007 | ✅ |
| AC-46 | test_ac44_envelope_invalid_branches_raise_1007（ts=now-121s 分支）+ E2E 024/025 | ✅ |
| AC-47 | test_ac47_nonce_replay_rejected + test_ac54_nonce_store_ttl_and_capacity | ✅ |
| AC-48 | test_ac48_plaintext_password_fields_rejected + test_ac48_missing_cipher_fields_rejected（QA 补） | ✅ |
| AC-49 | test_ac46_purpose_mismatch_rejected（测试自述编号为 AC-46）+ E2E 023/027 | ✅ |
| AC-50 | test_ac50_change_password_envelope_purpose_and_nonce + E2E 072 | ✅ |
| AC-51 | test_ac51_argon2id_default_params_format + E2E 存储段（DB 全文无明文口令） | ✅ |
| AC-52 | test_ac52_unknown_username_runs_dummy_verify（QA 补） | ✅ |
| AC-53 | test_ac52_totp_secret_encrypted_not_plaintext + test_ac53_unreadable_totp_secret_treated_as_unbound（自述编号与 spec 错位一位） | ✅ |
| AC-54 | test_ac54_keys_from_env + test_ac54_nonce_store_ttl_and_capacity + E2E 重启段 097~100 | ✅ |

### 2.4 AC-55~AC-64（前端）

**前端实测：见联调记录（UI 工程师，2026-12-25）** —— 真实 uvicorn(8000) + vite(5173) + headless Edge CDP，联调清单 8/8 PASS，UI 断言 49 条、API 断言 51 条通过，前端 0 改动。关键 UI 证据：

| AC | 结果与证据（UI 工程师联调，2026-12-25） |
|---|---|
| AC-55 路由守卫 | UI 联调用例通过；未登录访问受保护路由跳 `/login?redirect=…` |
| AC-56 登录两步 | 通过；二维码本地 qrcode 生成 + 手动密钥 + 两步切换 |
| AC-57 菜单按权限渲染 | UI18~UI21：无权限菜单不渲染、直访无权限路由回 `/overview` |
| AC-58 顶栏与改密 | 通过；改密弹窗双信封、成功后清态回 `/login`（UI27~UI32 抓包） |
| AC-59 账号管理页 | 通过；新增/重置密码对话框前端加密，请求体仅密文字段（UI27~UI32） |
| AC-60 角色管理页 | 通过；内置「管理员」按钮禁用、「默认角色」可编辑不可删、有成员删除报错 |
| AC-61 401 统一处理 | 通过；任意 401 清态回 `/login` |
| AC-62 登录后跳转 | 通过；有 `redirect` 回原路径，否则 `/overview` |
| AC-63 请求体无明文 | 通过；13 条请求体抓包 0 明文（仅 `credential/passwordCipher/newPasswordCipher/currentPasswordCipher`） |
| AC-64 1007 自动重取公钥 | 通过；UI47~UI49 复现 1007 → 自动重取公钥并提示重试，未降级明文 |

## 3. 独立 E2E 结果

脚本 `scripts/e2e_001_smoke.py`（httpx + cryptography + pyotp + sqlite3，**不 import backend/tests 的 helper**，自建信封/RSA-OAEP-SHA256/TOTP）。`--spawn`：独立临时库 `backend/e2e_qa.db`（`DATABASE_URL=sqlite:///…`、`SEED_DEMO_ACCOUNTS=true`，**不配** `RSA_PRIVATE_KEY_PEM / TOTP_ENC_KEY / JWT_SECRET`）→ `uvicorn app.main:app --port 8010` → 跑完停进程、删库删日志。

- 首轮：`99 PASS / 1 FAIL`，唯一失败 `[007] openapi.json` → **脚本自身把路径写成 `/api/openapi.json`**（服务端实际为 `/openapi.json`，与 spec §13.2 DoD 一致），**脚本缺陷、非实现缺陷**；修正后重跑：
- 终轮：**`SUMMARY: 100 PASS / 0 FAIL / total 100`，exit code 0**

| 段 | 检查号 | 项数 | 结果 | 关键断言示例 |
|---|---|---|---|---|
| 基础端点 | 001~008 | 8 | 8/8 PASS | health 200 code=0；public-key `algorithm=RSA-OAEP-256`、keyId 16 位 hex、PEM 首尾标记行、无私钥、`Cache-Control: no-store`；`/openapi.json` 200；`/docs` 200 |
| 登录 + TOTP 绑定 | 009~019 | 11 | 11/11 PASS | TOTP_SETUP 带 `mfaToken/secret/otpauthUri/expiresIn=300` 且**无** accessToken；otpauthUri 逐字符正则；SETUP 阶段错码 401「验证码错误或已过期」；正确码→accessToken、`expiresIn=28800`、`totpBound=true`；/me 15 项权限无敏感字段；mfaToken 重放 401「验证已失效，请重新登录」；无 token /me 401/1002 |
| 负向（信封） | 020~029 | 10 | 10/10 PASS | 明文 password→422/1001；非 base64 / 伪造密文 / purpose 错配 / ts±121s / nonce 重放 / LOGIN 信封用于 reset-password → 全部 400/1007 同文案；**1007 后 `failed_login_count` 仍 0 且未锁** |
| 锁定与 mfaToken 作废 | 030~038 | 9 | 9/9 PASS | 5 次错密码锁 15 分钟；第 6 次**正确**密码仍 401 且文案一致；`isLocked=true`+`lockedUntil`；DB `failed_login_count=5`；unlock 后可登录；同 mfaToken 第 6 次（码正确）401「验证已失效」 |
| RBAC 主链路 | 039~050 | 12 | 12/12 PASS | 建「运营专员」+ 不传 roleId 默认角色；permissions=[]；403/1003「无权限」；给默认角色加权限→**同 token 下一次请求即 200**；移除→同 token 即 403；`ACCESS_DENIED` 审计 ≥2；改绑后同 token 生效；运营专员 GET /api/roles 403 |
| 保护规则 | 051~070 | 20 | 20/20 PASS | 内置管理员角色改/删 400/1006（文案逐字）；默认角色可改名且 `isDefault` 仍 true；有成员角色不可删 400/1006「该角色下仍有账号，无法删除」；重名 409/1005；未知权限键 422/1001；删/禁/改自己 400/1006；最后管理员账号不可改绑/禁用/删除 400/1006；顺带触发 ROLE_DELETE / ADMIN_UPDATE / ADMIN_DELETE / ADMIN_DISABLE / ADMIN_ENABLE |
| 改密 / 重置密码 / 重置 TOTP | 071~083 | 13 | 13/13 PASS | 旧密码错 400/1006「当前密码不正确」；双信封共用 nonce 400/1007；成功 `changed=true`；旧 token 401「登录已失效，请重新登录」；新密码登录→TOTP_REQUIRED；reset-password 后目标旧 token 401、TOTP 绑定不变；reset-totp 后 `totpBound=false`、DB `totp_secret=NULL`、再登录回 TOTP_SETUP |
| 审计 | 084~088 | 5 | 5/5 PASS | 19 条 action 全覆盖、缺失 `[]`；detail 无明文口令、无 TOTP secret / `v1:` 密文 / argon2 哈希；写入总量 >30 且无空 action |
| 存储核对 | 089~097 | 9 | 9/9 PASS | 见 §4 |
| 重启与密钥轮换 | 098~100 | 3 | 3/3 PASS | 重启后 health 200、`keyId` 变化、**旧公钥信封 400/1007**、新公钥可正常登录 200 |

## 4. 存储与密钥核对（E2E 直接读 `e2e_qa.db` 二进制与 sqlite 表）

- `admin_user.password_hash` 全部以 `$argon2id$v=19$m=65536,t=3,p=4$` 开头 ✅（参数与 AC-51 一致）
- 已绑定账号 `admin_user.totp_secret` 全部以 `v1:` 开头（AES-256-GCM 密文）✅
- 以 `rb` 读整个 `.db` 文件字节流：搜不到 `Admin@12345` 与所有测试用的明文口令；搜不到任何 TOTP 明文 Base32 密钥 ✅
- 三个只读接口（`/api/auth/me`、`/api/admins`、`/api/roles`）响应文本中不含 `passwordHash` / `password_hash` / `totpSecret` / `totp_secret` / 任何密文 ✅
- 重启（不配 `RSA_PRIVATE_KEY_PEM`）后：`keyId` 变化（旧公钥失效）、旧公钥信封 400/1007、新公钥可登录 ✅（AC-54 / O-12 行为）
- 前端 `/openapi.json` 无鉴权可读、`public-key` 有 `Cache-Control: no-store` ✅

## 5. 审计 action 触发清单与缺失（spec §10 中 001 的 19 条）

由 **真实操作**（HTTP 调用）触发后直接查 `audit_log` 表得到，E2E 084 断言集合相等：

`ACCESS_DENIED` `ADMIN_CREATE` `ADMIN_DELETE` `ADMIN_DISABLE` `ADMIN_ENABLE` `ADMIN_RESET_PASSWORD` `ADMIN_RESET_TOTP` `ADMIN_ROLE_CHANGE` `ADMIN_UNLOCK` `ADMIN_UPDATE` `AUTH_LOGIN_FAILED` `AUTH_LOGIN_LOCKED` `AUTH_LOGIN_SUCCESS` `AUTH_PASSWORD_CHANGE` `AUTH_TOTP_ENROLLED` `AUTH_TOTP_FAILED` `ROLE_CREATE` `ROLE_DELETE` `ROLE_UPDATE`

- **缺失：无（`[]`）**；19/19 全部被真实操作触发并有行落库
- detail 字段抽查：不含任何明文口令、不含 `v1:` 密文、不含 argon2 哈希、不含 otpauth 明文密钥；`ACCESS_DENIED` 含 actor / 角色名 / method / path（AC-33 要求）
- 顺带核对：54 号 001 spec 里 `AUTH_LOGIN_FAILED` 的 `reason=BAD_CREDENTIAL / INVALID_CREDENTIAL / ACCOUNT_DISABLED / LOCK_ACTIVE` 四类均在用例或 E2E 中触发

## 6. 未覆盖项及原因

| # | 未覆盖项 | 原因 / 建议 |
|---|---|---|
| U-1 | Firefox / Safari 真机（Web Crypto、IndexedDB 行为差异） | 联调用例仅 headless Edge（Chromium），缺少跨浏览器宿主；建议 demo 前补一次 Firefox 手工冒烟 |
| U-2 | 非安全上下文（`http://` 非 localhost）下 `crypto.subtle` 不可用 | 前端有显式抛错分支，但无自动化（需非安全域名 + 真浏览器）；列为手工检查项 |
| U-3 | 多实例并发（两个 uvicorn 共用一库） | 001 单实例 demo 定位；`auth_version` / nonce / 锁定计数均为 DB 单行写，理论可并发，未做压测 |
| U-4 | 15 分钟锁定到期、mfaToken 5 分钟过期的**真实等待** | 沙箱禁 `time.sleep`、规范也用 `core/clock.py` 冻结时钟；已用冻结时钟覆盖逻辑，未做真实时长长跑 |
| U-5 | 性能/内存基线（列表 <300ms、哈希 <100ms、日志不泄密） | 属 spec §12 非功能项，本轮未做基准测量；建议 CI 加一次 smoke benchmark |
| U-6 | 应用日志全文 grep（是否出现密码/信封/密钥） | E2E 只断言了 `audit_log` 与响应；uvicorn 日志未做敏感词扫描（代码中未见打印，但未自动化） |
| U-7 | PostgreSQL 兼容（spec §12 要求 SQLite 与 PG 均可跑） | 本机只跑 SQLite；Alembic 升降级已通过（非 ac 用例），PG 未实测 |

## 7. 问题清单

**P0（阻塞）：无。**

**P1（不阻塞交付，需修文档口径）**
1. **AC 编号与测试函数名/spec 存在错位**（管理员段 +1：`test_ac25_create_admin`↔spec AC-24、`test_ac29_disable_admin`↔AC-27、`test_ac33_delete_admin`↔AC-29；角色段 AC-36/37 互换；`test_ac46_purpose_mismatch`↔spec AC-49、`test_ac52_totp_secret_*`↔AC-53）。**语义覆盖不缺**（§2.3 全部按 spec 编号对上），但「用例名必须带 AC 编号」的规范语义被破坏，后续按 AC 精确定位会误读。建议在 `plan.md` 的 AC 覆盖矩阵里按 spec 重新标注，或一次性重命名函数（纯改名，零行为风险）。
2. **`test_ac47_nonce_replay_rejected` 语义偏弱**：它重放的是"上一次**成功**的信封"，验证的是 nonce 一次性，但没有反例「**密码错但信封合法**也会消费 nonce」（AC-47 明确"首次使用后 nonce 即被消费，无论密码校验是否通过"）。E2E 026 也只重放了成功信封。建议补一条：密码错误一次后，用同信封（同 nonce）再提交 → 1007。

**P2（可接受，记录）**
3. `GET /api/admins` 分页参数校验测试（`test_ac24_...`）只测了 4 种非法值，未测 `keyword` 超 50 字符 → 422；E2E 未覆盖（spec 未定义上限，`Query(max_length=50)` 为实现细节）。
4. `MfaVerifyRequest.code` 是 `^\d{6}$` → 非 6 位数字码会返回 **422/1001** 而不是 401「验证码错误或已过期」；spec AC-12 只说"错误码 → 401"。当前未被任何用例锁定，**属 spec 歧义**，需主理人拍板（我未擅自加断言，避免把歧义固化）。
5. `test_ac17_scope_separation` 中「mfaToken 当 access token」只断言 401+code，未断言文案（deps 里该分支实际返回「未认证或凭证无效」）。
6. 前端包体 `index-*.js 1,151.60 kB`（Element Plus 全量）> 500kB 警告，demo 可接受。
7. **验收残留物**：`backend/e2e_qa.db`、临时日志、`.qa_*` 文本已删除；仅 `backend/.qa_pytest_tmp_01~07` 7 个 pytest basetemp 目录残留（内部只有 `*.db`，已被根 `.gitignore` 的 `*.db` 覆盖，不进 git）。批量删除被用户拒绝（>50 项），**未重试**，请主理人/用户手动清理或忽略。
8. 会话结束前未能读取 `backend/tests/conftest.py`、`app/core/config.py`、`app/core/clock.py`、`app/db/seed.py`、`app/core/exceptions.py`：**用户拒绝向模型共享这些文件的敏感内容（REJECTED_SENSITIVE_SHARING）**，因此这些文件不走读码审查，只通过「pytest 全绿 + E2E 真实链路」的**黑盒行为**间接验证（种子账号能登录、错误码/文案常量由测试 import 用上即证明一致）。故对这几个文件内部的死代码/注释/默认值细节未做人工 review。

## 8. 结论（对照 spec §13 DoD）

| # | DoD 条目 | 结论 | 依据 |
|---|---|---|---|
| 1 | 后端 `pytest` 全绿；AC-01~AC-54 每条≥1 自动化用例；含伪造/过期/重放/purpose 错配/明文字段负向 + 哈希与密文格式断言 | ✅ 满足 | `71 passed`（原 67 + QA 补 4）；§2.3 54/54；负向在 §2.3 AC-44/45/46/47/48/49 + E2E 020~029；格式断言 test_ac51 / test_ac52 |
| 2 | `ruff check` 无错；`/api/health`、`/docs`、`/openapi.json`、`/api/auth/public-key` 可访问 | ✅ 满足 | ruff `All checks passed!`；E2E 001/007/008/002（首轮失败仅因脚本路径写错，已修正重跑 100/100） |
| 3 | 前端 `type-check`/`build` 通过；AC-55~AC-64 实际操作验证；DevTools 确认 4 个密码提交请求体无明文 | ✅ 满足（联调记录） | type-check/build 均 exit 0；AC-55~AC-64 见联调记录（UI 工程师，2026-12-25），抓包 13 条 0 明文；另有我独立 grep 复核源码字段名 |
| 4 | DB：`password_hash` 以 `$argon2id$v=19$…` 开头；`totp_secret` 以 `v1:` 开头；DB 全文搜不到 `Admin@12345` 与 TOTP 明文 Base32 | ✅ 满足 | §4 逐项，E2E 存储段 9/9 PASS |
| 5 | 启动链路：空库 → 自动迁移+种子 → admin 首次加密登录 → 绑 TOTP → 建角色勾权限 → 建账号(默认角色) → 绑权限即时生效 → 全部审计落库 | ✅ 满足 | E2E 010~018、039~050 全链路在同一临时库 8010 上跑通；审计 19/19 |
| 6 | 产出 `docs/verification/001-auth-rbac.md`（命令、通过数、AC 覆盖表、未覆盖项及原因、手工验证记录、抓包说明） | ✅ 满足 | 本文件 |
| 7 | 验收通过后 spec 保持 Approved v3，按 plan → tasks 实施并产出验证记录 | ✅ | 本记录即验证产出 |

**验收结论：001 认证与角色权限，后端与前端均可判「通过」。** 2 条 P1 属文档/测试编号与一条弱用例，不阻塞 demo 交付，建议由 backend 在下一轮顺带处理（P1-1 改名、P1-2 补 1 条用例）；P2-4（6 位码格式错误返 422 还是 401）请主理人拍板后我再补断言。

---

## 后续处理记录（012 轮次，2026-12-26）

> 本节为追溯补记，**不改写上文原验收发现**，保留当时历史判断。由 QA（严过关）在 012 独立验收中复核后端修复结果。

- 原 §7 **P1-1（AC 编号与测试函数名/spec 错位）已修复**：后端按 spec AC 重命名 18 处函数（如 `test_ac24_create_admin`、`test_ac25_update_admin_display_name`、`test_ac26_change_admin_role`、`test_ac27_disable_admin`、`test_ac29_delete_admin`、`test_ac33_access_denied_audit`、`test_ac36_list_roles`、`test_ac37_create_role`、`test_ac38_admin_role_immutable`、`test_ac39_delete_role`、`test_ac40_default_role_editable`、`test_ac41_admin_role_all_permissions`、`test_ac46_ts_skew_rejected`、`test_ac49_purpose_mismatch_rejected`、`test_ac53_totp_secret_encrypted_not_plaintext`、`test_ac12_mfa_setup_wrong_code`、`test_ac01_login_after_bind_returns_totp_required`）；`specs/001-auth-rbac/plan.md` §5 覆盖矩阵已按 spec 编号同步更新。实测 `pytest --collect-only -q` 覆盖 AC-01~AC-54 全 54 个编号、无缺号、无越界编号。
- 原 §7 **P1-2（AC-47 「密码错也消费 nonce」反例）已修复**：新增 `test_ac47_nonce_consumed_even_on_wrong_password`。
- 原 §7 **P2-4（6 位码格式错误口径）已定稿并锁定**：`test_ac12_mfa_setup_wrong_code` 内含「code 非 6 位数字 → 422/1001，不按验证码错误处理」断言。
- 原 §7 **P2-5（test_ac17 scope 文案断言）已补齐**。
- 最终后端门禁：**`76 passed, 1 warning`（原 71 + 新增 5）、`ruff check .` All checks passed!**；独立 E2E 回归 `scripts/e2e_001_smoke.py --spawn`：**100 PASS / 0 FAIL**，模块化迁移未破坏 001 接口行为。

