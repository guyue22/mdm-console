# 001 认证与角色权限 — 规格说明书（Spec）

| 项 | 内容 |
|---|---|
| Feature ID | 001-auth-rbac |
| 状态 | **Approved（v3 冻结，2026-12-25；后续变更须版本 +1 并说明原因）** |
| 日期 | 2026-12-25 |
| 版本 | v3：在 v2 基础上增加**账号密码加密处理**（存储 Argon2id、TOTP 密钥 AES-256-GCM、传输 RSA-2048 OAEP + 时间戳/nonce 防重放，覆盖全部密码提交接口）；v2：动态角色 · 按接口授权（v1 固定三级角色已作废） |
| 依赖 | `specs/000-constitution.md` |
| 需求来源 | `docs/01-requirements-analysis.md`：显性需求「管理员权限和操作日志」；盲区 D1（权限粒度）、D3（审计可追溯）、D6（后台自身安全） |
| 下游 | 确认后：`plan.md` → `tasks.md` → 实现 → `docs/verification/001-auth-rbac.md` |

---

## 1. 背景与目标

管理后台需要可信的身份底座与灵活的权限模型。本 feature 交付：管理员登录（密码 + TOTP 双因素）、**动态角色 + 接口级权限授权**、管理员账号全生命周期管理、本人改密、**账号密码的存储与传输加密**，以及审计埋点。它是后续所有 feature 的入口与权限基础。

## 2. 范围

### 2.1 In scope
- FastAPI 项目骨架：配置、统一响应/错误码/异常处理、OpenAPI、健康检查、CORS、SQLite + Alembic 迁移
- 表：`role`、`role_permission`、`admin_user`、`audit_log`（001 只写入审计，不做查询界面）
- 登录两步式流程：用户名密码 → TOTP（未绑定则强制首次绑定）
- JWT（access / mfa 两类 scope）、`auth_version` 即时吊销
- 登录失败计数与锁定（5 次 / 15 分钟）、解锁（到期自动 / 管理员手动）
- **角色与接口权限管理**：接口权限清单、角色增删改查、角色绑定多个接口、内置「管理员」「默认角色」保护规则
- **账号与角色**：账号单角色；创建账号默认给「默认角色」；改绑角色即时生效；管理员管理（列表/搜索/分页、新增、编辑、改绑角色、启停、删除、重置密码、解锁、重置 TOTP）
- 修改本人密码
- **账号密码加密**：
  - 存储：密码 Argon2id 哈希（每密码独立随机盐）；TOTP 密钥 AES-256-GCM 加密落库
  - 传输：密码提交走 RSA-2048 OAEP(SHA-256) 加密信封（含 `purpose` / `ts` / `nonce` 防重放），服务端拒绝明文密码字段；覆盖 登录 / 新增管理员 / 重置密码 / 修改本人密码 全部 4 个密码提交接口
  - 新增公开端点 `GET /api/auth/public-key`，及错误码 `1007`（加密凭证无效或已过期）
- 前端：登录页（含 TOTP 绑定二维码）、主布局 + 按权限渲染的菜单、路由守卫与权限守卫、账号管理页、角色管理页（接口权限按模块勾选）、修改密码弹窗、401/403 统一处理、**前端加密工具（Web Crypto，无三方加密库）**
- 种子数据：内置角色 2 个 + 1 个管理员账号

### 2.2 Out of scope（001 不做）
- 固定三级角色（v1 方案已废弃）、账号多角色、自定义权限点/权限组
- 自助注册、找回密码、TOTP 恢复码（账号由管理员创建；TOTP 丢失由管理员重置）
- LDAP/AD/SSO、多租户
- 审计日志查询页、哈希链、导出、校验（→ 007）
- 任何设备/分组/策略等业务功能（→ 002+）
- 生产级部署（HTTPS 终止、反向代理、密钥托管、HSM/KMS、多公钥并存/密钥轮换管理）——README 中注明
- 传输加密的防重放 nonce 跨实例共享（001 单实例内存存储，重启清零）

## 3. 角色与授权模型（动态角色 · 按接口授权）

### 3.1 三类端点

| 类别 | 端点 | 校验方式 |
|---|---|---|
| 公开 | `GET /api/health`、`GET /api/auth/public-key`、`POST /api/auth/login`、`POST /api/auth/mfa/verify` | 无需 token |
| 登录即可（基础） | `GET /api/auth/me`、`PUT /api/auth/me/password` | 只需有效 access JWT，不绑定权限 |
| 受保护（按接口授权） | 其余全部端点，登记在接口权限清单中 | access JWT + 账号角色拥有该「权限键」；或角色 `is_admin=1`（全权限） |

### 3.2 接口权限清单（001 共 15 项，按模块分组）

权限键 = `METHOD 路径模板`（路径模板与后端路由定义一致）。

| 模块 | 权限键 | 说明 |
|---|---|---|
| 角色与权限 | `GET /api/permissions` | 查看接口权限清单 |
| 角色与权限 | `GET /api/roles` | 查看角色列表 |
| 角色与权限 | `POST /api/roles` | 新增角色 |
| 角色与权限 | `PUT /api/roles/{id}` | 修改角色（名称 / 描述 / 接口权限） |
| 角色与权限 | `DELETE /api/roles/{id}` | 删除角色 |
| 管理员管理 | `GET /api/admins` | 查看管理员列表 |
| 管理员管理 | `POST /api/admins` | 新增管理员 |
| 管理员管理 | `PUT /api/admins/{id}` | 修改管理员（显示名） |
| 管理员管理 | `PUT /api/admins/{id}/role` | 改绑管理员角色 |
| 管理员管理 | `POST /api/admins/{id}/enable` | 启用管理员 |
| 管理员管理 | `POST /api/admins/{id}/disable` | 禁用管理员 |
| 管理员管理 | `DELETE /api/admins/{id}` | 删除管理员 |
| 管理员管理 | `POST /api/admins/{id}/reset-password` | 重置管理员密码 |
| 管理员管理 | `POST /api/admins/{id}/unlock` | 解锁管理员 |
| 管理员管理 | `POST /api/admins/{id}/reset-totp` | 重置管理员 TOTP 绑定 |

> 后续 feature（002+）新增受保护接口时，把接口追加进清单（代码中的权限目录），无需改表结构。
> 公开端点（含新增的 `GET /api/auth/public-key`）与基础端点不进入权限清单、不可被授权。

### 3.3 角色

- 角色字段：`id`、`name`（唯一，1–30 字符）、`description`、`is_builtin`、`is_admin`、`is_default`、`created_at`、`updated_at`。
- 角色通过 `role_permission` 绑定 0..N 个权限键。
- **内置角色（用标志位判断，不依赖名称）**：

| 角色 | 标志 | 保护规则 |
|---|---|---|
| 管理员 | `is_builtin=1, is_admin=1` | 不可删除、不可修改；永远拥有全部接口权限（不依赖逐条绑定）；显示名固定为「管理员」 |
| 默认角色 | `is_builtin=1, is_default=1` | 不可删除；名称、描述、接口权限可由管理员调整；初始权限为空；系统始终有且仅有一个默认角色 |

- **自定义角色**：管理员创建，可改可删；删除前必须没有账号绑定。
- **账号 ↔ 角色：单角色**（`admin_user.role_id` 外键，非空）。新建账号未指定 `roleId` 时自动绑定「默认角色」。
- **授权判定（每次请求实时查库）**：账号 ACTIVE 且 token 有效 → 取账号角色 → 若 `role.is_admin=1` 放行；否则要求 `权限键 ∈ 该角色的 role_permission`。角色权限或账号角色变更**即时生效**，无需重新登录、不改 `auth_version`。
- 无权限访问 → 403 `code=1003`「无权限」并写审计 `ACCESS_DENIED`。

### 3.4 账号保护规则

- 不可删除自己、不可禁用自己、不可修改自己的角色（→ 400 `code=1006`）。
- 不可使系统失去最后一个 **ACTIVE 且角色为「管理员」** 的账号：对这样的最后一个账号，禁止删除、禁用、改绑角色（→ 400 `code=1006`）。
- 管理员角色不可被修改/删除，因此不存在「管理员角色被清空权限」的路径。

## 4. 需求澄清记录

