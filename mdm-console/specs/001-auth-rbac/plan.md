# 001 认证与角色权限 — 实施计划（Plan）

| 项 | 内容 |
|---|---|
| 对应 spec | `specs/001-auth-rbac/spec.md`（Approved v3，冻结） |
| 日期 | 2026-12-25 |
| 规范 | `specs/000-constitution.md` v1.1、`docs/development-standards.md` |
| 目标 | 按 tasks.md 顺序实现后端（FastAPI）+ 前端（Vue 3），AC-01~AC-64 全部可验证 |

---

## 1. 依赖与版本策略

**后端**（`backend/pyproject.toml`，Python 3.13）
- 运行依赖：`fastapi`、`uvicorn[standard]`、`sqlalchemy>=2.0`、`alembic`、`pydantic>=2.7`、`pydantic-settings`、`PyJWT`、`argon2-cffi`、`cryptography`、`pyotp`、`python-multipart`（非必需，可略）
- 开发依赖：`pytest`、`httpx`（TestClient 依赖）、`ruff`
- 首次安装时用 `pip install -e ".[dev]"` 锁定到 `pyproject.toml`；不引入 passlib/bcrypt。

**前端**（`frontend/package.json`，Node 22）
- 运行依赖：`vue`、`vue-router`、`pinia`、`element-plus`、`axios`、`qrcode`
- 开发依赖：`typescript`、`vite`、`@vitejs/plugin-vue`、`vue-tsc`、`@types/node`、`@types/qrcode`
- Vite 端口 5173，proxy `/api` → `http://127.0.0.1:8000`；**不引入任何加密库**（Web Crypto 原生）。

---

## 2. 后端结构与文件清单

```
backend/
├── pyproject.toml  .env.example  alembic.ini
├── alembic/env.py  alembic/versions/0001_init_auth_rbac.py
├── app/
│   ├── main.py                 # create_app、lifespan(迁移→种子→密钥)、异常处理器、CORS、路由注册
│   ├── core/
│   │   ├── config.py           # Settings(pydantic-settings) + get_settings()
│   │   ├── clock.py            # now()/now_ms() 返回 UTC，可被测试 monkeypatch
│   │   ├── exceptions.py       # AppError + 错误码常量（含 1007）+ 文案常量
│   │   ├── response.py         # ok(data) → {code:0,message:"success",data}；page()
│   │   ├── permissions.py      # InterfaceDef、PERMISSION_CATALOG（15 项，2 模块）、keys()、grouped()
│   │   ├── crypto.py           # RsaKeyring（key_id/私钥/公钥、加解密信封）、NonceStore、decrypt_credential()、
│   │   │                       # TotpCipher（AES-256-GCM encrypt/decrypt）、PasswordHasher 封装（Argon2id + dummy）
│   │   ├── security.py         # create_access_token / create_mfa_token / decode_token（PyJWT HS256）
│   │   └── deps.py             # get_db、get_current_admin、require_perm(key)、get_optional_actor
│   ├── db/session.py           # engine、SessionLocal、get_db（SQLite check_same_thread=False）
│   ├── models/__init__.py      # Base + 导出 Role/RolePermission/AdminUser/AuditLog
│   ├── schemas/
│   │   ├── common.py           # ApiModel（camel alias + extra=forbid + strip）、PageMeta
│   │   ├── auth.py             # LoginRequest、MfaVerifyRequest、ChangePasswordRequest、用户/Me 输出模型
│   │   ├── admin.py            # AdminListQuery、CreateAdminRequest、UpdateAdminRequest、RoleBindRequest、ResetPasswordRequest、AdminItem
│   │   ├── role.py             # RoleCreateRequest、RoleUpdateRequest、RoleItem、PermissionGroup
│   │   └── permission.py
│   ├── services/
│   │   ├── auth_service.py     # login、mfa_verify、setup、改密、me 组装、令牌一次性/失败计数（内存 store）
│   │   ├── admin_service.py    # 列表/新增/改显示名/改绑角色/启停/删除/重置密码/解锁/重置TOTP + 保护规则
│   │   └── role_service.py     # 列表/新增/修改/删除 + 内置保护 + 默认角色唯一性
│   ├── audit.py                # record(action, actor_type, ...)：独立 Session，异常不外抛
│   └── api/
│       ├── health.py auth.py admins.py roles.py permissions.py
└── tests/
    ├── conftest.py             # 临时 SQLite、依赖覆盖、seed、RSA/密钥 fixture、信封构造 helper、冻结时钟
    ├── test_001_crypto_unit.py     # AC-43/45/46/47/49/51/52/53/54 单元+接口级
    ├── test_001_auth_login.py      # AC-01~AC-09、AC-43~AC-50（登录路径）
    ├── test_001_auth_mfa.py        # AC-10~AC-17
    ├── test_001_auth_me_password.py# AC-18~AC-22
    ├── test_001_admins.py          # AC-23~AC-34
    ├── test_001_roles.py           # AC-35~AC-42
    └── test_001_audit_seed.py      # 种子幂等、审计落库、敏感字段不落审计
```

