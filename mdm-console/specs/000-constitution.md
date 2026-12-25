# 000 项目宪法（SDD Constitution）

> 本文件是 `mdm-console` 的最高约束：技术栈、工程约定、SDD 流程与质量门禁。后续所有 spec / plan / 实现均不得违背；若需变更，先改本文件并说明理由。

- 状态：v1.1（2026-12-25）
- 适用：Android 设备管理平台（MDM）管理后台 demo，用于外包投递
- 变更记录：
  - 2026-12-25 v1.0 由原「Spring Boot + H5」方案改为「Python FastAPI + Vue 3」，用户确认后重写本文件
  - 2026-12-25 v1.1 增补账号密码加密（存储 Argon2id；TOTP 密钥 AES-256-GCM；密码传输 RSA-2048 OAEP 信封 + ts/nonce 防重放；错误码 1007；公开端点 `GET /api/auth/public-key`）

---

## 1. 目标与非目标

**目标**：一个本地单命令可跑通、前后端齐全、能体现 MDM 领域专业度的管理后台 demo（设备注册与分组、策略下发与对账、RBAC 与审计、补丁合规、版本兼容、仪表盘）。

**非目标**（demo 不追求）：真实 Android 客户端、Google AMAPI/Android Enterprise 接入、SSO/LDAP、多租户、自定义角色/细粒度权限点、生产级高可用与等保加固。

## 2. 技术栈（锁定）

### 后端

| 项 | 选型 | 说明 |
|---|---|---|
| 语言 | Python 3.13 | 本机已装 3.13.14 |
| Web 框架 | FastAPI | 最新稳定版，首次安装时锁定到 pyproject.toml |
| 校验 | Pydantic v2 | 请求/响应模型，JSON 字段 camelCase |
| ORM | SQLAlchemy 2.0（2.0 风格） | 同步 Session |
| 迁移 | Alembic | 每次 schema 变更一个迁移 |
| 数据库 | SQLite（默认，单文件 `backend/mdm.db`）；PostgreSQL 可切换 | 仅改连接串 |
| 认证 | PyJWT（HS256）+ argon2-cffi（Argon2id 密码哈希）+ cryptography（RSA-OAEP / AES-256-GCM）+ pyotp（TOTP） | 不引入 passlib；不引 bcrypt |
| 测试 | pytest + FastAPI TestClient | 每个 feature 的 AC 必须有对应用例 |
| Lint | ruff（lint + format 检查） | 只做检查，不强制重排 |

### 前端

| 项 | 选型 | 说明 |
|---|---|---|
| 框架 | Vue 3（`<script setup>` + Composition API） | |
| 语言 | TypeScript（`strict` 开启） | |
| 构建 | Vite | 端口 5173，proxy `/api` → `http://127.0.0.1:8000` |
| UI 库 | Element Plus | 表格/表单/菜单/对话框 |
| 状态 | Pinia | 认证状态持久化到 localStorage |
| 路由 | Vue Router 4 | 路由守卫 + 角色守卫 |
| HTTP | Axios | 统一拦截器 |
| 二维码 | qrcode | TOTP 绑定二维码本地生成 |
| 加密 | 浏览器原生 Web Crypto（`crypto.subtle`） | 密码提交前 RSA-OAEP(SHA-256) 加密，**不引入第三方加密库**；需 localhost 或 HTTPS（安全上下文） |

### 运行（约定）

| 动作 | 命令 | 位置 |
|---|---|---|
| 后端开发 | `uvicorn app.main:app --reload` | `backend/` |
| 前端开发 | `npm run dev` | `frontend/` |
| 后端测试 | `pytest` | `backend/` |
| 前端检查 | `npm run type-check && npm run build` | `frontend/` |
| 一键启动（后续 011 交付时补） | `scripts/dev.ps1` / `scripts/dev.sh` | 根目录 |

## 3. 目录结构（约定）