| 时间 | 问题 | 结论 |
|---|---|---|
| 2026-12-25 | 登录安全程度 | 基础安全包（密码哈希 + JWT 过期 + 失败锁定 + 改密）**再加 TOTP 双因素**；原 BCrypt 由下条 Argon2id 取代 |
| 2026-12-25 | 管理员管理范围 | 完整管理：列表、新增、编辑、启用/禁用、删除、重置密码、手动解锁（+ 重置 TOTP，属双因素配套） |
| 2026-12-25 | 审计日志 | 001 先建表并写入；查询、哈希链、导出留给 007 |
| 2026-12-25 | 角色模型（初版） | 固定三级角色（SUPER_ADMIN / OPERATOR / AUDITOR）—— **已废弃** |
| 2026-12-25 | 角色模型（修订，取代上条） | **动态角色、角色绑定多个接口、按接口直接授权**；账号单角色；创建账号时给默认角色；内置「管理员」全权限且与「默认角色」均不可删除；管理员可增删改查角色、并改绑用户角色 |
| 2026-12-25 | 账号角色数量 | 单角色（一个账号一个角色，换角色=改绑） |
| 2026-12-25 | 「初始注册给默认角色」场景 | 管理员创建账号时默认选中「默认角色」，可当场改选其他角色（不做公开自助注册） |
| 2026-12-25 | 内置角色保护 | 管理员：不可删、不可改、全权限；默认角色：不可删，名称与接口权限可调；系统始终有且仅有一个默认角色 |
| 2026-12-25 | 权限粒度 | 按接口直接授权（权限 = 方法 + 路径模板，如 `GET /api/admins`） |
| 2026-12-25 | 账号密码加密（1）范围 | **存储 + 传输都做** |
| 2026-12-25 | 账号密码加密（2）存储哈希算法 | **Argon2id**（argon2-cffi），替代原 bcrypt 方案；TOTP 密钥同步改为 AES-256-GCM 密文落库 |
| 2026-12-25 | 账号密码加密（3）传输方案 | **RSA-2048 OAEP(SHA-256) 加密信封 + 时间戳 / nonce 防重放**；前端用浏览器 Web Crypto 实现，不引三方加密库 |
| 2026-12-25 | 账号密码加密（4）覆盖范围 | **所有密码提交接口**：`POST /api/auth/login`、`POST /api/admins`、`POST /api/admins/{id}/reset-password`、`PUT /api/auth/me/password`；服务端拒绝明文 `password` 字段 |

其余未单独问到的细则见 §14「开放问题」，已给默认值。待改进优化点（A~G 盲区 + H 组高并发/可扩展部署项）统一登记在 `specs/backlog.md` 台账，本 feature 已覆盖项见该表（D1 权限粒度、D6 后台自身安全、B16/B17 部分）；单实例演示定位与 H1~H10 生产改造点见该表 §五。

## 5. 用户故事与验收标准

> Given / When / Then 表述；AC 编号在实现与测试中一一对应（后端 AC-01~AC-54，前端 AC-55~AC-64）。

### US-01 密码登录（已绑定 TOTP 的账号）
作为管理员，我用用户名和密码登录，系统要求我再输入 TOTP 验证码后才允许进入。密码经前端加密后以加密信封 `credential` 提交（见 §8.3）。

- **AC-01** Given 账号已绑定 TOTP 且状态 ACTIVE，When 提交正确的用户名 + 有效 LOGIN 加密凭证，Then 返回 200 `code=0`，`data = { step: "TOTP_REQUIRED", mfaToken, expiresIn: 300 }`，**不返回 accessToken**。
- **AC-02** Given 账号存在，When 提交错误密码（加密信封内 password 错误，信封本身有效），Then 返回 401 `code=1002`，message 为「用户名或密码错误」，`failed_login_count +1`。
- **AC-03** Given 用户名不存在，When 提交任意有效 LOGIN 加密凭证，Then 返回与 AC-02 **完全相同的响应**（状态码/code/message），且服务端仍执行一次 dummy Argon2id 校验（防计时枚举）。
- **AC-04** Given 账号已累计 4 次密码错误，When 第 5 次仍错误，Then 账号被锁定 15 分钟（写入 `locked_until`）；写审计 `AUTH_LOGIN_FAILED` 与 `AUTH_LOGIN_LOCKED`。
- **AC-05** Given 账号处于锁定期，When 提交**正确**密码，Then 返回 401 `code=1002`「用户名或密码错误」（与密码错一致，不泄露锁定状态），且不增加计数。
- **AC-06** Given 锁定已到期，When 提交正确密码，Then 正常进入下一步，并把 `failed_login_count` 清零。
- **AC-07** Given 账号被禁用（DISABLED）且密码正确，Then 返回 401 `code=1002`，message 为「账号已被禁用」；写审计 `AUTH_LOGIN_FAILED`（detail 含 reason=ACCOUNT_DISABLED）。
- **AC-08** Given 已进入 `TOTP_REQUIRED` 步骤，When 用有效 mfaToken + 正确 6 位码调用 `/api/auth/mfa/verify`，Then 返回 200 `{ accessToken, tokenType: "Bearer", expiresIn: 28800, user }`；更新 `last_login_at`、`last_totp_step`；写审计 `AUTH_LOGIN_SUCCESS`。

### US-02 首次登录强制绑定 TOTP

- **AC-09** Given 账号未绑定 TOTP 且密码正确，When 登录，Then 返回 200 `data = { step: "TOTP_SETUP", mfaToken, otpauthUri, secret, expiresIn: 300 }`，不返回 accessToken。
- **AC-10** `otpauthUri` 形如 `otpauth://totp/MDM%20Console:<username>?secret=<BASE32>&issuer=MDM%20Console&algorithm=SHA1&digits=6&period=30`。
- **AC-11** Given `TOTP_SETUP` 步骤，When 提交正确的 6 位码，Then 绑定成功（写 `totp_bound_at`），返回 accessToken + user；写审计 `AUTH_TOTP_ENROLLED`。
- **AC-12** Given `TOTP_SETUP` 步骤，When 提交错误码，Then 401 `code=1002`「验证码错误或已过期」；写审计 `AUTH_TOTP_FAILED`；不完成绑定。
- **AC-13** Given mfaToken 过期（>5 分钟）/ 被篡改 / 用 accessToken 冒充，When 调用 verify，Then 401 `code=1002`「验证已失效，请重新登录」。
- **AC-14** Given 一个 mfaToken 已成功换取过 accessToken，When 再次使用该 mfaToken，Then 401「验证已失效，请重新登录」（一次性）。
- **AC-15** Given 同一 mfaToken 连续 5 次验证码错误，When 第 6 次调用 verify，Then 401「验证已失效，请重新登录」（该 mfaToken 作废）。
- **AC-16** Given 某 30 秒步长的验证码已成功使用一次，When 同一步长内再次提交同一码，Then 拒绝（401「验证码错误或已过期」），防重放。
- **AC-17** Given 只持有 mfaToken，When 访问任意受保护接口（如 `/api/auth/me`），Then 401 `code=1002`（scope 校验不通过）。

### US-03 修改本人密码

- **AC-18** When 旧密码错误（信封有效、currentPassword 解密后不匹配），Then 400 `code=1006`「当前密码不正确」，不修改。
- **AC-19** When 新密码不满足规则（8–64 位、至少含一个字母和一个数字、不得与旧密码相同 / 不得与用户名相同），Then 422 `code=1001`，不修改。
- **AC-20** When 修改成功，Then 200 `code=0`；`auth_version +1`；旧 accessToken 立即失效（再调 `/api/auth/me` → 401「登录已失效，请重新登录」）；写审计 `AUTH_PASSWORD_CHANGE`；前端强制退出到登录页。

### US-04 查看当前用户与权限

- **AC-21** `GET /api/auth/me` 返回 200：`data = { user: { id, username, displayName, role: { id, name, isAdmin, isDefault }, totpBound, lastLoginAt }, permissions: ["权限键", ...] }`；`permissions` 为该账号当前有效接口权限（`isAdmin=1` 时返回清单内全部 15 项）；不含 passwordHash / totpSecret / 任何密文。
- **AC-22** Given 某账号的角色没有绑定任何接口权限，When 登录后调用 `/api/auth/me` 与 `PUT /api/auth/me/password`，Then 仍可正常访问（基础端点不依赖角色权限）。

### US-05 管理员账号管理（需要对应接口权限）