### 关键设计决策

1. **配置**（`core/config.py`）：字段全大写映射环境变量——`DATABASE_URL`（默认 `sqlite:///./mdm.db`）、`JWT_SECRET`（默认仅本地演示值）、`ACCESS_TOKEN_EXPIRE_MINUTES=480`、`MFA_TOKEN_EXPIRE_SECONDS=300`、`SEED_DEMO_ACCOUNTS=true`、`ARGON2_MEMORY_COST=65536`、`ARGON2_TIME_COST=3`、`ARGON2_PARALLELISM=4`、`TOTP_ENC_KEY=""`（空 → 开发默认 32 字节 base64 并日志告警）、`RSA_PRIVATE_KEY_PEM=""`、`RSA_PUBLIC_KEY_PEM=""`、`RSA_KEY_BITS=2048`、`CREDENTIAL_TS_SKEW_SECONDS=120`、`CREDENTIAL_NONCE_TTL_SECONDS=600`、`CORS_ORIGINS="http://localhost:5173,http://127.0.0.1:5173"`。非法 PEM / 非法 TOTP_ENC_KEY（非 32 字节）→ 启动失败（`ValueError`）。
2. **密钥与状态单例**：`core/crypto.py` 暴露 `AppCrypto` 容器（`rsa: RsaKeyring`、`nonces: NonceStore`、`totp: TotpCipher`、`mfa_one_time: OneTimeJtiStore`、`mfa_attempts: dict[jti, int]`），在 `create_app()` 启动时按 Settings 构建并挂到 `app.state.crypto`，依赖通过 `request.app.state.crypto` 获取；测试可用 `create_app(settings)` 构建独立实例，避免全局污染。
3. **加密信封**（`core/crypto.py`）：
   - `RsaKeyring(key_pem|None, bits)`：`key_id = sha256(public_der)[:16].hex()`；`decrypt(ciphertext_b64) -> bytes`。
   - `decrypt_credential(crypto, cipher: str, purpose: PasswordPurpose, now_ms: int) -> str`：严格 Base64（`binascii`/validate）→ 长度上限 512 字符 → RSA-OAEP(MGF1-SHA256,SHA-256) 解密 → ≤1024 字节 → `json.loads` 且为 dict → `purpose/password/ts/nonce` 类型校验 → `abs(now-ts) <= skew*1000` → `nonces.consume(nonce, ttl)`；任一失败抛 `AppError(1007)`。
   - 业务层拿到明文 `password` 后立即使用，不落日志。
   - `PasswordPurpose` 枚举：`LOGIN / CREATE_ADMIN / RESET_PASSWORD / CHANGE_PASSWORD`。
   - 注意：`PUT /api/auth/me/password` 两个信封按 `currentPasswordCipher` → `newPasswordCipher` 顺序依次校验、各自消费 nonce；任一失败 1007。
