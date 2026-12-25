# 001 认证与角色权限 — 任务清单（Tasks）

> 状态图例：`[ ]` 待办 / `[x]` 完成。依赖列写前置任务；每条尽量写清对应 AC，方便验收时核对。
> 顺序不可跳：先后端骨架 → 安全原语 → 认证 → 管理 → 种子/审计 → 前端脚手架 → 页面 → 联调验证 → 验证报告。

## 阶段 A：后端骨架

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T01 | 建 `backend/` 工程骨架：`pyproject.toml`（依赖+ruff 配置 line-length=100, py313, select E/F/I/B/UP/SIM）、`.env.example`、`alembic.ini`、`alembic/env.py` | — | `pip install -e ".[dev]"` 成功 |
| T02 | `app/core/config.py`：Settings（全部环境变量与默认值，见 plan §2 决策 1）；`core/clock.py`（`now()`/`now_ms()` UTC）；`core/exceptions.py`（`AppError` + 错误码/文案常量，含 1007）；`core/response.py`（`ok`） | T01 | import 通过；非法配置启动报错测试 |
| T03 | `db/session.py` + `models/`：Role、RolePermission、AdminUser、AuditLog（列/类型/约束严格按 spec §7）；`alembic/versions/0001_init_auth_rbac.py`（upgrade/downgrade） | T02 | `alembic upgrade head` / `downgrade base` 在临时库成功 |
| T04 | `main.py`：`create_app(settings=None, run_lifespan=True)`、lifespan（迁移→密钥初始化→种子）、异常处理器（AppError / RequestValidationError→422/1001 / 404 / 500）、CORS、路由注册；`api/health.py` `GET /api/health` | T03 | `GET /api/health` 200 `{code:0}`；pytest+ruff 可跑 |

## 阶段 B：安全原语与权限目录

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T05 | `core/crypto.py`：`RsaKeyring`（`key_id = sha256(pub_der)[:16]`、OAEP-SHA256 加解密、PEM 解析失败启动报错、未配置时启动生成）；`NonceStore`（TTL、一次性、容量上限）；`TotpCipher`（AES-256-GCM，`v1:<base64(nonce12||ct||tag16)>`，`TOTP_ENC_KEY` 32 字节校验）；`PasswordHasher`（Argon2id + dummy verify）；`PasswordPurpose` 枚举；`decrypt_credential()` 完整校验链（Base64→长度→解密→JSON→字段→ts±120s→nonce→≤1024B，统一抛 1007） | T02 | `test_001_crypto_unit.py`：AC-45/46/47/49/51/52/53/54 单测 |
| T06 | `core/security.py`：`create_access_token` / `create_mfa_token` / `decode_token(tokens, expected_scopes)`（HS256，payload `sub/pv/scope/exp/iat/jti`） | T02 | 单测：过期/篡改/scope 不符/用 access 冒充 mfa → 401 文案 |
| T07 | `core/permissions.py`：`InterfaceDef`、`PERMISSION_CATALOG`（角色与权限 5 项 + 管理员管理 10 项，键=`METHOD 路径模板`）、`all_keys()`、`grouped()`；`core/deps.py`：`get_db`、`get_current_admin`（decode→pv==auth_version→ACTIVE，区分「未认证或凭证无效」/「登录已失效，请重新登录」）、`require_perm(key)`（实时查库；is_admin 放行；否则要求 key∈role_permission；拒绝写 `ACCESS_DENIED` 后 403/1003） | T03 T06 | 权限目录 15 项与 spec §3.2 完全一致（测试断言） |