- **AC-23** 列表 `GET /api/admins?page=&size=&keyword=`：`keyword` 模糊匹配 username 或 displayName；响应 `{ items, total, page, size }`；item = `{ id, username, displayName, role: { id, name, isAdmin, isDefault }, status, isLocked, lockedUntil, totpBound, lastLoginAt, createdAt }`；`isLocked = lockedUntil != null 且 > now`。
- **AC-24** 新增 `POST /api/admins { username, displayName, passwordCipher, roleId? }`：`passwordCipher` 为 `purpose=CREATE_ADMIN` 的加密信封（AC-50）；`username`（3–32 位、字母开头、可含字母数字 `_` `.` `-`、唯一，重复 → 409 `code=1005`）；`displayName` 1–50 字符；解密出的密码规则同 AC-19；`roleId` 缺省 → 绑定**默认角色**；`roleId` 不存在 → 404 `code=1004`「角色不存在」。成功 200 返回脱敏的新建项（含 role）；写审计 `ADMIN_CREATE`。
- **AC-25** 编辑 `PUT /api/admins/{id} { displayName }`：仅修改显示名；不改角色（改绑走 AC-26 独立端点）；成功写审计 `ADMIN_UPDATE`。
- **AC-26** 改绑角色 `PUT /api/admins/{id}/role { roleId }`：`roleId` 不存在 → 404 `code=1004`；不允许修改自己的角色（400 `code=1006`）；不允许把最后一个 ACTIVE 的管理员角色账号改成非管理员角色（400 `code=1006`）；成功写审计 `ADMIN_ROLE_CHANGE`；**即时生效**——目标账号下一次请求即按新角色的接口权限校验，无需重新登录（如被改为无权限角色，下一次访问受保护接口即 403）。
- **AC-27** 禁用 `POST /api/admins/{id}/disable`：不可禁用自己（1006）；不可禁用最后一个 ACTIVE 的管理员角色账号（1006）；成功 → `status=DISABLED`、`auth_version+1`（旧 token 立即失效）、之后登录返回「账号已被禁用」；写审计 `ADMIN_DISABLE`。
- **AC-28** 启用 `POST /api/admins/{id}/enable`：恢复 ACTIVE 且可登录；对已 ACTIVE 账号幂等返回 200；写审计 `ADMIN_ENABLE`。
- **AC-29** 删除 `DELETE /api/admins/{id}`：不可删自己（1006）；不可删最后一个管理员角色账号（1006）；成功删除后该 username 可再次创建；写审计 `ADMIN_DELETE`。
- **AC-30** 重置密码 `POST /api/admins/{id}/reset-password { newPasswordCipher }`（`purpose=RESET_PASSWORD`）：新密码规则违反 → 422 `code=1001`；成功 → 目标 `auth_version+1`、失败计数清零、锁定解除、不改 TOTP 绑定；写审计 `ADMIN_RESET_PASSWORD`。
- **AC-31** 解锁 `POST /api/admins/{id}/unlock`：清零失败计数、清空 `locked_until`；对未锁定账号幂等返回 200；写审计 `ADMIN_UNLOCK`。
- **AC-32** 重置 TOTP `POST /api/admins/{id}/reset-totp`：清空 `totp_secret`、`totp_bound_at`、`last_totp_step`；下次登录重新走 TOTP_SETUP；写审计 `ADMIN_RESET_TOTP`；不改变目标当前登录态。
- **AC-33** Given 账号的角色未绑定某受保护接口的权限，When 调用该接口，Then 403 `code=1003`「无权限」；写审计 `ACCESS_DENIED`（含 actor、角色名、method、path）。
- **AC-34** Given 未带 token / token 无效 / token 过期 / token 的 pv 与账号当前 auth_version 不一致 / 账号被禁用，When 调用任一受保护或基础端点，Then 401 `code=1002`（过期与 pv 失配时 message「登录已失效，请重新登录」；其余「未认证或凭证无效」）。

### US-06 角色与接口权限管理（需要对应接口权限）

- **AC-35** `GET /api/permissions` 返回按模块分组的接口权限清单：`data = [ { module: "角色与权限", interfaces: [ { key: "GET /api/permissions", method: "GET", path: "/api/permissions", description: "查看接口权限清单" }, ... ] }, { module: "管理员管理", interfaces: [...] } ]`；覆盖 §3.2 全部 15 项；**不包含**公开端点与基础端点。
- **AC-36** `GET /api/roles` 返回全部角色（内置 + 自定义），每项 `{ id, name, description, isBuiltin, isAdmin, isDefault, permissions: ["权限键"...], memberCount, createdAt, updatedAt }`；`permissions` 中管理员角色返回清单全部 15 项（实际生效权限）。
- **AC-37** 新增角色 `POST /api/roles { name, description?, permissions? }`：`name` 1–30 字符且不得与现有角色重名（重名 → 409 `code=1005`）；`permissions` 每项须为清单内合法权限键（未知 → 422 `code=1001`）；缺省为空集合；成功 200 返回完整角色（含 id）；写审计 `ROLE_CREATE`。
- **AC-38** 修改角色 `PUT /api/roles/{id}`：可改 `name` / `description` / `permissions`（传 `permissions` 即整体替换）；对内置「管理员」角色（`isAdmin=1`）→ 400 `code=1006`「内置管理员角色不可修改」；对内置「默认角色」允许修改（`isDefault` 保持）；重名 → 409 `code=1005`；未知权限键 → 422 `code=1001`；成功写审计 `ROLE_UPDATE`；**权限变更即时生效**（该角色下已登录账号的下一次请求即按新权限校验）。
- **AC-39** 删除角色 `DELETE /api/roles/{id}`：内置角色（`isBuiltin=1`，含管理员与默认角色）→ 400 `code=1006`「内置角色不可删除」；仍有账号绑定（`memberCount>0`）→ 400 `code=1006`「该角色下仍有账号，无法删除」；成功删除并清除其 `role_permission`；写审计 `ROLE_DELETE`。
- **AC-40** 默认角色约束：系统始终有且仅有一个 `isDefault=1` 的角色（无取消/更换默认角色的接口；创建角色不能设 `is_default`；内置默认角色改名后 `isDefault` 仍为 true）。
- **AC-41** 管理员全权限：`isAdmin=1` 角色的账号访问全部受保护接口均放行，即使 `role_permission` 中没有该权限键；新建账号绑定该角色后立即生效。
- **AC-42** 创建账号默认角色：`POST /api/admins` 不传 `roleId` 时，新账号 `role.id` = 默认角色 id；显式传 `roleId` 则绑定该角色。

### US-07 密码加密保护（存储 + 传输）

- **AC-43** `GET /api/auth/public-key` 为公开端点（不带 token 可访问、不被权限体系拦截）：返回 200 `data = { keyId, algorithm: "RSA-OAEP-256", publicKey }`；`publicKey` 为 PEM 文本格式的 SPKI 公钥（标准 `PUBLIC KEY` PEM 块：首尾各一行标记行 + 中间 Base64 编码的 SPKI DER）；`keyId` 为 16 位十六进制字符串；私钥不出现在任何响应/日志/接口中。
- **AC-44** Given 前端用该公钥生成 `purpose=LOGIN` 的加密信封（明文 JSON `{purpose, password, ts, nonce}` → RSA-OAEP(SHA-256) → Base64）作为 `credential` 提交，When 解密成功且密码正确，Then 登录流程与 AC-01 / AC-09 一致（正常进入 `TOTP_REQUIRED` / `TOTP_SETUP`）。
- **AC-45** Given 加密凭证无效（`credential` 非合法 Base64 / 长度不符 / RSA 解密失败 / 解密后非合法 JSON / 缺 `password` 或 `ts` 或 `nonce` 或 `purpose`），When 调用任一密码提交接口，Then 统一返回 400 `code=1007`「加密凭证无效或已过期」；**不增加 `failed_login_count`、不触发锁定**；登录接口写审计 `AUTH_LOGIN_FAILED`（detail 含 `reason=INVALID_CREDENTIAL`，不含任何凭证内容）。不同失败原因返回完全一致的状态码/code/message。
- **AC-46** Given 信封内 `ts`（毫秒时间戳）与服务端当前时间相差超过 ±120 秒，When 调用任一密码提交接口，Then 400 `code=1007`（同 AC-45 失败处理）。
- **AC-47** Given 某 `nonce` 已被一个信封成功使用（信封通过解密与时间校验），When 在 10 分钟内再次用同一 `nonce` 构造信封提交（即使其余字段完全合法），Then 400 `code=1007`（防重放）；首次使用后 nonce 即被消费，无论该次密码校验是否通过；超过 10 分钟的 nonce 记录自动清理。
- **AC-48** Given 请求体包含明文 `password` / `newPassword` / `currentPassword` 任一字段，When 调用任一密码提交接口，Then 422 `code=1001`（未知/禁止字段被拒绝，提示不允许明文密码）；Given 缺少相应密文字段（`credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher` 或 `newPasswordCipher` 对），Then 422 `code=1001`。
- **AC-49** Given 信封的 `purpose` 与接口不符（如把 `CREATE_ADMIN` 信封用于登录、把 `LOGIN` 信封用于改密），When 调用该接口，Then 400 `code=1007`（不消费为成功，不计失败次数）。
- **AC-50** 四个密码提交接口的密文字段与 `purpose` 一一对应且覆盖完整：
  | 接口 | 密文字段 | purpose |
  |---|---|---|
  | `POST /api/auth/login` | `credential` | `LOGIN` |
  | `POST /api/admins` | `passwordCipher` | `CREATE_ADMIN` |
  | `POST /api/admins/{id}/reset-password` | `newPasswordCipher` | `RESET_PASSWORD` |
  | `PUT /api/auth/me/password` | `currentPasswordCipher` + `newPasswordCipher` | `CHANGE_PASSWORD`（两个信封各自独立 nonce） |
  任一接口解密成功后的明文密码与既有规则一致（登录比对、创建/重置/改密规则校验）。