4. **Argon2id**：`PasswordHasher(time_cost=settings.argon2_time_cost, memory_cost=..., parallelism=..., hash_len=32, salt_len=16)`；`hash()` 输出标准 PHC 串；`verify()` 捕获 `VerifyMismatchError/InvalidHashError` 返回 False；`dummy_verify()` 用启动时生成一次的固定 dummy hash 做一次 verify。
5. **JWT**：HS256；access payload `{sub(str), pv(int), scope:"access", exp, iat, jti}`；mfa payload `{sub, pv, scope:"mfa_setup"|"mfa_verify", exp, iat, jti}`；`decode_token(token, expected_scopes)` 校验签名/过期/scope，失败统一抛 `AppError(1002, "验证已失效，请重新登录")`（对 `/api/auth/*` 的 mfa/verify）或 `「未认证或凭证无效」`/`「登录已失效，请重新登录」`（受保护端点，按 spec AC-34 文案）。
6. **一次性 mfaToken / 失败计数**：内存 `used_jti: dict[jti, exp]`；`attempts[jti]` 计数，成功或达 5 次即加入 used；解锁过期（>5 分钟）清理由访问时惰性清理完成。
7. **权限校验依赖**：`require_perm("GET /api/admins")` 返回依赖函数：`current = get_current_admin` → 取 `current.role` + 其 `role_permission` 实时查库 → `role.is_admin` 或 key ∈ 集合 → 放行，否则 `audit.record(ACCESS_DENIED, ...)` 后抛 `AppError(1003, "无权限")`。公开/基础端点不加该依赖；`/api/auth/public-key` 不在目录也不鉴权。
8. **异常处理**（`main.py`）：`AppError` → `JSONResponse(status, {code,message,data:None})`；`RequestValidationError` → 422 `{code:1001, message:"参数校验失败", data:{errors:[{field,message}]}}`（field 用 alias 名，不回显输入值）；`StarletteHTTPException` 404 → 1004、405 → 1001；未捕获 `Exception` → 500 `{code:5000, message:"服务器内部错误"}` 并 `logger.exception`。
9. **种子数据**（lifespan）：`upgrade head`（Alembic `command.upgrade(cfg,"head")`）→ 若无「管理员/默认角色」则建；若 `SEED_DEMO_ACCOUNTS` 且无 `admin` 则建（Argon2id 哈希 `Admin@12345`）。全部按唯一键幂等。
10. **迁移** `0001_init_auth_rbac`：四张表 + 索引（`admin_user.role_id`、`audit_log.created_at/actor_username/action`），`downgrade()` 反向 drop。
11. **测试夹具**：session 级生成 2048 位 RSA 密钥对供全部用例使用（或每次 app 构建用同一测试密钥对），每个测试函数新建临时 SQLite 文件 + `Base.metadata.create_all` + 覆盖 `get_db` + 手动 seed + `create_app(test_settings)`；`ARGON2_*` 在 conftest 设低值（`8192,1,1`），仅 `test_001_crypto_unit.py::test_ac51_argon2id_default_params_format` 用默认参数构造单独 hasher 验证格式；`totp` 用 `pyotp.TOTP(secret).at(step*30)` 生成码并按需 patch `clock.now` 推进步长；信封 helper `make_envelope(crypto/purpose/password, ts=None, nonce=None)` 用公钥加密。

---

## 3. 前端结构与文件清单

```
frontend/
├── package.json  vite.config.ts  tsconfig.json  tsconfig.node.json  index.html  env.d.ts
└── src/
    ├── main.ts  App.vue  assets/styles/main.css
    ├── types/index.ts            # UserInfo/RoleItem/AdminItem/PermissionGroup/PasswordPurpose/ApiResponse 等
    ├── utils/crypto.ts           # getPublicKey / encryptCredential / withCredentialRetry（唯一加密入口）
    ├── utils/format.ts           # UTC 时间展示
    ├── api/http.ts               # axios 实例 + 拦截器（Bearer、解包、401 跳登录、ApiError 携带 code）
    ├── api/auth.ts  api/admins.ts  api/roles.ts  api/permissions.ts
    ├── stores/auth.ts            # token(localStorage)/user/permissions；login/fetchMe/logout/hasPerm
    ├── router/index.ts           # 路由表 + beforeEach（登录/权限守卫）
    ├── layouts/AppLayout.vue     # 侧边菜单（按权限渲染）+ 顶栏（用户名/角色/改密/退出）
    ├── components/ChangePasswordDialog.vue
    ├── components/PermissionTree.vue      # 角色权限勾选（分组全选+全选）
    ├── views/LoginView.vue       # 两步登录 + TOTP_SETUP 二维码（qrcode 本地生成）+ 手动密钥
    ├── views/OverviewView.vue    # 欢迎语、账号与角色、权限数、占位
    ├── views/AdminsView.vue      # 列表/搜索/分页/新增/编辑/改绑/启停/删除/重置密码/解锁/重置TOTP
    └── views/RolesView.vue       # 角色列表/新增/编辑（含权限树）/删除
```