## 阶段 C：认证功能（AC-01~AC-22、AC-43~AC-50/AC-53）

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T08 | `schemas/auth.py`：`ApiModel`（camel alias + `extra="forbid"` + strip）；`LoginRequest{username, credential}`、`MfaVerifyRequest{mfaToken, code}`、`ChangePasswordRequest{currentPasswordCipher, newPasswordCipher}`、用户/Me 输出模型（不含敏感字段）；`audit.py`（独立 Session 写入，异常只记日志） | T04 | 发 `{username, password}` → 422/1001；`{username, credential}` 可解析 |
| T09 | `GET /api/auth/public-key`（公开，`Cache-Control: no-store`，返回 `{keyId, algorithm:"RSA-OAEP-256", publicKey}`） | T05 | AC-43 |
| T10 | `POST /api/auth/login` + `services/auth_service.py`：锁定期判断（锁定期内密码对也 401 同文案不累加）、不存在用户名 dummy Argon2id、错误计数 5→锁 15 分钟（写 `AUTH_LOGIN_FAILED`、`AUTH_LOGIN_LOCKED`）、禁用账号文案「账号已被禁用」、成功清零；未绑定 → 生成 TOTP 密钥（AES-GCM 密文落库、bound_at=NULL）返回 `TOTP_SETUP`+otpauthUri+secret；已绑定 → `TOTP_REQUIRED`+mfaToken；1007 写 `AUTH_LOGIN_FAILED reason=INVALID_CREDENTIAL` 不计数 | T05 T07 T08 | AC-01~AC-07、AC-09、AC-10、AC-44~AC-46（登录路径） |
| T11 | `POST /api/auth/mfa/verify`：mfaToken 一次性（内存 used jti）、过期/篡改/用 access 冒充 → 401「验证已失效，请重新登录」、同一 mfaToken 5 次错→作废、TOTP 步长防重放（`last_totp_step`，±1 步）、SETUP 成功写 `totp_bound_at` + `AUTH_TOTP_ENROLLED`、登录成功写 `AUTH_LOGIN_SUCCESS` 更新 `last_login_at`、失败写 `AUTH_TOTP_FAILED`；成功返回 `{accessToken, tokenType, expiresIn, user}` | T10 | AC-08、AC-11~AC-17 |
| T12 | `GET /api/auth/me`（用户+角色+权限；is_admin 返回 15 项）；`PUT /api/auth/me/password`（两信封均 CHANGE_PASSWORD 各自 nonce；旧密码错→1006「当前密码不正确」；规则校验→422；成功 auth_version+1 + `AUTH_PASSWORD_CHANGE`） | T10 | AC-18~AC-22 |

## 阶段 D：管理员与角色管理（AC-23~AC-42）

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T13 | `schemas/admin.py`、`schemas/role.py`、`schemas/permission.py` + `api/permissions.py`（`GET /api/permissions` 分组清单，15 项，不含公开/基础端点） | T07 | AC-35 |
| T14 | `services/role_service.py` + `api/roles.py`：列表（管理员角色 permissions 返回全部 15 项、memberCount）、新增（重名 409、未知权限键 422、缺省空集、`ROLE_CREATE`）、修改（管理员角色 1006「内置管理员角色不可修改」、默认角色可改、`permissions` 整体替换、`ROLE_UPDATE`）、删除（内置 1006「内置角色不可删除」、有成员 1006「该角色下仍有账号，无法删除」、`ROLE_DELETE`） | T13 | AC-36~AC-40 |
| T15 | `services/admin_service.py` + `api/admins.py`：列表（keyword 模糊 username/displayName、分页、`isLocked` 计算、item 脱敏）；新增（`passwordCipher` CREATE_ADMIN、username 规则+重复 409、显示名 1–50、roleId 缺省默认角色、roleId 不存在 404、`ADMIN_CREATE`）；编辑显示名（`ADMIN_UPDATE`）；改绑角色（禁改自己 1006、禁使最后 ACTIVE 管理员角色账号失管 1006、`ADMIN_ROLE_CHANGE`，即时生效）；启用（幂等，`ADMIN_ENABLE`）；禁用（禁自己/禁最后管理员 1006、auth_version+1、`ADMIN_DISABLE`）；删除（禁自己/禁最后管理员 1006、删除后可重建同名、`ADMIN_DELETE`） | T14 | AC-23~AC-29、AC-33、AC-41、AC-42 |
| T16 | 重置密码（`passwordCipher/newPasswordCipher` RESET_PASSWORD、规则、auth_version+1、清计数/解锁、不改 TOTP、`ADMIN_RESET_PASSWORD`）；解锁（幂等、`ADMIN_UNLOCK`）；重置 TOTP（清 secret/bound/step、`ADMIN_RESET_TOTP`） | T15 | AC-30~AC-32 |