```
mdm-console/
├── specs/                     # SDD：000 宪法 + 每 feature 一个目录
│   └── 001-auth-rbac/         # spec.md →（确认后）plan.md → tasks.md
├── backend/
│   ├── app/
│   │   ├── main.py            # 应用装配：路由注册、异常处理器、启动钩子
│   │   ├── core/              # config、security、deps（鉴权依赖）、exceptions、response
│   │   ├── db/                # engine、session、base
│   │   ├── models/            # SQLAlchemy 模型
│   │   ├── schemas/           # Pydantic 请求/响应模型
│   │   ├── api/               # 路由（薄）：auth.py、admins.py、roles.py、health.py…
│   │   ├── services/          # 业务逻辑（auth、admin、audit…）
│   │   └── audit.py           # 审计写入（独立会话）
│   ├── alembic/ + alembic.ini
│   ├── tests/
│   ├── pyproject.toml
│   └── .env.example
├── frontend/
│   └── src/{api,router,stores,views,components,layouts,utils}
├── docs/                      # 需求梳理（内部口径/对外材料分开管理）
├── scripts/                   # 启动、冒烟脚本（后续）
└── README.md                  # 交付物，后续写
```

## 4. 工程约定

### 4.1 API 约定

- 前缀 `/api`；JSON；**接口字段 camelCase**（Pydantic alias 转换，DB 列 snake_case）。
- 统一响应：`{ "code": 0, "message": "success", "data": ... }`
- 分页：请求 `page`（≥1，默认 1）、`size`（1–100，默认 20）；响应 `data: { items, total, page, size }`
- 时间：UTC、ISO-8601（`2026-12-25T10:00:00Z`）
- 错误码：

| code | HTTP | 含义 |
|---|---|---|
| 0 | 200 | 成功 |
| 1001 | 422 | 参数校验失败（`data.errors` 可含字段明细） |
| 1002 | 401 | 未认证 / 凭证无效 / token 失效 |
| 1003 | 403 | 无权限 |
| 1004 | 404 | 资源不存在 |
| 1005 | 409 | 资源冲突（唯一约束等） |
| 1006 | 400 | 业务规则不满足 |
| 1007 | 400 | 加密凭证无效或已过期（解密失败 / `ts` 超出 ±120s / `nonce` 重放 / `purpose` 不符；不计登录失败次数） |
| 5000 | 500 | 服务器内部错误（不向前端暴露堆栈） |

- 错误响应同结构：`{ "code": ..., "message": "...", "data": null }`。
- OpenAPI 始终可用：`/docs`、`/openapi.json`；`GET /api/health` 公开。

### 4.2 认证与授权（动态角色 · 按接口授权）

- 公开端点仅：`GET /api/health`、`GET /api/auth/public-key`、`POST /api/auth/login`、`POST /api/auth/mfa/verify`；其余全部要求有效 access JWT（`Authorization: Bearer <token>`）。
- 公开端点 `GET /api/auth/public-key` 返回 `{ keyId, algorithm: "RSA-OAEP-256", publicKey }`（SPKI PEM；`Cache-Control: no-store`）；私钥不出任何响应/日志。
- 密码提交（`POST /api/auth/login`、`POST /api/admins`、`POST /api/admins/{id}/reset-password`、`PUT /api/auth/me/password`）一律使用**加密信封**（RSA-2048 OAEP-SHA256 加密 JSON `{purpose, password, ts, nonce}` → Base64，字段 `credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher`）；请求模型 `extra="forbid"`，出现明文密码字段 → 422（1001）；信封失败统一 400（1007）。详见 `specs/001-auth-rbac/spec.md §8.3`。
- 「登录即可」的基础端点（不绑定权限、所有已登录账号可用）：`GET /api/auth/me`、`PUT /api/auth/me/password`。
- 受保护端点按**接口**授权：权限键 = `METHOD 路径模板`（如 `GET /api/admins`、`POST /api/admins/{id}/disable`）；每个受保护端点必须登记进接口权限目录（`GET /api/permissions` 返回，按模块分组）。
- 角色为动态数据：`role`（含 `is_builtin / is_admin / is_default` 标志） + `role_permission`（role_id ↔ 权限键，多对多）；账号（`admin_user.role_id`）**单角色**。授权判定：账号 ACTIVE + token 有效 → `role.is_admin=1` 放行；否则要求权限键 ∈ 角色权限集合（**每次请求实时查库，角色/权限变更即时生效**）。
- 内置角色（用标志位识别，不依赖名称）：
  - 「管理员」：`is_builtin=1, is_admin=1`；不可删、不可改；永远拥有全部接口权限；
  - 「默认角色」：`is_builtin=1, is_default=1`；不可删；名称、描述、接口权限可由管理员调整；初始权限为空；系统始终有且仅有一个默认角色；新建账号未指定角色时自动绑定。