- **AC-51** 密码存储：数据库中 `admin_user.password_hash` 为 Argon2id 哈希，以 `$argon2id$v=19$` 开头（默认参数 `m=65536,t=3,p=4`，长度 32，盐 16 字节随机）；同一明文两次写入得到不同哈希且均可校验通过；DB 文件、日志、审计 detail、任何响应中均不出现明文密码。
- **AC-52** dummy 校验：用户名不存在时仍以一次 Argon2id 校验耗时相当的 dummy hash 校验（防计时枚举），响应与 AC-02 完全一致。
- **AC-53** TOTP 密钥加密存储：`admin_user.totp_secret` 以 AES-256-GCM 密文保存，格式 `v1:<base64(nonce(12) || ciphertext || tag(16))>`；明文 Base32 密钥不落库、不进日志、不进审计；`TOTP_SETUP` 返回的 `secret` 为明文一次性展示（仅当次响应），之后无法从任何接口/数据库直接读回；绑定、校验、重置 TOTP 流程都基于解密后的密钥工作；若密钥解密失败（密钥变更/密文损坏），视为未绑定（下次登录重新走 `TOTP_SETUP`）。
- **AC-54** 密钥来源与失败文案：RSA 私钥来自 `RSA_PRIVATE_KEY_PEM`（未配置时启动生成 2048 位临时密钥对，进程内保存并在重启后轮换）；TOTP 加密密钥来自 `TOTP_ENC_KEY`（32 字节，base64 编码；未配置时使用开发默认值并在应用日志中告警）；上述密钥只从环境变量读取，不出现在响应、日志或 `audit_log`；所有加密凭证类失败返回统一文案「加密凭证无效或已过期」。

### US-08 前端交互与路由

- **AC-55** 未登录访问受保护路由 → 跳 `/login?redirect=...`；已登录访问 `/login` → 跳 `/`。
- **AC-56** 登录页两步：先用户名+密码（提交前用 `utils/crypto.ts` 加密为 `credential`）；`TOTP_SETUP` 态展示二维码（本地 `qrcode` 生成）与手动密钥，并提供 6 位码输入；`TOTP_REQUIRED` 态只展示 6 位码输入；可返回上一步。
- **AC-57** 菜单按权限渲染：`账号管理` 需 `GET /api/admins` 权限，`角色管理` 需 `GET /api/roles` 权限；无权限的菜单不渲染；直接访问无权限路由 → 回 `/overview` 并提示「无权限」。
- **AC-58** 顶栏显示用户名与角色名；提供「修改密码」「退出登录」；改密弹窗旧/新密码在提交前各自加密为 `currentPasswordCipher` / `newPasswordCipher`（purpose `CHANGE_PASSWORD`）；改密成功后强制清空登录态并回 `/login`。
- **AC-59** 账号管理页：列表（角色列显示角色名）、搜索、分页、新增、编辑显示名、改绑角色、启停、删除、重置密码、解锁、重置 TOTP；**新增账号与重置密码对话框收集明文密码后在前端加密（purpose `CREATE_ADMIN` / `RESET_PASSWORD`）提交，请求体不含明文密码字段**；新增时角色下拉默认选中「默认角色」可改选（内置角色带标记）；危险操作有确认框；成功/失败用 ElMessage 展示后端 message。
- **AC-60** 角色管理页：角色列表（显示内置标识：管理员 / 默认、成员数、权限数）；新增/编辑对话框内按模块分组勾选接口权限（支持分组全选与整体全选）；内置「管理员」角色的编辑/删除按钮禁用并提示不可修改；内置「默认角色」可编辑、删除按钮禁用；仍有账号绑定的角色删除时报错提示；保存后列表即时刷新。
- **AC-61** 任意接口返回 401 时（登录页自身请求除外）：清空本地登录态并跳 `/login`。
- **AC-62** 登录成功后跳转：有 `redirect` 参数则回该路径，否则 `/overview`。
- **AC-63** 前端提交的密码请求：登录、新增账号、重置密码、修改密码（`utils/crypto.ts`）均在浏览器内用 Web Crypto（`crypto.subtle`，RSA-OAEP + SHA-256）加密后发送，不引入第三方加密库；Network 请求体中只有密文字段（`credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher`），无任何明文密码。
- **AC-64** 前端对 `code=1007` 的处理：自动重新获取公钥（丢弃 `keyId` 缓存）并提示用户重试；公钥获取失败（如非安全上下文 `crypto.subtle` 不可用、网络错误）时给出明确错误提示，不降级发送明文。

## 6. 业务规则汇总

| 规则 | 值 |
|---|---|
| 权限键格式 | `METHOD 路径模板`，如 `GET /api/admins`、`POST /api/admins/{id}/disable` |
| 权限目录 | 代码中集中维护（模块 → 接口清单）；受保护端点必须登记；后续 feature 追加 |
| 授权判定 | 账号 ACTIVE + token 有效 → 角色 `is_admin=1` 放行；否则要求权限键 ∈ 角色权限集合；**每次请求实时查库，变更即时生效** |
| 账号角色 | 单角色；`admin_user.role_id` 非空外键 |
| 默认角色 | 内置 `is_default=1` 角色；新账号未指定角色时绑定；初始权限为空；不可删除；名称/描述/权限可改；系统有且仅有一个 |
| 管理员角色 | 内置 `is_admin=1` 角色；不可删、不可改；始终全权限 |
| 自定义角色 | 可建、可改（名称/描述/权限）、可删（仅当无账号绑定）；重名 409 |
| 角色名 | 1–30 字符；全局唯一（精确匹配，区分大小写） |
| 角色描述 | ≤200 字符，可空 |
| 角色权限校验 | 提交的权限键必须在权限目录中，否则 422 |
| 账号保护 | 不可删自己 / 禁用自己 / 改自己角色；不可使系统失去最后一个 ACTIVE 的管理员角色账号 |
| 管理员角色账号判定 | `role.is_admin=1`；「最后一个」= 状态 ACTIVE 且角色 is_admin=1 的账号数 == 1 |
| 用户名 | 3–32 位；字母开头；可含字母、数字、`_`、`.`、`-`；区分大小写、精确匹配登录；全局唯一 |
| 显示名 | 1–50 字符 |
| 密码规则 | 8–64 位；至少 1 个字母 + 1 个数字；不得与用户名相同（忽略大小写）；改密时不得与旧密码相同 |
| **密码存储** | **Argon2id**（argon2-cffi）：`m=65536 KiB`、`t=3`、`p=4`、`hash_len=32`、随机盐 16 字节；可用环境变量 `ARGON2_MEMORY_COST` / `ARGON2_TIME_COST` / `ARGON2_PARALLELISM` 覆盖；输出 `$argon2id$v=19$m=...,t=...,p=...$<salt>$<hash>` 存 `password_hash`；校验常量时间 |
| **密码传输** | 加密信封（§8.3）：明文 JSON `{purpose, password, ts, nonce}` → RSA-2048 OAEP(MGF1-SHA256, SHA-256) → Base64；`purpose` ∈ `LOGIN` / `CREATE_ADMIN` / `RESET_PASSWORD` / `CHANGE_PASSWORD`；`ts` 毫秒时间戳 ±120 秒；`nonce` = 16 字节随机数（推荐 base64url/hex 表示，长度 16–64 字符），服务端内存记录（TTL 10 分钟）一次性消费；失败统一 400 `code=1007`「加密凭证无效或已过期」，不计登录失败次数 |
| **明文密码字段** | 全部密码提交接口请求模型设置 `extra="forbid"`，出现 `password` / `newPassword` / `currentPassword` 等明文键 → 422 `code=1001` |
| **RSA 公钥接口** | `GET /api/auth/public-key` 公开返回 `{ keyId, algorithm: "RSA-OAEP-256", publicKey }`；公钥 SPKI PEM；响应头 `Cache-Control: no-store` |
| **RSA 私钥** | 环境变量 `RSA_PRIVATE_KEY_PEM`（PKCS#8 PEM）优先；未配置则启动时生成 2048 位密钥对（内存保存，重启即轮换）；不落盘、不写日志 |
| **TOTP 密钥存储** | AES-256-GCM；密钥来自环境变量 `TOTP_ENC_KEY`（32 字节 base64；缺省为开发默认值并日志告警）；密文格式 `v1:<base64(nonce(12) \|\| ciphertext \|\| tag(16))>`；解密失败视为未绑定 |
| **密钥轮换影响** | 重启且未配置 `RSA_PRIVATE_KEY_PEM` → `keyId` 变更，旧公钥加密的信封一律 1007，前端自动重取公钥；`TOTP_ENC_KEY` 变更 → 已有 TOTP 绑定不可用，需管理员重置 TOTP 后重绑 |
| 登录失败锁定 | 连续 5 次密码错误 → 锁 15 分钟；锁定期间不再累加计数；到期自动解除；密码步骤成功时计数清零；**加密凭证无效（1007）不计入** |
| 锁定期间行为 | 即使密码正确也 401「用户名或密码错误」（与密码错一致） |
| TOTP | SHA1、6 位、30 秒步长、校验窗口 ±1 步；同一步长只接受一次（`last_totp_step` 防重放） |
| mfaToken | 5 分钟有效；scope 为 `mfa_setup` / `mfa_verify`；一次性；同一 mfaToken 5 次验证码错误即作废；不计入密码锁定计数 |
| accessToken | 8 小时有效（可配置）；scope=`access`；payload 只含 `sub` / `pv` / `scope` / `exp` / `iat` / `jti`（不含角色与权限）；每次请求校验 `pv == admin.auth_version` 且账号 ACTIVE |
| 即时吊销 | 改密、重置密码、禁用、删除时 `auth_version +1` → 该账号所有已发 token 立即失效；改绑角色不吊销 token（权限即时按新角色生效） |
| 演示种子数据 | ① 内置角色：`管理员`（is_builtin, is_admin）、`默认角色`（is_builtin, is_default，0 权限）；② 账号：`admin / Admin@12345`，绑定「管理员」角色，密码以 Argon2id 哈希写入；启动时若角色/账号不存在则写入；`SEED_DEMO_ACCOUNTS=false` 可关闭；README 明示仅演示用 |
| 登录失败/锁定文案 | 统一「用户名或密码错误」；禁用账号文案「账号已被禁用」 |
| 用户不存在时的处理 | 仍做一次 dummy Argon2id 校验，响应与密码错一致 |