**流程要点**
- `crypto.ts`：`getPublicKey(force=false)` 缓存 `{keyId, publicKey}`；`encryptCredential(purpose, password)`：`crypto.getRandomValues(new Uint8Array(16))` → base64url nonce → JSON `{purpose, password, ts: Date.now(), nonce}` → `importKey("spki", ..., RSA-OAEP/SHA-256)` → `encrypt` → Base64；`withCredentialRetry(fn)` 捕获 `err.code===1007` → `getPublicKey(true)` → 重试一次，仍失败抛给页面提示；检测 `isSecureContext && crypto.subtle`。
- `http.ts`：响应 `code!==0` reject `ApiError(code, message)`；401 时若当前不在 `/login` 清 authStore 并 `router.push('/login')`（登录/mfa 接口用 `skipAuthRedirect` 配置跳过）；不做 1007 自动重试（交给 withCredentialRetry）。
- `auth.ts`（store）：`login(credential)` → 保存 mfaToken 返回 step；`verifyMfa(code)` → 存 accessToken → `fetchMe()`；`hasPerm(key) = user?.role.isAdmin || permissions.includes(key)`。
- LoginView：step 1 表单（用户名/密码，提交前清空密码 ref）→ `encryptCredential("LOGIN", pw)` → `withCredentialRetry`；step=TOTP_SETUP 用 `QRCode.toDataURL(otpauthUri)` 展示二维码 + `secret` 复制按钮；step=TOTP_REQUIRED 仅验证码输入；「返回上一步」重置状态；成功后跳 `redirect || /overview`。
- AdminsView 新增/重置密码对话框：输入明文只在本地 ref，提交前 `encryptCredential("CREATE_ADMIN"|"RESET_PASSWORD", pw)`，提交后清空；新增角色下拉默认选 `isDefault` 项，角色项带「管理员/默认」徽标。
- RolesView 权限树数据来自 `GET /api/permissions`（按模块分组），管理员角色按钮禁用；默认角色可编辑不可删；自己无 `GET /api/roles` 权限时菜单不显示。

---

## 4. 实现顺序

1. 后端骨架：pyproject、config、db、models、迁移、异常/响应、health。
2. 安全原语：Argon2id、RSA 信封、AES-GCM TOTP 密钥、JWT、权限目录 → 单测。
3. 认证服务与路由（public-key、login、mfa/verify、me、me/password）→ AC-01~22、43~54 测试。
4. 管理员与角色服务/路由（admins、roles、permissions）→ AC-23~42 测试。
5. 种子、启动链路、审计断言 → 全量 pytest + ruff。
6. 前端脚手架、types、crypto、http、api、store、router → type-check。
7. 页面（Login/AppLayout/Overview/Admins/Roles/改密弹窗）→ build。
8. 启动前后端实测（curl/浏览器）→ 产出 `docs/verification/001-auth-rbac.md`，更新 README、`.env.example`、backlog 状态。

---

## 5. AC 覆盖矩阵（测试归属）

> 函数名按 `specs/001-auth-rbac/spec.md` 的 AC 编号逐条对齐（已按 QA 验收 P1 修正管理员段、角色段 AC-36/37、AC-46/49、AC-52/53 错位）；`pytest --collect-only -q` 可自动核对 54 条后端 AC 无遗漏、无重号。