- JWT：HS256；payload：`sub`（管理员 id 字符串）、`pv`（auth_version）、`scope`（`access` / `mfa_setup` / `mfa_verify`）、`exp`、`iat`、`jti`；**不携带角色与权限**。密钥取环境变量 `JWT_SECRET`（默认值只允许本地演示）。
- 授权默认拒绝：不在公开/基础名单内、未登记进权限目录或角色无该接口权限 → 403（1003），写审计 `ACCESS_DENIED`。
- 账号保护：不可删除/禁用自己；不可修改自己的角色；不可使系统失去最后一个 ACTIVE 的「管理员」角色账号。

### 4.3 数据与安全

- 密码 **Argon2id** 哈希（argon2-cffi：`m=65536 KiB, t=3, p=4, hash_len=32, salt=16`，可由 `ARGON2_*` 环境变量覆盖；输出 `$argon2id$v=19$m=...,t=...,p=...$...`，列宽 VARCHAR(255)），不落明文、不进日志、不出现在任何响应；用户名不存在时做 dummy Argon2id 校验防计时枚举。
- TOTP 密钥以 **AES-256-GCM** 密文落库：`v1:<base64(nonce(12)||ciphertext||tag(16))>`；加密密钥取环境变量 `TOTP_ENC_KEY`（32 字节 base64；缺省为开发默认值并启动告警）；明文 Base32 密钥不落库、不进日志/审计（仅 `TOTP_SETUP` 当次响应一次性返回）。
- 密码传输加密：RSA-2048 密钥对；私钥取环境变量 `RSA_PRIVATE_KEY_PEM`（PKCS#8 PEM；未配置则启动生成并仅存于进程内存，重启轮换）；信封校验 `purpose` 逐一匹配接口、`ts` ±120 秒、`nonce` 一次性（内存 TTL 10 分钟）；信封失败统一文案「加密凭证无效或已过期」且不计登录失败次数。
- 敏感字段（password_hash、totp_secret 及密文、RSA 私钥、TOTP_ENC_KEY、信封原文）永不出现在 API 响应、日志、审计 detail 中。
- 登录失败文案统一「用户名或密码错误」，不泄露账号是否存在、是否被锁定；锁定期间即使密码正确也返回同一文案。
- 时间统一存 UTC；DB 默认值由应用写入（不用数据库方言函数，保证 SQLite/PostgreSQL 双兼容）。

### 4.4 审计（跨 feature 约定）

- 核心写操作与安全事件必须写 `audit_log`；**用独立会话/事务写入**，不随业务事务回滚丢失。
- 字段：`actor_type`（ADMIN / ANONYMOUS / SYSTEM）、`actor_id`、`actor_username`、`action`、`target_type`、`target_id`、`result`（SUCCESS / FAIL）、`detail`、`ip`、`created_at`。
- `action` 为大写下划线，如 `AUTH_LOGIN_SUCCESS`、`ADMIN_CREATE`、`ACCESS_DENIED`。
- 哈希链、查询、导出在 007 审计 feature 实现；其字段（prev_hash / record_hash）届时通过迁移新增。

### 4.5 代码约定