## 7. 数据模型（001 新增，Alembic revision：`0001_init_auth_rbac`）

### `role`

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | INTEGER | PK, 自增 | |
| name | VARCHAR(30) | NOT NULL, UNIQUE | 显示名；内置：管理员 / 默认角色 |
| description | VARCHAR(200) | NULL | 描述 |
| is_builtin | BOOLEAN | NOT NULL, 默认 false | 内置角色标志（管理员、默认角色） |
| is_admin | BOOLEAN | NOT NULL, 默认 false | 全权限标志（仅内置管理员角色为 true） |
| is_default | BOOLEAN | NOT NULL, 默认 false | 默认角色标志（全局唯一） |
| created_at | DATETIME | NOT NULL | UTC |
| updated_at | DATETIME | NOT NULL | UTC |

### `role_permission`

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| role_id | INTEGER | NOT NULL, FK → role.id (ON DELETE CASCADE) | 复合主键之一 |
| permission_key | VARCHAR(120) | NOT NULL | 复合主键之一；`METHOD 路径模板`，须在权限目录内 |

> 管理员角色（`is_admin=1`）不依赖本表；其有效权限由权限目录全部条目推导。

### `admin_user`

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | INTEGER | PK, 自增 | |
| username | VARCHAR(32) | NOT NULL, UNIQUE | 登录名 |
| display_name | VARCHAR(50) | NOT NULL | 显示名 |
| password_hash | VARCHAR(255) | NOT NULL | **Argon2id 哈希**（`$argon2id$v=19$m=65536,t=3,p=4$...`） |
| **role_id** | INTEGER | NOT NULL, FK → role.id | 单角色；有账号绑定的角色不可删除（应用层校验） |
| status | VARCHAR(10) | NOT NULL, 默认 ACTIVE | ACTIVE / DISABLED |
| totp_secret | VARCHAR(255) | NULL | **AES-256-GCM 密文** `v1:<base64(nonce(12)\|\|ciphertext\|\|tag(16))>`；未绑定或已重置为 NULL；明文 Base32 密钥不落库 |
| totp_bound_at | DATETIME | NULL | 非空 = 已绑定 |
| last_totp_step | BIGINT | NULL | 已接受验证码的最大时间步（防重放） |
| failed_login_count | INTEGER | NOT NULL, 默认 0 | 连续密码错误次数 |
| locked_until | DATETIME | NULL | 锁定截止时间（UTC） |
| auth_version | INTEGER | NOT NULL, 默认 0 | token 吊销版本，JWT 的 `pv` 需等于它 |
| last_login_at | DATETIME | NULL | 最近成功登录时间 |
| created_at | DATETIME | NOT NULL | UTC |
| updated_at | DATETIME | NOT NULL | UTC |

> 索引：`admin_user.role_id`。待绑定中间态：密码步骤通过后若未绑定，服务端生成 TOTP 明文密钥，以 AES-256-GCM 加密后落库（`totp_bound_at` 仍为 NULL），下次重新登录会重新生成覆盖；`TOTP_SETUP` 校验通过才写 `totp_bound_at`。

### `audit_log`

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | INTEGER | PK, 自增 | |
| created_at | DATETIME | NOT NULL, 索引 | UTC |
| actor_type | VARCHAR(10) | NOT NULL | ADMIN / ANONYMOUS / SYSTEM |
| actor_id | INTEGER | NULL | 管理员 id（匿名事件为 NULL） |
| actor_username | VARCHAR(50) | NULL, 索引 | 冗余记录，账号删除后仍可追溯；匿名事件记录尝试的用户名 |
| action | VARCHAR(40) | NOT NULL, 索引 | 见 §10 |
| target_type | VARCHAR(30) | NULL | ADMIN / ROLE / AUTH 等 |
| target_id | VARCHAR(40) | NULL | 目标 id 或用户名 |
| result | VARCHAR(10) | NOT NULL | SUCCESS / FAIL |
| detail | VARCHAR(500) | NULL | 简短原因，不含敏感信息（不记密码/凭证/验证码/secret/密钥） |
| ip | VARCHAR(45) | NULL | 请求方 IP |

> 哈希链字段（seq / prev_hash / record_hash）与导出、查询在 007 通过新迁移增加，001 不建。

## 8. API 契约（001）

通用约定见 `specs/000-constitution.md §4.1`（统一响应、错误码、分页、camelCase、UTC 时间）。

### 8.1 端点总表

| 类别 | 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|---|
| 公开 | GET | `/api/health` | 公开 | 健康检查 |
| 公开 | GET | `/api/auth/public-key` | 公开 | 获取当前 RSA 公钥（`keyId` / `algorithm` / `publicKey`） |
| 公开 | POST | `/api/auth/login` | 公开 | 用户名 + 加密密码凭证 → 下一步（TOTP_REQUIRED / TOTP_SETUP）+ mfaToken |
| 公开 | POST | `/api/auth/mfa/verify` | 公开（凭 mfaToken） | 校验 6 位码；SETUP 态完成绑定；成功颁发 accessToken |
| 基础 | GET | `/api/auth/me` | 已登录 | 当前用户（含角色）+ 有效权限清单 |
| 基础 | PUT | `/api/auth/me/password` | 已登录 | 修改本人密码（加密信封） |
| 受保护 | GET | `/api/permissions` | `GET /api/permissions` | 接口权限清单（按模块分组） |
| 受保护 | GET | `/api/roles` | `GET /api/roles` | 角色列表（含权限键与成员数） |
| 受保护 | POST | `/api/roles` | `POST /api/roles` | 新增角色（可同时绑定权限） |
| 受保护 | PUT | `/api/roles/{id}` | `PUT /api/roles/{id}` | 修改角色名称/描述/权限（整体替换权限） |
| 受保护 | DELETE | `/api/roles/{id}` | `DELETE /api/roles/{id}` | 删除角色（内置/被引用不可删） |
| 受保护 | GET | `/api/admins` | `GET /api/admins` | 管理员分页列表（keyword、page、size） |
| 受保护 | POST | `/api/admins` | `POST /api/admins` | 新增管理员（roleId 缺省=默认角色；密码加密信封） |
| 受保护 | PUT | `/api/admins/{id}` | `PUT /api/admins/{id}` | 修改显示名 |
| 受保护 | PUT | `/api/admins/{id}/role` | `PUT /api/admins/{id}/role` | 改绑角色 |
| 受保护 | POST | `/api/admins/{id}/enable` | `POST /api/admins/{id}/enable` | 启用 |
| 受保护 | POST | `/api/admins/{id}/disable` | `POST /api/admins/{id}/disable` | 禁用（吊销 token） |
| 受保护 | DELETE | `/api/admins/{id}` | `DELETE /api/admins/{id}` | 删除 |
| 受保护 | POST | `/api/admins/{id}/reset-password` | `POST /api/admins/{id}/reset-password` | 重置密码（加密信封） |
| 受保护 | POST | `/api/admins/{id}/unlock` | `POST /api/admins/{id}/unlock` | 解锁 |
| 受保护 | POST | `/api/admins/{id}/reset-totp` | `POST /api/admins/{id}/reset-totp` | 重置 TOTP 绑定 |

> 受保护端点仍为 §3.2 的 15 个权限键；公开与基础端点不进入权限清单。

### 8.2 关键请求/响应示例

**GET /api/auth/public-key**

```json
// 200
{ "code": 0, "message": "success",
  "data": { "keyId": "9f3a1c0b7d2e4a56", "algorithm": "RSA-OAEP-256",
            "publicKey": "<PEM 文本：PUBLIC KEY 块（首尾标记行 + Base64 的 SPKI DER）>" } }
```

**POST /api/auth/login**

```json
// 请求（credential = base64(RSA-OAEP-SHA256(JSON{purpose:"LOGIN", password, ts, nonce}))）
{ "username": "admin", "credential": "Base64Ciphertext==" }

// 200 已绑定
{ "code": 0, "message": "success",
  "data": { "step": "TOTP_REQUIRED", "mfaToken": "<jwt>", "expiresIn": 300 } }

// 200 未绑定（首次）
{ "code": 0, "message": "success",
  "data": { "step": "TOTP_SETUP", "mfaToken": "<jwt>", "expiresIn": 300,
            "otpauthUri": "otpauth://totp/MDM%20Console:admin?secret=XXXX&issuer=MDM%20Console&algorithm=SHA1&digits=6&period=30",
            "secret": "XXXX" } }

// 401 密码错误 / 账号禁用
{ "code": 1002, "message": "用户名或密码错误", "data": null }

// 400 加密凭证无效或已过期（解密失败 / ts 超窗 / nonce 重放 / purpose 不符）
{ "code": 1007, "message": "加密凭证无效或已过期", "data": null }

// 422 传了明文 password 或缺少 credential
{ "code": 1001, "message": "参数校验失败", "data": { "errors": [ ... ] } }
```