| AC | 测试文件 | 用例函数名 | 类型 |
|---|---|---|---|
| AC-01 | `test_001_auth_login.py` | `test_ac01_login_after_bind_returns_totp_required`, `test_ac01_login_totp_required` | 接口/单元 |
| AC-02 | `test_001_auth_login.py` | `test_ac02_login_wrong_password` | 接口/单元 |
| AC-03 | `test_001_auth_login.py` | `test_ac03_login_unknown_username` | 接口/单元 |
| AC-04 | `test_001_auth_login.py` | `test_ac04_login_lockout_after_five_failures` | 接口/单元 |
| AC-05 | `test_001_auth_login.py` | `test_ac05_login_locked_ignores_correct_password` | 接口/单元 |
| AC-06 | `test_001_auth_login.py` | `test_ac06_login_lock_expires_and_resets_counter` | 接口/单元 |
| AC-07 | `test_001_auth_login.py` | `test_ac07_login_disabled_account` | 接口/单元 |
| AC-08 | `test_001_auth_mfa.py` | `test_ac08_mfa_verify_success` | 接口/单元 |
| AC-09 | `test_001_auth_login.py` | `test_ac09_login_totp_setup` | 接口/单元 |
| AC-10 | `test_001_auth_login.py` | `test_ac10_otpauth_uri_format` | 接口/单元 |
| AC-11 | `test_001_auth_mfa.py` | `test_ac11_mfa_setup_binds_totp` | 接口/单元 |
| AC-12 | `test_001_auth_mfa.py` | `test_ac12_mfa_setup_wrong_code`（含 P2-4 非 6 位 code → 422/1001 口径断言） | 接口/单元 |
| AC-13 | `test_001_auth_mfa.py` | `test_ac13_mfa_token_expired` | 接口/单元 |
| AC-14 | `test_001_auth_mfa.py` | `test_ac14_mfa_token_single_use` | 接口/单元 |
| AC-15 | `test_001_auth_mfa.py` | `test_ac15_mfa_token_burned_after_five_wrong_codes` | 接口/单元 |
| AC-16 | `test_001_auth_mfa.py` | `test_ac16_totp_step_replay_rejected` | 接口/单元 |
| AC-17 | `test_001_auth_mfa.py` | `test_ac17_scope_separation`（含 P2-5 文案断言） | 接口/单元 |
| AC-18 | `test_001_auth_me_password.py` | `test_ac18_change_password_wrong_current` | 接口/单元 |
| AC-19 | `test_001_auth_me_password.py` | `test_ac19_change_password_rule_violations` | 接口/单元 |
| AC-20 | `test_001_auth_me_password.py` | `test_ac20_change_password_success` | 接口/单元 |
| AC-21 | `test_001_auth_me_password.py` | `test_ac21_me_shape_no_secret` | 接口/单元 |
| AC-22 | `test_001_auth_me_password.py` | `test_ac22_me_permissions` | 接口/单元 |
| AC-23 | `test_001_admins.py`, `test_001_qa_extra.py` | `test_ac23_list_admins_pagination_validation`, `test_ac23_list_admins_paging_and_keyword_edges`, `test_ac23_list_admins` | 接口/单元 |
| AC-24 | `test_001_admins.py` | `test_ac24_create_admin` | 接口/单元 |
| AC-25 | `test_001_admins.py` | `test_ac25_update_admin_display_name` | 接口/单元 |
| AC-26 | `test_001_admins.py` | `test_ac26_change_admin_role` | 接口/单元 |
| AC-27 | `test_001_admins.py` | `test_ac27_disable_admin` | 接口/单元 |
| AC-28 | `test_001_admins.py` | `test_ac28_enable_admin_idempotent` | 接口/单元 |
| AC-29 | `test_001_admins.py` | `test_ac29_delete_admin` | 接口/单元 |
| AC-30 | `test_001_admins.py` | `test_ac30_reset_password` | 接口/单元 |
| AC-31 | `test_001_admins.py` | `test_ac31_unlock_admin` | 接口/单元 |
| AC-32 | `test_001_admins.py` | `test_ac32_reset_totp` | 接口/单元 |
| AC-33 | `test_001_admins.py` | `test_ac33_access_denied_audit` | 接口/单元 |
| AC-34 | `test_001_qa_extra.py`, `test_001_admins.py` | `test_ac34_disabled_account_rejected_after_disable`, `test_ac34_unauthorized_cases` | 接口/单元 |
| AC-35 | `test_001_roles.py` | `test_ac35_permissions_catalog` | 接口/单元 |
| AC-36 | `test_001_roles.py` | `test_ac36_list_roles` | 接口/单元 |
| AC-37 | `test_001_roles.py` | `test_ac37_create_role` | 接口/单元 |
| AC-38 | `test_001_roles.py` | `test_ac38_admin_role_immutable`, `test_ac38_update_role` | 接口/单元 |
| AC-39 | `test_001_roles.py` | `test_ac39_delete_role` | 接口/单元 |
| AC-40 | `test_001_roles.py` | `test_ac40_default_role_editable` | 接口/单元 |
| AC-41 | `test_001_roles.py` | `test_ac41_admin_role_all_permissions` | 接口/单元 |
| AC-42 | `test_001_roles.py` | `test_ac42_default_role_when_role_omitted` | 接口/单元 |
| AC-43 | `test_001_crypto_unit.py` | `test_ac43_public_key_endpoint` | 接口/单元 |
| AC-44 | `test_001_crypto_unit.py` | `test_ac44_valid_envelope_roundtrip` | 接口/单元 |
| AC-45 | `test_001_crypto_unit.py`, `test_001_auth_login.py` | `test_ac45_envelope_invalid_branches_raise_1007`, `test_ac45_invalid_credential_no_failure_count`, `test_ac45_login_invalid_envelope_returns_1007`, `test_ac45_oversized_cipher_rejected` | 接口/单元 |
| AC-46 | `test_001_auth_login.py` | `test_ac46_ts_skew_rejected` | 接口/单元 |
| AC-47 | `test_001_auth_login.py`, `test_001_crypto_unit.py` | `test_ac47_nonce_consumed_even_on_wrong_password`, `test_ac47_nonce_replay_rejected`, `test_ac47_nonce_store_ttl_and_capacity` | 接口/单元 |
| AC-48 | `test_001_qa_extra.py`, `test_001_auth_login.py` | `test_ac48_missing_cipher_fields_rejected`, `test_ac48_plaintext_password_fields_rejected` | 接口/单元 |
| AC-49 | `test_001_auth_login.py` | `test_ac49_purpose_mismatch_rejected` | 接口/单元 |
| AC-50 | `test_001_auth_me_password.py` | `test_ac50_change_password_envelope_purpose_and_nonce` | 接口/单元 |
| AC-51 | `test_001_crypto_unit.py` | `test_ac51_argon2id_default_params_format` | 接口/单元 |
| AC-52 | `test_001_qa_extra.py` | `test_ac52_unknown_username_runs_dummy_verify` | 接口/单元 |
| AC-53 | `test_001_crypto_unit.py` | `test_ac53_totp_secret_encrypted_not_plaintext`, `test_ac53_unreadable_totp_secret_treated_as_unbound` | 接口/单元 |
| AC-54 | `test_001_crypto_unit.py` | `test_ac54_keys_from_env` | 接口/单元 |
| AC-55~AC-64 | 前端手工/截图 + DevTools 抓包（验证记录）；能自动化的做 type-check/build | — | 前端 |