> 详细规范（分层职责、命名、Pydantic/异常/安全原语红线、DB 与迁移、测试命名 AC 编号、前端组件与加密红线、Git 提交、评审清单、维护清单）见 **`docs/development-standards.md`**，前后端实现与评审以此为准。

- 后端：类型注解齐全；业务规则放 `services/`，路由薄；不在路由里写 SQL；业务错误统一抛业务异常（带 code / message / http_status）。
- 前端：`<script setup lang="ts">`；所有请求集中在 `src/api/`；统一 axios 拦截器处理 token 注入与 401/403；页面在 `views/`，布局在 `layouts/`。
- 标识符英文；文档与提交信息可用中文。

## 5. SDD 流程（每个 feature 必走，未冻结 spec 不写代码）

1. **需求沟通**：与用户确认该 feature 的边界、规则与取舍；结论记入 spec 的「需求澄清记录」。
2. **Spec**：写 `specs/NNN-<name>/spec.md`（背景、范围、用户故事、Given/When/Then 验收标准 AC、数据模型、API 契约、边界场景、非目标、开放问题）。状态 `Draft` → 用户确认后置 `Approved`（冻结）。
3. **Plan**：`plan.md`（技术方案、模块划分、依赖、实现顺序、风险）。
4. **Tasks**：`tasks.md`（可勾选任务，标依赖与对应 AC）。
5. **Implement**：按 tasks 实现后端 + 前端。
6. **Verify**：每条 AC 有自动化测试（后端 pytest；前端 type-check / build + 页面实测）；输出验证记录 `docs/verification/NNN-*.md`；用户验收后进入下一 feature。

实现中发现需要改规格的：先改 spec、告知用户，再继续。

## 6. 质量门禁

- 后端：`pytest` 全绿、`ruff` 无错误、`/api/health` 与 `/docs` 可访问。
- 前端：`npm run type-check`、`npm run build` 通过；关键页面实际打开检查通过。
- AC 覆盖矩阵 100% 有对应测试；未覆盖项必须写明原因。
- 不引入 plan 未声明的重型依赖。
- 开发与评审遵循 `docs/development-standards.md`（其中提交前检查清单与评审要点为门禁的一部分）。

## 7. Feature 路线图（按序，每个先沟通需求再写 spec）

| # | Feature | 范围摘要 |
|---|---|---|
| 001 | 认证与角色权限 | 登录 + TOTP 双因素 + 动态角色（接口级授权、内置管理员/默认角色、账号单角色、改绑即时生效）+ 管理员管理 + 改密 + 密码加密（Argon2id 存储、TOTP 密钥 AES-GCM、RSA 信封传输防重放）+ 审计埋点（当前） |
| 002 | 设备注册与分组 | 注册令牌、设备入网、分组 CRUD、成员管理、设备列表 |
| 003 | 设备心跳与在线状态 | 心跳、lastSeenAt、在线派生、版本/ROM/SPL 上报 |
| 004 | 策略管理与冲突检测 | 策略模板 CRUD、字段校验、分配、冲突提示 |
| 005 | 策略下发与回执对账 | 指令生成/拉取/回执、双层状态、drift、生效策略 |
| 006 | 设备模拟器 | 模拟注册 / 心跳 / 拉指令 / 回执 |
| 007 | 审计日志 | 查询、详情、哈希链校验、导出、拒绝留痕 |
| 008 | 安全补丁合规 | 补丁库、SPL 三态判定、合规报告、缺口清单 |
| 009 | 版本兼容矩阵 | Android 版本 × ROM 支持矩阵、版本分布 |
| 010 | 仪表盘 | 汇总指标 |
| 011 | 交付材料 | README、部署说明、测试记录、演示脚本 |

> **待改进优化点（跨 feature 台账）见 `specs/backlog.md`**：A~G 盲区 + H 组高并发/可扩展部署项逐条标注「已覆盖 / 已排期 / 待澄清 / 后续迭代 / 商务待办」；每个 feature 写 spec 时须核对本表，涉及条目要落进 AC 或边界场景，完成后回填状态。