**POST /api/auth/mfa/verify**

```json
// 请求
{ "mfaToken": "<jwt>", "code": "123456" }

// 200
{ "code": 0, "message": "success",
  "data": { "accessToken": "<jwt>", "tokenType": "Bearer", "expiresIn": 28800,
            "user": { "id": 1, "username": "admin", "displayName": "系统管理员",
                      "role": { "id": 1, "name": "管理员", "isAdmin": true, "isDefault": false },
                      "totpBound": true, "lastLoginAt": "2026-12-25T10:00:00Z" } } }
```

**GET /api/auth/me**

```json
{ "code": 0, "message": "success",
  "data": { "user": { "id": 1, "username": "admin", "displayName": "系统管理员",
                      "role": { "id": 1, "name": "管理员", "isAdmin": true, "isDefault": false },
                      "totpBound": true, "lastLoginAt": "2026-12-25T10:00:00Z" },
            "permissions": ["GET /api/permissions", "GET /api/roles", "... 共 15 项"] } }
```

**GET /api/roles（item 示例）**

```json
{ "id": 3, "name": "运营专员", "description": "可查看与操作设备", "isBuiltin": false,
  "isAdmin": false, "isDefault": false,
  "permissions": ["GET /api/admins", "POST /api/admins/{id}/unlock"],
  "memberCount": 2, "createdAt": "2026-12-25T09:00:00Z", "updatedAt": "2026-12-25T09:00:00Z" }
```

**GET /api/permissions**

```json
{ "code": 0, "message": "success", "data": [
  { "module": "角色与权限", "interfaces": [
      { "key": "GET /api/permissions", "method": "GET", "path": "/api/permissions", "description": "查看接口权限清单" },
      { "key": "GET /api/roles", "method": "GET", "path": "/api/roles", "description": "查看角色列表" },
      { "key": "POST /api/roles", "method": "POST", "path": "/api/roles", "description": "新增角色" },
      { "key": "PUT /api/roles/{id}", "method": "PUT", "path": "/api/roles/{id}", "description": "修改角色" },
      { "key": "DELETE /api/roles/{id}", "method": "DELETE", "path": "/api/roles/{id}", "description": "删除角色" }
  ] },
  { "module": "管理员管理", "interfaces": [ "…10 项，见 §3.2…" ] }
] }
```

**GET /api/admins（item 示例）**

```json
{ "id": 2, "username": "zhangsan", "displayName": "张三",
  "role": { "id": 2, "name": "默认角色", "isAdmin": false, "isDefault": true },
  "status": "ACTIVE", "isLocked": false, "lockedUntil": null, "totpBound": true,
  "lastLoginAt": "2026-12-25T09:30:00Z", "createdAt": "2026-12-25T08:00:00Z" }
```

其余端点请求体（密码字段一律为加密信封）：
- `PUT /api/auth/me/password`：`{ currentPasswordCipher, newPasswordCipher }`（均为 `purpose=CHANGE_PASSWORD` 的信封，各自独立 nonce）
- `POST /api/admins`：`{ username, displayName, passwordCipher, roleId? }`（`purpose=CREATE_ADMIN`）
- `POST /api/admins/{id}/reset-password`：`{ newPasswordCipher }`（`purpose=RESET_PASSWORD`）
- `POST /api/roles`：`{ name, description?, permissions? }`
- `PUT /api/roles/{id}`：`{ name?, description?, permissions? }`（`permissions` 传入即整体替换）
- `PUT /api/admins/{id}`：`{ displayName }`
- `PUT /api/admins/{id}/role`：`{ roleId }`
- 其余动作端点：空请求体

### 8.3 密码加密传输协议（加密信封）

**信封明文**（JSON，UTF-8 编码后加密）：

| 字段 | 类型 | 说明 |
|---|---|---|
| purpose | string | 必填；`LOGIN` / `CREATE_ADMIN` / `RESET_PASSWORD` / `CHANGE_PASSWORD`，须与所调接口一致 |
| password | string | 必填；明文密码（仅存在于浏览器加密前的内存中，不出网络） |
| ts | number | 必填；毫秒 Unix 时间戳；服务端允许 ±120 秒偏差 |
| nonce | string | 必填；客户端每次生成的随机串（推荐 16 字节 `crypto.getRandomValues` 的 base64url/hex，长度 16–64）；服务端一次性消费 |

**加密步骤（前端 `utils/crypto.ts`）**
1. 获取公钥：`GET /api/auth/public-key` → `{ keyId, algorithm, publicKey }`，按 `keyId` 缓存；`algorithm` 必须为 `RSA-OAEP-256`。
2. 公钥导入：PEM 去头尾/换行 → Base64 解码 → `crypto.subtle.importKey("spki", bytes, { name: "RSA-OAEP", hash: "SHA-256" }, false, ["encrypt"])`。
3. 构造信封：`{ purpose, password, ts: Date.now(), nonce: base64url(random16) }` → `JSON.stringify` → `TextEncoder` → `crypto.subtle.encrypt({ name: "RSA-OAEP" }, key, bytes)` → `Uint8Array` → Base64 字符串。
4. 将 Base64 串填入对应密文字段（`credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher`）。
5. 说明：Web Crypto `crypto.subtle` 仅在安全上下文可用（`https://` 或 `http://localhost` / `http://127.0.0.1`）；README 说明用 localhost 访问 demo；不可用时明确报错，**不降级发送明文**。
6. 收到 `code=1007`：丢弃公钥缓存，重新 `GET /api/auth/public-key` 后提示重试（表单保留输入）。

**服务端处理（FastAPI 依赖/服务）**
1. 取请求密文字段 → Base64 严格解码（失败 → `1007`）→ 用当前私钥 `RSA-OAEP(MGF1-SHA256, SHA-256)` 解密（失败 → `1007`）→ 限制密文长度与明文长度（信封明文 ≤ 1024 字节，超限 → `1007`）。
2. 解析 JSON（非对象或解析失败 → `1007`）；校验 `purpose` 与接口一致（不符 → `1007`）；`ts` 为数字且在 ±120 秒内（否则 → `1007`）；`nonce` 为非空字符串 16–64 字符（否则 → `1007`）；`password` 为非空字符串（否则 → `1007`）。
3. 消费 nonce：通过上述校验后，在内存 `nonce_store`（`dict[str, expiry]`，线程/进程内加锁，TTL 10 分钟，写入时清理过期项，容量上限 10 万条）中检查并写入；已存在 → `1007`。
4. 返回解出的 `password` 进入原业务逻辑（比对 Argon2id 哈希 / 规则校验）。
5. 失败统一抛业务异常 `400 / code=1007`，message「加密凭证无效或已过期」；不记录 `password`、信封、解密结果到日志或审计。
6. 登录接口中 `1007` 失败写审计 `AUTH_LOGIN_FAILED`（`detail="reason=INVALID_CREDENTIAL"`），但不触碰失败计数与锁定字段；其余三个接口的 `1007` 不写专用审计（按普通参数错误处理），业务成功后的审计不变。

**RSA 密钥管理**
- 启动时：读 `RSA_PRIVATE_KEY_PEM`（PKCS#8 PEM；可另配 `RSA_PUBLIC_KEY_PEM` 或由私钥推导公钥）；未配置则生成 2048 位 RSA 密钥对并只保存在进程内存。
- `keyId` = 公钥 DER 的 SHA-256 摘要前 16 位十六进制（小写）；私钥与 `keyId` 生成后进程内不变；重启后未配置私钥则轮换。
- `GET /api/auth/public-key` 响应头 `Cache-Control: no-store`；不进入 OpenAPI 安全要求（公开）。

## 9. 前端规格

### 9.1 路由

| 路径 | 视图 | 访问要求 |
|---|---|---|
| `/login` | LoginView | 公开（已登录则跳 `/`） |
| `/` | — | 重定向到 `/overview` |
| `/overview` | OverviewView（占位：欢迎语、当前账号与角色、权限数、「后续模块开发中」） | 已登录 |
| `/admins` | AdminsView | 已登录 + 权限 `GET /api/admins` |
| `/roles` | RolesView | 已登录 + 权限 `GET /api/roles` |
| 兜底 `/:pathMatch(.*)*` | — | 重定向到 `/` |

### 9.2 页面与组件