## 阶段 E：种子、审计与全量后端验证

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T17 | 种子：内置「管理员」「默认角色」+ `admin / Admin@12345`（Argon2id 哈希）幂等写入；`SEED_DEMO_ACCOUNTS=false` 关闭；启动日志含 TOTP 默认密钥告警（如未配 `TOTP_ENC_KEY`） | T04 T05 | 空库启动幂等测试 |
| T18 | 审计断言补全（spec §10 全表事件）；审计 detail 不含密码/信封/TOTP 明文/密钥；响应与 `/me`、`/admins`、`/roles` 均无敏感字段 | T10~T16 | `test_001_audit_seed.py` 全绿 |
| T19 | 后端全量 `pytest -q` 全绿 + `ruff check .` 0 错；核对 `test_ac01`~`test_ac54` 用例名覆盖 54 条 AC；`/docs`、`/openapi.json` 可访问 | T09~T18 | 命令输出留档给验证报告 |

## 阶段 F：前端（AC-55~AC-64）

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T20 | 前端脚手架：`package.json`、`vite.config.ts`（proxy `/api`→8000）、`tsconfig`、`index.html`、`main.ts`（Element Plus + Pinia + Router）、`App.vue`、`assets/styles/main.css` | T19（接口可用） | `npm run dev` 可启动 |
| T21 | `types/index.ts`、`utils/crypto.ts`（`getPublicKey`/`encryptCredential`/`withCredentialRetry`；Web Crypto RSA-OAEP-SHA256；Base64；安全上下文检测）、`utils/format.ts`、`api/http.ts`（Bearer、解包、ApiError(code)、401 跳登录、登录接口例外）、`api/{auth,admins,roles,permissions}.ts`、`stores/auth.ts`、`router/index.ts`（守卫 + `meta.permission`） | T20 | `npm run type-check` 通过 |
| T22 | `LoginView.vue`：两步登录、加密提交、TOTP_SETUP 二维码（qrcode 本地）+ 手动密钥复制、TOTP_REQUIRED 验证码、返回上一步、1007 重试、成功后跳 `redirect || /overview`、已登录访问 `/login` 跳 `/` | T21 | type-check；手工走通 |
| T23 | `AppLayout.vue`（菜单按 `hasPerm` 渲染：总览/账号管理/角色管理；顶栏用户名+角色名+改密+退出）+ `OverviewView.vue` + `ChangePasswordDialog.vue`（两信封各自加密；成功清登录态回 `/login`） | T21 | type-check；手工走通 |
| T24 | `AdminsView.vue`：列表/搜索/分页/新增（角色下拉默认默认角色；密码加密 `CREATE_ADMIN`，提交后清空）/编辑显示名/改绑角色/重置密码（`RESET_PASSWORD`）/解锁/重置 TOTP/启停/删除（危险操作确认）；错误展示后端 message | T21 | type-check；DevTools 请求体仅密文字段 |
| T25 | `RolesView.vue` + `PermissionTree.vue`：角色列表（内置徽标、成员数、权限数）、新增/编辑对话框、按模块分组勾选（分组全选+全选）、管理员角色按钮禁用提示、默认角色可编辑不可删、删除报错提示、保存后刷新 | T21 T23 | type-check；手工走通 |
| T26 | `npm run type-check && npm run build` 通过；`401` 统一处理（清登录态回 `/login`）、无权限路由回 `/overview` 提示、菜单不渲染 | T22~T25 | 构建产物存在 |

## 阶段 G：联调与交付验证

| # | 任务 | 依赖 | 产出/验收 |
|---|---|---|---|
| T27 | 启动链路实测：空库 → 启动迁移+种子 → `admin/Admin@12345` 加密登录 → 扫码绑定 → 账号/角色管理 → 新建角色勾权限 → 新建账号（默认角色）→ 绑定权限 → 该账号登录验证权限生效 → 审计落库；DB 核对 `password_hash` 为 `$argon2id$...`、`totp_secret` 为 `v1:`、DB 全文搜不到 `Admin@12345` | T19 T26 | 手工记录 + 截图说明 |
| T28 | DevTools 核对登录/新增账号/重置密码/修改密码请求体无明文密码（只有密文字段） | T26 | 验证记录 |
| T29 | 写 `docs/verification/001-auth-rbac.md`：测试命令与通过数、AC-01~AC-64 覆盖表、未覆盖项及原因、手工验证记录、DB 核对结果、DevTools 抓包说明；README 初版（启动、环境变量、种子账号、演示说明） | T27 T28 | 文档落盘 |
| T30 | 回填 `specs/backlog.md` 对应条目状态；提交 git | T29 | commit hash 报给用户 |