> 说明：spec 中 AC 编号在各测试文件中用「函数名 `test_ac<编号>_...`」一一对应，同名 AC 的多个用例均覆盖同一 AC 的不同分支（按 spec 编号无错位）。

---

## 6. 风险与应对

| 风险 | 应对 |
|---|---|
| Argon2id 默认参数（64MB×3）测试慢 | 测试用低参数 env；保留 1 条默认参数格式断言 |
| 同一测试文件多个 app 实例导致内存 store 共享 | `AppCrypto` 挂 `app.state`，每个 app 独立；conftest 每个测试新建 app |
| TestClient 与 lifespan（自动迁移/种子）冲突 | 测试用 `create_app(settings, run_lifespan_side_effects=False)` 或直接在 fixture 中 create_all+seed，不依赖默认 DB；另留一条迁移升级/降级测试用独立临时文件 |
| 时间相关用例不稳定（锁定到期、ts 超窗、TOTP 步长） | 统一走 `clock.now()` / `clock.now_ms()`，测试 monkeypatch |
| 前端 `qrcode` 类型缺失 / `crypto.subtle` 非安全上下文 | 安装 `@types/qrcode`；dev 用 localhost；别处不访问 |
| SQLite 多线程（TestClient 线程池） | engine `connect_args={"check_same_thread": False}` |
| Pydantic camelCase 与 `extra="forbid"` 明文 password 拒绝 | 统一 `ApiModel`，请求模型字段只用 camel 别名；测试直接发 `{"password": ...}` 断言 422/1001 |
| 注册/审计细节遗漏 | 按 spec §10 表逐条写审计断言（test_001_audit_seed.py） |