- **LoginView**：两步表单。步骤 1 用户名/密码 → 调 `encryptCredential("LOGIN", password)` 生成 `credential` 后提交 `login({ username, credential })`；步骤 2 展示 6 位码输入；若 `step=TOTP_SETUP` 则展示二维码（`qrcode` 由 otpauthUri 本地生成）+ 手动密钥（可复制）。支持「返回上一步」。成功后存 token 并调 `/auth/me` 加载用户与权限，跳转 redirect 或 `/overview`。
- **AppLayout**：左侧菜单：总览；账号管理（`hasPerm('GET /api/admins')` 才显示）；角色管理（`hasPerm('GET /api/roles')` 才显示）。顶栏：当前用户名、角色名标签、下拉（修改密码 / 退出登录）。
- **AdminsView**：工具栏（关键字搜索、新增按钮）；表格（用户名、显示名、角色、状态、锁定、TOTP、最后登录、创建时间、操作）；分页；行操作（编辑显示名、改绑角色、重置密码、解锁、重置 TOTP、启用/禁用、删除，危险操作 ElMessageBox 确认）；新增对话框带表单校验，密码仅用于前端加密（`encryptCredential("CREATE_ADMIN", password)` → `passwordCipher`，提交后清空），**新增时角色下拉默认选中「默认角色」**（内置角色带「管理员」「默认」标记，管理员角色可选）；重置密码对话框同理（`RESET_PASSWORD` → `newPasswordCipher`）；改绑角色对话框（下拉选角色）。
- **RolesView**：角色列表（名称 + 内置徽标「管理员」「默认」、描述、成员数、权限数、更新时间、操作：编辑/删除）；新增/编辑对话框：名称、描述、按模块分组的接口权限勾选（分组全选 + 全选）；内置「管理员」角色：编辑/删除按钮禁用并提示「内置管理员角色不可修改」；内置「默认角色」：可编辑、删除禁用；仍有账号绑定的角色删除时提示后端报错。
- **改密弹窗**：旧密码、新密码、确认新密码；确认一致后分别加密为 `currentPasswordCipher` / `newPasswordCipher`；成功后清空登录态回 `/login`。

### 9.3 状态、拦截器与加密工具

- `stores/auth.ts`：`token`、`user`（含 role）、`permissions: string[]`（localStorage 持久化）；`login` 后调用 `fetchMe()`；`hasPerm(key)` = `user.role.isAdmin || permissions.includes(key)`；`logout` 清空。
- `api/http.ts`：请求拦截注入 `Authorization: Bearer`；响应拦截统一解包 `{code, message, data}`，`code != 0` 以 `message` 拒绝并携带 `code`；401 → 清空登录态并跳 `/login`（登录接口请求本身除外）；业务码 `1007` 原样抛给调用方以便重取公钥重试。
- 路由 `beforeEach`：目标非 `/login` 且无 token → `/login?redirect=...`；有 token 但未加载用户 → `fetchMe()`（失败则登出跳登录）；`meta.permission` 不满足 → 回 `/overview` 并提示「无权限」。
- **`utils/crypto.ts`**（不引三方加密库）：
  - `getPublicKey(forceRefresh = false): Promise<{ keyId, algorithm, publicKey }>`：缓存 `keyId + 公钥`；`forceRefresh` 时重取。
  - `encryptCredential(purpose: PasswordPurpose, password: string): Promise<string>`：生成 `{purpose, password, ts, nonce}` → `crypto.subtle.encrypt`（RSA-OAEP / SHA-256）→ Base64。
  - `withCredentialRetry<T>(fn: () => Promise<T>): Promise<T>`：捕获 `code=1007` → `getPublicKey(true)` → `fn()` 重试一次（或由调用方处理并提示重试）。
  - 检测 `window.isSecureContext && crypto?.subtle`，不可用时抛明确错误「当前环境不支持加密传输，请通过 localhost 或 HTTPS 访问」。
  - 类型：`type PasswordPurpose = "LOGIN" | "CREATE_ADMIN" | "RESET_PASSWORD" | "CHANGE_PASSWORD"`。

## 10. 审计事件清单（001 写入 `audit_log`）

| 事件 | action | actor_type | 触发点 | result |
|---|---|---|---|---|
| 登录密码错误 / 账号禁用 | AUTH_LOGIN_FAILED | ANONYMOUS | 密码错 / 账号禁用 | FAIL |
| 登录凭证非法（1007） | AUTH_LOGIN_FAILED | ANONYMOUS | detail 含 `reason=INVALID_CREDENTIAL` | FAIL |
| 触发锁定 | AUTH_LOGIN_LOCKED | ANONYMOUS | 第 5 次密码错误 | FAIL |
| TOTP 校验失败 | AUTH_TOTP_FAILED | ANONYMOUS（SETUP）/ ADMIN（VERIFY） | mfa verify 错误码 | FAIL |
| TOTP 绑定成功 | AUTH_TOTP_ENROLLED | ADMIN | SETUP 校验通过 | SUCCESS |
| 登录成功 | AUTH_LOGIN_SUCCESS | ADMIN | TOTP 校验通过 | SUCCESS |
| 修改本人密码 | AUTH_PASSWORD_CHANGE | ADMIN | `/auth/me/password` 成功 | SUCCESS |
| 新增管理员 | ADMIN_CREATE | ADMIN | 成功 / 业务规则拒绝 | SUCCESS / FAIL |
| 编辑管理员 | ADMIN_UPDATE | ADMIN | 成功 | SUCCESS |
| 改绑角色 | ADMIN_ROLE_CHANGE | ADMIN | 成功 / 被拒 | SUCCESS / FAIL |
| 启用管理员 | ADMIN_ENABLE | ADMIN | 成功 | SUCCESS |
| 禁用管理员 | ADMIN_DISABLE | ADMIN | 成功 / 被拒 | SUCCESS / FAIL |
| 删除管理员 | ADMIN_DELETE | ADMIN | 成功 / 被拒 | SUCCESS / FAIL |
| 重置密码 | ADMIN_RESET_PASSWORD | ADMIN | 成功 | SUCCESS |
| 解锁 | ADMIN_UNLOCK | ADMIN | 成功 | SUCCESS |
| 重置 TOTP | ADMIN_RESET_TOTP | ADMIN | 成功 | SUCCESS |
| 新增角色 | ROLE_CREATE | ADMIN | 成功 | SUCCESS |
| 修改角色 | ROLE_UPDATE | ADMIN | 成功 / 被拒 | SUCCESS / FAIL |
| 删除角色 | ROLE_DELETE | ADMIN | 成功 / 被拒 | SUCCESS / FAIL |
| 越权访问 | ACCESS_DENIED | ADMIN | 已登录但角色无该接口权限 | FAIL |

约束：审计写入使用独立会话/事务；`detail` 仅写简短原因（如 `reason=BAD_CREDENTIALS`、`reason=INVALID_CREDENTIAL`、`role=运营专员`、`missing=POST /api/roles`），**不得写入密码、加密信封原文、解密后的密码、验证码、TOTP secret、token、RSA 私钥、TOTP 加密密钥**。审计写入异常只记应用日志，不阻断主流程。

## 11. 边界与异常场景

| 场景 | 处理 |
|---|---|
| 用户名不存在 / 大小写不一致 | 按不存在处理（统一文案 + dummy Argon2id） |
| 锁定期间密码正确 | 仍 401「用户名或密码错误」；不改计数、不改锁定 |
| 加密凭证解密失败 / 非 Base64 / 非 JSON / 缺字段 | 400 `code=1007`「加密凭证无效或已过期」；不计失败次数；登录写审计 `reason=INVALID_CREDENTIAL` |
| 信封 `purpose` 与接口不符 | 400 `code=1007`（同上） |
| 信封 `ts` 与服务端相差 > ±120 秒 | 400 `code=1007`（客户端/服务器时钟偏差过大时需校准；README 说明） |
| 同一 `nonce` 重放（10 分钟内） | 400 `code=1007`；首次通过校验即消费 nonce（即使随后密码错误） |
| nonce 存储达到容量上限 | 先清理过期项；仍超限则淘汰最早条目（demo 规模不会触发） |
| 请求体带明文 `password` / `newPassword` / `currentPassword` | 422 `code=1001`（`extra="forbid"`，提示不允许明文密码） |
| 服务重启且未配置 `RSA_PRIVATE_KEY_PEM` | RSA 密钥轮换、`keyId` 变更，旧公钥加密的信封 → 1007；前端自动重取公钥；nonce 存储清空 |
| `TOTP_ENC_KEY` 变更 / 密文损坏 | 解密视为未绑定 → 下次登录走 `TOTP_SETUP` 重新绑定；管理员重置 TOTP 可恢复 |
| `RSA_PRIVATE_KEY_PEM` / `TOTP_ENC_KEY` 格式非法 | 启动失败并输出明确错误（不静默使用不安全默认值） |
| 非安全上下文（非 localhost 的 HTTP）访问前端 | `crypto.subtle` 不可用 → 前端明确报错，不发送明文密码 |
| 密文字段长度异常（过长 / 过短） | 400 `code=1007`（先校验长度上限再解密，防资源耗尽） |
| 信封明文超过 1024 字节 | 400 `code=1007` |
| mfaToken 过期 / 篡改 / scope 不对 | 401「验证已失效，请重新登录」 |
| TOTP 客户端与服务端时间偏差 | 服务端时间为准，±1 步（±30 秒）；超差需重试 |
| 同一 TOTP 步长重复提交 | 第二次拒绝（防重放） |
| 同一 mfaToken 多次错误 | 5 次后作废 |
| 登录后角色被改绑 / 角色权限被调整 | 下一次请求即按新权限校验（实时查库）；被降权后访问无权限接口 → 403 |
| 角色仍被账号绑定 | 不可删除 → 400 `code=1006` |
| 内置管理员角色被尝试修改/删除 | 400 `code=1006` |
| 内置默认角色被尝试删除 | 400 `code=1006` |
| 角色重名（含与内置同名） | 409 `code=1005` |
| 权限键未在目录中 | 422 `code=1001` |
| 角色无任何权限的账号 | 可登录、看自己、改密；访问受保护接口 → 403 |
| 最后一个 ACTIVE 管理员角色账号 | 不可删除、禁用、改绑角色 → 400 `code=1006` |
| 角色删除与账号绑定竞态 | 角色删除校验在事务内执行（单实例 SQLite 串行事务可接受） |
| 删除账号后的审计 | `actor_username` 为冗余记录，保留可追溯 |
| 响应泄露敏感字段 | 所有响应模型不含 `password_hash`、`totp_secret`、TOTP 密文、RSA 私钥、TOTP 加密密钥；`GET /api/auth/public-key` 仅返回公钥 |
| 访问不存在的角色 / 管理员 id | 404 `code=1004` |
| 未处理异常 | 统一 500 `{code:5000, message:"服务器内部错误"}`，详情只进日志（日志中不出现密码/信封/密钥） |

## 12. 非功能要求

- 安全：密码 Argon2id 哈希；TOTP 密钥 AES-256-GCM 密文落库；密码传输 RSA-2048 OAEP(SHA-256) 信封并带 `purpose/ts/nonce` 防重放，服务端拒绝明文密码；JWT HS256（密钥来自 `JWT_SECRET` 环境变量）；敏感字段不出响应/日志；登录错误统一文案；dummy Argon2id 防计时枚举。
- 授权实时性：每次请求按 DB 实时计算权限（demo 规模可接受）；不做跨请求缓存，避免权限变更延迟。
- 兼容：SQLite 与 PostgreSQL 均可运行；时间统一 UTC；不依赖数据库方言函数。
- 性能：管理员/角色列表在 1000 条数据内响应 < 300ms（demo 量级）；Argon2id 默认参数下单次校验目标 < 100ms（本机量级），由环境变量可调。
- 可移植：配置全走环境变量（`.env.example`：`DATABASE_URL`、`JWT_SECRET`、`ACCESS_TOKEN_EXPIRE_MINUTES`、`MFA_TOKEN_EXPIRE_SECONDS`、`SEED_DEMO_ACCOUNTS`、`ARGON2_MEMORY_COST`、`ARGON2_TIME_COST`、`ARGON2_PARALLELISM`、`TOTP_ENC_KEY`、`RSA_PRIVATE_KEY_PEM`、`RSA_PUBLIC_KEY_PEM`、`RSA_KEY_BITS`（默认 2048）、`CREDENTIAL_TS_SKEW_SECONDS`（默认 120）、`CREDENTIAL_NONCE_TTL_SECONDS`（默认 600））。
- 浏览器兼容：前端加密依赖 Web Crypto API（现代浏览器均支持）；需通过 `localhost` 或 HTTPS 访问。

## 13. 验收与验证（DoD）

1. 后端：`pytest` 全绿，AC-01 ~ AC-54 每条至少一个自动化用例（AC 覆盖矩阵写入 `plan.md` / 验证报告）；包含加密凭证的伪造、过期、重放、purpose 错配、明文字段拒绝等负向用例，以及 Argon2id 哈希格式、TOTP 密文格式断言。
2. 后端：`ruff check` 无错误；`/api/health`、`/docs`、`/openapi.json`、`/api/auth/public-key` 可访问。
3. 前端：`npm run type-check`、`npm run build` 通过；AC-55 ~ AC-64 通过实际操作/截图验证；浏览器 DevTools 确认登录、新增账号、重置密码、修改密码的请求体中均无明文密码，只有密文字段。
4. 数据库核对：`admin_user.password_hash` 为 `$argon2id$v=19$...`；`admin_user.totp_secret` 为 `v1:` 开头的密文；DB 文件全文搜索不到 `Admin@12345` 与 TOTP 明文 Base32。
5. 启动链路：空数据库 → 启动自动迁移 + 种子（内置两角色 + admin 账号）→ `admin/Admin@12345` 首次登录（加密提交）→ 扫码绑定 → 进入账号管理 / 角色管理 → 新建角色并勾选接口 → 新建账号（默认角色，加密提交）→ 给该角色绑定某权限 → 用该账号登录验证权限生效 → 全部审计落库。
6. 产出 `docs/verification/001-auth-rbac.md`：测试命令、通过数、AC 覆盖表、未覆盖项及原因、手工验证记录、DevTools 抓包截图说明。
7. 验收通过后本 spec 保持 Approved v3，按 `plan.md` → `tasks.md` 实施并产出验证记录。

> 本文件为 **Approved v3（2026-12-25 冻结）**；§14 的 O-1~O-16 默认值经用户确认生效。下一步：`plan.md` → `tasks.md` → 实现 → `docs/verification/001-auth-rbac.md`。

## 14. 开放问题（未单独沟通过的细则，给出默认值）

| # | 问题 | 默认值（如无异议按此实现） |
|---|---|---|
| O-1 | TOTP 是否所有管理员首次登录都强制绑定？ | 是：所有账号首次登录强制绑定（管理员重置 TOTP 后也需重绑） |
| O-2 | 种子数据？ | 内置角色「管理员」「默认角色」（初始 0 权限）+ 账号 `admin / Admin@12345` 绑定「管理员」角色（存量密码以 Argon2id 哈希写入）；不再预置 operator/auditor 账号 |
| O-3 | 登录失败锁定阈值？ | 连续 5 次 / 锁定 15 分钟 |
| O-4 | 密码规则？ | 8–64 位，至少一个字母 + 一个数字，不得与用户名相同 |
| O-5 | 改密/重置密码/禁用后旧 token 是否立即失效？ | 是：`auth_version +1` 即时吊销；改绑角色不吊销（权限即时生效） |
| O-6 | mfaToken 是否一次性 + TOTP 防重放？ | 是：mfaToken 一次性（5 分钟）、同 30 秒步长验证码只接受一次 |
| O-7 | 权限键格式与清单维护？ | `METHOD 路径模板`；代码内集中维护目录；新增受保护端点必须登记；未登记默认拒绝 |
| O-8 | 删除角色限制 + 默认角色初始权限？ | 内置角色与被账号绑定的角色不可删除；默认角色初始权限为空（仅可登录/看自己/改密） |
| O-9 | 内置角色识别与改名？ | 以 `is_builtin / is_admin / is_default` 标志位识别，不靠名称；默认角色可改名（仍保留「默认」徽标与 isDefault 标志） |
| O-10 | 是否预留「一个账号多角色」？ | 001 单角色（`role_id` 外键）；如后续需要多角色再迁移，不在 001 预留中间表 |
| O-11 | 加密信封的 `purpose` 枚举与校验？ | `LOGIN` / `CREATE_ADMIN` / `RESET_PASSWORD` / `CHANGE_PASSWORD`，服务端逐接口严格匹配；改密时两个信封共用 `CHANGE_PASSWORD`、各自独立 nonce；不符即 1007 |
| O-12 | RSA 密钥从哪来、是否轮换？ | 优先 `RSA_PRIVATE_KEY_PEM`（配置后重启不轮换）；未配置则启动生成 2048 位临时密钥对（重启轮换，前端自动重取公钥）；001 只保留当前一把公钥，不做多公钥并存/灰度切换 |
| O-13 | TOTP 加密密钥来源？ | 环境变量 `TOTP_ENC_KEY`（32 字节 base64，AES-256-GCM）；未配置时使用开发默认值并在启动日志告警；README 明示生产必须配置真实密钥；密钥变更后需管理员重置 TOTP |
| O-14 | 前端加密怎么实现？ | 浏览器原生 Web Crypto（`crypto.subtle`，RSA-OAEP + SHA-256），封装在 `utils/crypto.ts`；不引入第三方加密库；公钥按 `keyId` 缓存；收到 1007 自动重取公钥并提示重试；非安全上下文直接报错不降级 |
| O-15 | 加密凭证失败（1007）是否计入登录失败次数 / 是否写审计？ | 不计入失败次数、不触发锁定（防止攻击者伪造垃圾信封把账号锁死）；登录接口写 `AUTH_LOGIN_FAILED`（`detail=reason=INVALID_CREDENTIAL`），其余接口按普通参数错误处理不写审计 |
| O-16 | 信封/密码长度与时序防护？ | 信封明文 ≤ 1024 字节；密文 Base64 长度上限（RSA-2048 密文 256 字节 → Base64 344 字符，超限直接 1007）；解密与字段校验失败统一同一文案与同一错误码；常量时间比对 Argon2id 由库保证 |
