# MDM Console — Android 设备管理平台管理后台（Demo）

> 面向外包投递的 **MDM（Mobile Device Management）管理后台**可运行 Demo：Python FastAPI 后端 + Vue 3 管理台，本地单机即可跑通「登录 → 双因素绑定 → 动态角色授权 → 账号管理 → 审计落库 → 注册令牌 → 设备入网 → 设备分组 → 心跳与在线状态 → 策略与冲突检测」全链路。

**阶段**：`Phase 1 · 001 认证与角色权限 + 012 导航分组与模块化 + 002 设备注册与分组 + 003 设备心跳与在线状态 + 004 策略管理与冲突检测 已完成` ｜ **后端**：`pytest 205 passed` · `ruff 0 error` · 001/002/003/004 AC 全覆盖 · 独立 E2E 100/100 断言 ｜ **前端**：`type-check` / `build` 通过 · 012 浏览器独立验收 24/24 · 002 浏览器独立验收 129/129（含 P1 修复后复验）· 003 浏览器独立验收 70/70 · 004 浏览器独立验收 79/79
**技术栈**：`Python 3.13` ｜ `FastAPI` ｜ `SQLAlchemy 2.0` ｜ `SQLite / PostgreSQL` ｜ `Vue 3` ｜ `TypeScript strict` ｜ `Vite` ｜ `Element Plus`

**一览**：[项目定位](#这个项目是什么) · [亮点](#亮点专业度) · [快速开始](#快速开始) · [演示导览](#演示导览3-分钟) · [已实现](#已实现001-认证与角色权限--002-设备注册与分组--003-设备心跳与在线状态--004-策略管理与冲突检测) · [后续规划](#未实现--后续规划) · [文档导航](#文档导航)

---

## 这个项目是什么

- **是什么**：一套 Android 设备管理平台（MDM）的**管理后台**演示实现 —— 管理员侧负责账号/角色/权限、设备与分组、策略下发与对账、补丁合规；已完成的 001 做「谁能登录、能做什么、做过什么留痕」这层地基，002 做「设备如何安全入网、如何分组管理」。
- **为什么做**：对应「长期开发和维护 Android 设备管理平台」类外包项目的技术评估场景 —— 用可跑、可测、可评审的代码 + SDD 文档，展示工程能力与交付方式，而不是只有 PPT。
- **当前进度**：`001 认证与角色权限`、`012 导航分组与模块化`、`002 设备注册与分组`、`003 设备心跳与在线状态`、`004 策略管理与冲突检测` 已完成并验证（后端 + 前端 + 测试 + 文档）；`005~011` 为规划中的后续 feature（见 [路线图](#未实现--后续规划)）。

| 层 | 选型 | 备注 |
|---|---|---|
| 后端 | Python 3.13 · FastAPI · Pydantic v2 · SQLAlchemy 2.0 · Alembic | 字段 camelCase 对外，DB 列 snake_case；统一响应 `{code, message, data}` |
| 前端 | Vue 3（`<script setup>`）· TypeScript `strict` · Vite 6 · Element Plus · Pinia · Vue Router 4 · Axios | 端口 5173，`/api` 代理到 `127.0.0.1:8000` |
| 安全原语 | PyJWT（HS256）· argon2-cffi（Argon2id）· cryptography（RSA-OAEP / AES-256-GCM）· pyotp | 前端用浏览器原生 Web Crypto，不引入第三方加密库 |
| 数据库 | SQLite 单文件 `backend/mdm.db`（默认）· PostgreSQL（仅改连接串） | 时间统一 UTC；不依赖数据库方言函数 |
| 测试 | pytest（205 项：001 共 76 项 + 002 共 46 项 + 003 共 37 项 + 004 共 46 项）· 独立 E2E 脚本（100 项断言，001 黑盒）· 浏览器独立验收（012 24 项、002 129 项、003 70 项、004 79 项）· ruff（lint）· vue-tsc（类型检查） | 每条 AC 对应自动化用例 |

---

## 亮点（专业度）

1. **动态角色 + 接口级授权**：权限键 = `METHOD 路径模板`（如 `GET /api/admins`），角色的接口权限是数据而不是写死的枚举；角色改权、账号改绑**即时生效**（每请求实时查库、不做跨请求缓存）。
   *验证*：角色管理里给默认角色勾上 `GET /api/admins` → 用该角色账号重新登录即出现「账号管理」菜单；取消勾选后刷新即消失。
2. **TOTP 双因素**：所有账号首次登录强制绑定（二维码本地生成 + 手动密钥），30 秒步长验证码同码只接受一次；管理员可重置 TOTP 使其重新绑定。
3. **密码存储 Argon2id**：`m=65536 KiB, t=3, p=4, hash_len=32, salt=16`（`ARGON2_*` 可调）；用户名不存在时做 dummy 校验防计时枚举；登录失败统一文案。
4. **TOTP 密钥加密落库**：AES-256-GCM 密文 `v1:<base64(nonce‖ciphertext‖tag)>`，明文 Base32 密钥不落库、不进日志，仅绑定当次响应返回。
5. **密码传输全程密文**：浏览器 RSA-2048 OAEP(SHA-256) 信封加密 JSON `{purpose, password, ts, nonce}`；服务端校验 `purpose` 逐接口匹配、`ts` ±120 秒、`nonce` 一次性（TTL 10 分钟）；失败统一 400/`1007` 且**不计登录失败次数**。
6. **拒绝明文密码字段**：提交密码的 4 个接口请求模型 `extra="forbid"`，出现 `password` 等明文字段直接 422/`1001`；抓包可见登录/新增/重置/改密请求体只有 `credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher`。
7. **统一契约 + 审计埋点**：错误码 `0 / 1001~1007 / 5000` 可机读；核心写操作与安全事件（登录成败、越权拒绝、角色/账号变更）写 `audit_log`，**独立会话**写入不随业务回滚丢失，`detail` 不落敏感信息。
8. **质量可验证**：后端 205 项 pytest 覆盖 001 的 AC-01~AC-54、002 的 AC-01~AC-54、003 的 AC-01~AC-46 与 004 的 AC-01~AC-45/AC-55（含伪造、过期、重放、purpose 错配、明文字段拒绝、设备令牌吊销、分组非空不可删、TTL 边界闭区间、冻结时钟翻转、审计 detail 500 字符退化、策略体白名单越界/未知字段/空 body、状态机非法流转、分配幂等、冲突裁定优先级与严格度、删除清理联动等正负向用例）；另有一份不依赖测试内部 helper 的独立 E2E 脚本（`scripts/e2e_001_smoke.py`，自建 RSA 信封与 TOTP、自起真实服务与临时库，100 项断言全过，含存储密文核对与审计 19 个 action 触发）；前端 type-check / build 通过，真实浏览器完成 001 的 8 项联调、012 的 24 项、002 的 129 项、003 的 70 项与 004 的 79 项独立验收。

---

## 快速开始

**前置**：Python 3.13、Node 22 / npm 10（Windows / macOS / Linux 均可；下面 Windows 为主，git bash 命令同列）。

### 1）后端（在 `mdm-console/backend` 下）

```bash
cd mdm-console/backend

# 建虚拟环境并激活（Windows PowerShell）
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
# git bash / macOS / Linux：
#   python3 -m venv .venv && source .venv/Scripts/activate   （Windows git bash）
#   python3 -m venv .venv && source .venv/bin/activate       （macOS / Linux）

# 安装（含 dev：pytest / httpx / ruff）
pip install -e ".[dev]"

# 准备配置：复制 .env.example 为 .env（.env 已在 .gitignore，不会入库）
cp .env.example .env            # git bash；PowerShell：Copy-Item .env.example .env
# 也可以完全不建 .env，全部走代码内默认值（仅供本地演示）

# 启动（必须在本目录执行：.env 与 SQLite 文件路径都相对当前工作目录）
uvicorn app.main:app --reload
```

首次启动会**自动执行 Alembic 迁移 + 幂等种子**（内置「管理员」「默认角色」两个角色 + 账号 `admin`），数据库文件默认在 `backend/mdm.db`。

验证后端已就绪：

| 地址 | 期望 |
|---|---|
| `http://127.0.0.1:8000/api/health` | `{"code":0,"message":"success","data":{"status":"ok"}}` |
| `http://127.0.0.1:8000/docs` | Swagger UI（OpenAPI 始终可用，`/openapi.json` 同） |
| `http://127.0.0.1:8000/api/auth/public-key` | 返回 `keyId` / `algorithm: RSA-OAEP-256` / `publicKey`（SPKI PEM） |

### 2）前端（另开一个终端，在 `mdm-console/frontend` 下）

```bash
cd mdm-console/frontend

npm install
# 若报 CERT_HAS_EXPIRED（本机 npm 全局 registry 证书过期），换镜像源即可：
#   npm install --registry=https://registry.npmmirror.com

npm run dev
```

浏览器打开 **`http://localhost:5173`**（或 `http://127.0.0.1:5173`）。
> 必须用 `localhost` / `127.0.0.1` 访问：前端加密依赖 Web Crypto，非安全上下文（如 `http://192.168.x.x`）浏览器会拒绝提供 `crypto.subtle` —— 这是设计约束，不是缺陷。

### 3）登录与首次绑定 TOTP

- 种子账号：**`admin` / `Admin@12345`**（仅本地演示用，切勿用于生产）。
- 首次登录会进入 `TOTP_SETUP`：页面展示二维码 + **手动密钥**；用手机身份验证器 App 扫码（或输入密钥），再填入 6 位验证码完成绑定，之后进入控制台。
- 没有手机验证器时，可用后端 venv 里的 `pyotp` 按页面上的手动密钥直接算码：

```bash
# 在 mdm-console/backend 下，把 <手动密钥> 换成页面显示的那串
.venv/Scripts/python.exe -c "import sys, pyotp; print(pyotp.TOTP(sys.argv[1]).now())" <手动密钥>
# macOS / Linux 把解释器换成 .venv/bin/python
```

### 4）一键验证

```bash
# 后端：测试 + lint
cd mdm-console/backend && pytest && ruff check .

# 前端：类型检查 + 构建
cd mdm-console/frontend && npm run type-check && npm run build
```

当前结果：`pytest` 205 passed（001 76 项 + 002 46 项 + 003 37 项 + 004 46 项，AC 全绿）、`ruff check` 0 错、`type-check` 0 错、`build` 成功、独立 E2E 100/100 PASS、012 浏览器验收 24/24 PASS、002 浏览器独立验收 129/129 PASS（含 P1 修复后复验）、003 浏览器独立验收 70/70 PASS、004 浏览器独立验收 79/79 PASS。
验证记录：[`mdm-console/docs/verification/001-auth-rbac.md`](./mdm-console/docs/verification/001-auth-rbac.md)（001 测试命令与通过数、AC 覆盖表、独立 E2E 100 项断言、存储核对、页面实测记录）、[`mdm-console/docs/verification/002-device-groups.md`](./mdm-console/docs/verification/002-device-groups.md)（002 门禁、AC 覆盖表、129 项浏览器与设备端实测、存储/审计核对、P1 缺陷修复与复验）、[`mdm-console/docs/verification/003-device-heartbeat.md`](./mdm-console/docs/verification/003-device-heartbeat.md)（003 门禁与 001/002 回归、AC 覆盖表、70 项浏览器实测、存储/审计核对）、[`mdm-console/docs/verification/004-policies.md`](./mdm-console/docs/verification/004-policies.md)（004 门禁与 001~003 回归、AC-01~AC-59 覆盖表、142 项接口黑盒 + 79 项真实浏览器实测、存储/审计/冲突实时性核对、DoD 结论）。

---

## 演示导览（3 分钟）

1. **登录**：`http://localhost:5173` 用 `admin / Admin@12345` 登录 → 首次强制绑定 TOTP（扫码或手动密钥 + 6 位码）→ 进入「工作台 → 总览」（`/overview`）。
2. **看权限底座**：左侧一级菜单「工作台 / 系统管理 / 个人中心」；「系统管理」下「账号管理」（`/system/admins`）与「角色管理」（`/system/roles`）可用；「角色管理」里能看到「管理员」（内置、不可改、拥有全部接口权限）与「默认角色」（内置、初始 0 权限、可改）。
3. **改权限**：给「默认角色」勾选 `GET /api/admins`（可先只勾这一个）并保存。
4. **建账号**：「系统管理 → 账号管理 → 新增」，角色留空（自动绑定默认角色），提交密码时抓包可见请求体只有 `passwordCipher`。
5. **验证即时生效**：用新账号登录并绑定 TOTP → 「系统管理」下只显示「账号管理」，没有「角色管理」；地址栏直接访问 `/system/roles` 会被路由守卫拦回 `/overview` 并提示「无权限」（后端同样会 403/`1003` 并写审计 `ACCESS_DENIED`）。
6. **验证收回**：用 admin 取消该角色的 `GET /api/admins` → 新账号刷新页面，「系统管理」分组自动隐藏。
7. **验证吊销**：任一账号进入「个人中心 → 账号安全」（`/profile/security`）修改密码，成功后强制回到登录页，旧 access token 立即失效（`auth_version` 递增）；账号管理里可重置密码 / 解锁 / 重置 TOTP / 禁用 / 删除。
8. **设备入网与分组（002）**：进入「设备管理 → 注册令牌」（`/enrollment-tokens`）新建令牌（可预绑分组）→ 明文仅展示一次 → 点「模拟注册」生成模拟设备并一次性展示设备令牌；「设备列表」（`/devices`）可见该设备及其归属/资产字段，「分组管理」（`/device-groups`）可增删成员；禁用设备后其设备令牌即时失效（`/api/device/v1/me` 返回 401/`1002`）。
9. **心跳与在线状态（003）**：回到「设备列表」（`/devices`），新注册设备「在线状态」为「离线」→ 点行内「模拟心跳」（或设备端 `POST /api/device/v1/heartbeat`）→ 该行变「在线」并更新「最后心跳」；用「在线状态」下拉筛「离线」该行消失、筛「在线」可见；列表每 15 秒静默刷新，超过 90 秒（`HEARTBEAT_ONLINE_TTL_SECONDS`）无心跳自动回「离线」；心跳携带的 Android 版本 / ROM / 安全补丁级别发生变化时会更新设备信息并写一条 `DEVICE_METADATA_CHANGED` 审计（连续心跳本身不写审计）。
10. **策略与冲突（004）**：进入「策略管理 → 策略列表」（`/policies`）点「新建策略」→ 填名称/优先级并在动态字段区启用 2 个以上控制项（如禁相机=true、密码最小长度=8）→ 保存为草稿 → 行内「启用」→ 「分配」到某分组或某台设备；再建第二条策略（同字段不同值、优先级更高）并分配到同一分组 → 进入「冲突检测」（`/policy-conflicts`）可见该字段冲突项、涉及策略与取值以及「建议按此裁定」标识；停用其中一条后冲突立即消失；「版本」可查看每次修改的只追加快照。

---

## 已实现（001 认证与角色权限 · 002 设备注册与分组 · 003 设备心跳与在线状态 · 004 策略管理与冲突检测）

| 能力 | 已实现内容 | 对应 |
|---|---|---|
| 认证 | 密码登录（密文信封）→ TOTP 二次绑定/校验 → access JWT；`GET /api/auth/me` 返回本人 + 角色 + 有效权限 | AC-01~AC-17、AC-21~AC-22 |
| 密码加密 | Argon2id 存储；TOTP 密钥 AES-256-GCM；RSA-2048 信封 + `purpose/ts/nonce` 防重放；明文密码字段拒绝；1007 不计失败次数 | AC-43~AC-54 |
| 动态角色与权限 | 15 个接口权限键按模块分组（`GET /api/permissions`）；角色 CRUD + 整体替换权限；内置管理员/默认角色标志位保护；管理员角色全权限放行；未登记端点默认拒绝 | AC-33、AC-35~AC-42 |
| 账号管理 | 分页列表（keyword 模糊匹配）、新增（默认角色回填）、改显示名、改绑角色、启用/禁用、删除、重置密码、解锁、重置 TOTP；账号保护（不可删/禁自己、不可改自己角色、不可失去最后一个管理员） | AC-23~AC-29 |
| 改密 | 本人改密（双信封：当前密码 + 新密码，各自独立 nonce）；成功后 `auth_version+1` 吊销旧 token | AC-18~AC-20 |
| 审计埋点 | 登录成败、TOTP 绑定/失败、改密、账号/角色增删改、重置/解锁、越权拒绝等事件落 `audit_log`（独立会话）；`detail` 不含敏感信息 | 分散在 AC-04 / AC-07 / AC-11 / AC-20 / AC-24~AC-33 等 |
| 锁定与防枚举 | 连续 5 次失败锁定 15 分钟（期间正确密码也返回同一文案）；不存在用户走 dummy Argon2id 校验 | AC-02~AC-07、AC-52 |
| 前端 | 登录/绑定 TOTP 页、工作台总览、账号管理（`/system/admins`）、角色管理（`/system/roles`）、个人中心账号安全（`/profile/security`）与改密对话框；配置驱动的一级菜单分组按权限显隐 + 路由守卫；401 清态回登录；`1007` 自动重取公钥重试 | AC-55~AC-64、012 AC-01~AC-08 |
| 设备注册与分组 | 注册令牌（一次性/限时/可吊销/预绑分组，仅存 SHA-256）、设备注册与设备令牌鉴权（`/api/device/v1/*`）、设备主数据与归属/资产字段、状态机与即时吊销、多对多分组与成员管理、模拟注册入口；10 个新权限键（全量 25）+ 13 个新审计 action（全量 32） | 002 AC-01~AC-54 |
| 设备管理前端 | 一级菜单新增「设备管理」分组：注册令牌（`/enrollment-tokens`，创建一次性明文展示 / 吊销 / 模拟注册）、设备列表（`/devices`，编辑 / 启停 / 删除）、分组管理（`/device-groups`，CRUD + 成员管理弹窗）；路由守卫按 `meta.permission` 拦截 | 002 AC-43~AC-50 |
| 设备心跳与在线状态 | 设备端 `POST /api/device/v1/heartbeat`（设备令牌鉴权，返回 `serverTime / nextHeartbeatSeconds / lastSeenAt / metadataChanged`）；在线状态读取时按 `lastSeenAt` + TTL（默认 90 秒，纯派生不落库、无后台任务）；心跳携带 Android 版本 / API level / ROM / SPL 变化即更新设备并写 1 条 `DEVICE_METADATA_CHANGED` 审计（连续心跳不写审计、detail ≤500 字符合法 JSON）；管理端 `GET /api/devices` 新增 `online` 字段与 `online=true/false` 筛选；`POST /api/devices/{id}/simulate-heartbeat` 模拟心跳（复用 `PUT /api/devices`，**不新增权限键，仍 25**；审计 action 32→33；无新迁移） | 003 AC-01~AC-46 |
| 设备在线可视化 | 设备列表新增「在线状态」列（在线/离线 tag）与「最后心跳」列、在线状态筛选（全部/在线/离线）、行内「模拟心跳」按钮（需 `PUT /api/devices` 权限）、每 15 秒静默轮询刷新（保留筛选与页码、离开页面即停） | 003 AC-36~AC-42 |
| 策略管理与版本 | 9 个白名单控制项（带类型/范围/`minApiLevel` 严格校验）、策略 CRUD 与状态机（DRAFT/ACTIVE/DISABLED，非法流转 400/`1006`、重复启停幂等）、显式 `priority` 1~100、每次修改 `version+1` 并写 `policy_version` 只追加快照（创建即 v1）、分组 + 单设备批量幂等分配、低版本已分配设备的 `fieldWarnings` 兼容提示（不阻断）、删除分组/设备时同事务清理分配；**12 个新权限键（25→37，新增「策略管理」模块）+ 7 个新审计 action（33→40）**、迁移 `0003_policies`（3 张新表，可升降级） | 004 AC-01~AC-45、AC-55~AC-57 |
| 策略冲突检测 | `GET /api/policy-conflicts` 读时实时计算（不落表不缓存）：仅 ACTIVE 策略参与，同设备经分组/直挂命中多策略且同字段取值不同即冲突；按字段聚合涉及策略与取值（优先级降序 + 严格度降序）、裁定预览 `preferredPolicyId`（优先级高者胜，并列取更严格值：bool true / 密码长度大 / 锁屏超时小）、受影响设备数与设备清单（>50 截断）、支持 `policyId` 过滤；前端「冲突检测」页展示字段中文标签、建议裁定标识与策略过滤 | 004 AC-28~AC-36、AC-51 |
| 策略管理前端 | 一级菜单新增「策略管理」分组：策略列表（`/policies`，筛选/分页/新建/编辑/分配/版本/启停/删除）、冲突检测（`/policy-conflicts`）；动态字段表单（由 `GET /api/policy-fields` 渲染 bool 开关 / int 数字输入，仅提交已设置字段，至少 1 项）、分配弹窗（分组多选 + 设备勾选 + 已分配列表移除）、版本历史抽屉（倒序时间线只读 JSON） | 004 AC-46~AC-54 |

接口契约见 [`specs/001-auth-rbac/spec.md`](./mdm-console/specs/001-auth-rbac/spec.md) §8（公开 4 个端点 + 基础 2 个 + 受保护 15 个权限键，002 后增至 25 个）、[`specs/002-device-groups/spec.md`](./mdm-console/specs/002-device-groups/spec.md) §3（设备端 2 个 + 管理端 16 个）、[`specs/003-device-heartbeat/spec.md`](./mdm-console/specs/003-device-heartbeat/spec.md) §3（设备端心跳 1 个 + 管理端模拟心跳 1 个；`GET /api/devices` 增 `online`）与 [`specs/004-policy-conflicts/spec.md`](./mdm-console/specs/004-policy-conflicts/spec.md) §3（策略管理 12 个新端点；权限键 25→37、审计 action 33→40、OpenAPI 41→53 操作）。

---

## 未实现 / 后续规划

### 路线图（按序，每个 feature 先冻结 spec 再写代码）

| # | Feature | 范围摘要 |
|---|---|---|
| 005 | 策略下发与回执对账 | 指令生成/拉取/回执、双层状态（下发成功 ≠ 生效）、drift、生效策略 |
| 006 | 设备模拟器 | 模拟注册 / 心跳 / 拉指令 / 回执（联调期不依赖真机） |
| 007 | 审计日志 | 查询、详情、哈希链校验、导出、拒绝留痕 |
| 008 | 安全补丁合规 | 补丁基线库、SPL 三态判定、合规报告、缺口清单 |
| 009 | 版本兼容矩阵 | Android 版本 × ROM 支持矩阵、版本分布 |
| 010 | 仪表盘 | 汇总指标 |
| 011 | 交付材料 | 部署说明、测试记录、演示脚本、CI 配置 |

### 已知限制（诚实声明，均为演示形态的自觉取舍）

- **策略列表行操作按钮未按写权限裁剪（004 已知口径）**：`/policies` 的「编辑 / 分配 / 版本 / 启用 / 停用 / 删除」行按钮对只读账号仍可见（仅「新建策略」按 `POST /api/policies` 隐藏）；安全边界由后端 12 个策略端点逐一 403/`1003` + 审计兜底，按钮级裁剪列入后续迭代统一处理。
- **策略为演示级白名单**：策略体仅支持 9 个预置控制项（`minApiLevel` 为演示基线元数据，真实项目按 Android Enterprise / DevicePolicyManager 校准）；冲突检测为读时内存计算（按字段聚合、设备清单超 50 条截断），海量设备规模治理见 backlog H9/H5；最终生效策略计算与下发归 005。
- **在线状态为读取时派生**：`online` 由 `lastSeenAt` 与 TTL（默认 90 秒，`HEARTBEAT_ONLINE_TTL_SECONDS`）在每次读取时计算，不落 `online` 列、无后台任务与离线事件告警；心跳只更新单列 `last_seen_at` 且不逐条写审计（高并发写放大治理见 backlog H9，属后续迭代）。
- **单实例演示形态**：防重放 `nonce` 与一次性 `mfaToken` 存于进程内存；数据库为 SQLite 单文件；审计每次独立会话。多实例/多 worker 部署前必须改 Redis + PostgreSQL，并固定 `RSA_PRIVATE_KEY_PEM` / `TOTP_ENC_KEY`（否则各实例密钥不同会频繁 `1007` / 绑定失效）。
- **未配置 `RSA_PRIVATE_KEY_PEM` 时**：启动生成临时密钥对（仅内存），重启即轮换 —— 已打开的旧页面提交时会收到 `1007` 并自动重取公钥重试；配置固定私钥后不再轮换。
- **未配置 `TOTP_ENC_KEY` 时**：使用开发默认值并在启动日志告警；更换密钥后需管理员重置 TOTP。
- **PostgreSQL 切换**：代码层不依赖方言函数、仅改 `DATABASE_URL` 即可切，但 Demo 阶段未对 PG 实测（待核实项，对外不作承诺）。
- **前端体积**：Element Plus 全量引入，首屏 JS chunk 约 1.15 MB（压缩前），未做按需引入与拆包优化。
- **浏览器验证范围**：仅本机 Chromium（Edge headless + CDP）做过页面实测；Firefox / Safari 未实测。
- **未做生产化**：HTTPS 终止、限流（IP/网关）、监控告警、备份与恢复演练、KMS/密钥托管、CI 流水线均未实现（计划 011 与后续迭代）。
- **明确不做**（001 非目标）：SSO/LDAP、多租户、真实 Android 客户端、Google AMAPI / Android Enterprise 接入。

### 待改进优化点入口

招标文字之外、落地前建议确认或补齐的事项，统一登记在 [`specs/backlog.md`](./mdm-console/specs/backlog.md)：A~G 盲区 + **H 组高并发/可扩展部署 H1~H10**，逐条标注 `已覆盖 / 已排期 / 待澄清 / 后续迭代 / 商务待办`。

---

## 安全设计速览

| 主题 | 实现 |
|---|---|
| 密码存储 | Argon2id `m=65536 KiB, t=3, p=4, hash_len=32, salt=16`，输出 `$argon2id$v=19$...`；不落明文、不进日志、不出现在任何响应 |
| TOTP 密钥 | AES-256-GCM 密文 `v1:<base64(nonce12‖ct‖tag16)>`；密钥取 `TOTP_ENC_KEY`（32 字节 base64） |
| 密码传输 | RSA-2048 OAEP(SHA-256)；信封 `{purpose, password, ts, nonce}`；`purpose` ∈ `LOGIN / CREATE_ADMIN / RESET_PASSWORD / CHANGE_PASSWORD`；`ts` ±120 s；`nonce` 一次性 TTL 10 分钟 |
| 信封失败 | 统一 400 / code `1007`，文案「加密凭证无效或已过期」；**不计**登录失败次数，但写审计留痕 |
| 明文字段 | 4 个密码提交接口 `extra="forbid"`：出现 `password` 等 → 422 / `1001`；响应不回显输入值 |
| 登录防护 | 5 次/15 分钟锁定；失败文案统一「用户名或密码错误」；不存在用户做 dummy Argon2id 防计时枚举 |
| JWT | HS256，payload 只有 `sub / pv / scope / exp / iat / jti`，**不含角色与权限**；每请求实时查库授权；`pv == auth_version` 校验，改密/重置/禁用即时吊销；改绑角色不吊销、权限即时生效 |
| 授权默认拒绝 | 不在公开/基础名单、未登记进权限目录、角色无该权限 → 403 / `1003` + 审计 `ACCESS_DENIED` |
| 审计 | `audit_log` 用独立会话写入（不随业务回滚丢失）；记录 `actor / action / target / result / detail / ip / created_at`；`detail` 不落密码、密钥、信封原文 |
| 前端红线 | 密码只在表单组件本地 `ref` 中存在，提交后清空；不写 store / storage / console / URL；token 之外的一次性凭证不落 storage |

---

## 目录结构

```
mdm-console/
├── specs/                              # SDD 文档
│   ├── 000-constitution.md             # 项目宪法（技术栈、API 约定、SDD 流程、路线图）
│   ├── backlog.md                      # 待改进优化点清单（A~G + H 组）
│   ├── 001-auth-rbac/{spec,plan,tasks}.md
│   ├── 002-device-groups/{spec,plan,tasks}.md
│   ├── 003-device-heartbeat/{spec,plan,tasks}.md
│   ├── 004-policy-conflicts/{spec,plan,tasks}.md
│   └── 012-navigation-modularity/{spec,plan,tasks}.md
├── docs/                               # 需求分析、盲区补充、开发规范、用例、验证记录（verification/）
├── backend/                            # Python 3.13 + FastAPI
│   ├── app/
│   │   ├── main.py                     # 应用装配：路由、异常处理器、lifespan（迁移→种子）
│   │   ├── audit.py                    # 审计写入（独立会话）
│   │   ├── core/                       # 共享基础设施：config crypto security deps permissions exceptions response clock constants api_model
│   │   ├── db/                         # session.py migrate.py seed.py
│   │   ├── models/                     # __init__.py（Role/RolePermission/AdminUser/AuditLog）+ enums.py
│   │   └── modules/                    # 按业务域分包
│   │       ├── auth/                   # api.py schemas.py service.py password_policy.py
│   │       ├── system/                 # api/{admins,roles,permissions}.py + schemas/ + services/
│   │       ├── device/                 # api/{device_portal,devices,groups,tokens}.py + schemas.py + service.py + device_auth.py + presence.py
│   │       ├── policy/                 # api/{policies,conflicts}.py + policy_fields.py + schemas.py + service.py + conflicts.py
│   │       └── health/api.py
│   ├── alembic/ + alembic.ini          # 迁移（0001_init_auth_rbac → 0002_device_groups → 0003_policies）
│   ├── tests/                          # 20 个 test_*.py（205 项）+ conftest.py support.py support_002.py support_004.py
│   ├── pyproject.toml                  # 依赖与 pytest / ruff 配置
│   └── .env.example                    # 环境变量样例（复制为 .env）
├── scripts/                            # 独立验收脚本（e2e_001_smoke.py：黑盒 E2E，不依赖 tests/ 内部 helper）
└── frontend/                           # Vue 3 + TS strict + Vite
    ├── src/
    │   ├── router/
    │   │   ├── index.ts                # 路由表 + 守卫（仅新路径 /system/*、/profile/*）
    │   │   └── menus.ts                # 一级菜单配置（工作台/系统管理/个人中心）
    │   ├── layouts/AppLayout.vue       # 按 menus.ts 渲染分组菜单 + 顶栏
    │   ├── modules/                    # 按业务域分包
    │   │   ├── auth/                   # api.ts + views/LoginView + components/ChangePasswordDialog + composables/
    │   │   ├── overview/views/         # OverviewView.vue
    │   │   ├── device/                 # api/{devices,groups,tokens}.ts + views/ + components/
    │   │   ├── policy/                 # api/{policies,conflicts}.ts + views/{PoliciesView,PolicyConflictsView} + components/{PolicyEditDialog,PolicyAssignDialog,PolicyVersionsDrawer}
    │   │   ├── system/                 # api/ + views/{AdminsView,RolesView} + components/PermissionTree
    │   │   └── profile/views/          # ProfileSecurityView.vue（账号安全）
    │   ├── shared/                     # 跨模块共享：http.ts、crypto.ts、format.ts、validators.ts、types/
    │   ├── stores/auth.ts              # 认证状态（仅 token 持久化）
    │   └── assets/styles/main.css      # 全局样式
    ├── vite.config.ts                  # 端口 5173，proxy /api → http://127.0.0.1:8000
    └── package.json                    # scripts: dev / build / type-check / preview
```

---

## 文档导航

| 文档 | 说明 |
|---|---|
| [`mdm-console/specs/000-constitution.md`](./mdm-console/specs/000-constitution.md) | 项目宪法：技术栈锁定、目录约定、统一响应/错误码、认证与授权、审计约定、SDD 流程、路线图 |
| [`mdm-console/specs/001-auth-rbac/spec.md`](./mdm-console/specs/001-auth-rbac/spec.md) | 001 规格（Approved v3）：用户故事与 AC-01~AC-64、数据模型、API 契约、加密信封协议、审计事件、DoD |
| [`mdm-console/specs/001-auth-rbac/plan.md`](./mdm-console/specs/001-auth-rbac/plan.md) | 001 技术方案：依赖、模块划分、实现顺序、AC 覆盖矩阵 |
| [`mdm-console/specs/001-auth-rbac/tasks.md`](./mdm-console/specs/001-auth-rbac/tasks.md) | 001 任务清单（T01~T30，标依赖与对应 AC） |
| [`mdm-console/specs/backlog.md`](./mdm-console/specs/backlog.md) | 待改进优化点清单（A~G 盲区 + H 组高并发/可扩展部署），按状态回填 |
| [`mdm-console/docs/01-requirements-analysis.md`](./mdm-console/docs/01-requirements-analysis.md) | 需求梳理与盲区补全（读懂需求、首次沟通提问清单、报价口径底稿） |
| [`mdm-console/docs/requirements-gaps-backend.md`](./mdm-console/docs/requirements-gaps-backend.md) | 后端/协议/安全/一致性视角的隐性需求（B01~B18） |
| [`mdm-console/docs/requirements-gaps-qa.md`](./mdm-console/docs/requirements-gaps-qa.md) | 测试/兼容/补丁核验/回归视角的隐性需求（G-01~G-15） |
| [`mdm-console/docs/requirements-gaps-devops.md`](./mdm-console/docs/requirements-gaps-devops.md) | 部署/运维/交付/协作/报价结构视角的隐性需求（15 条 + 提问清单 + 报价写法） |
| [`mdm-console/docs/development-standards.md`](./mdm-console/docs/development-standards.md) | 开发规范：分层职责、Pydantic/异常/安全红线、迁移、测试命名、前端加密红线、Git 与评审清单 |
| [`mdm-console/specs/002-device-groups/spec.md`](./mdm-console/specs/002-device-groups/spec.md) | 002 规格（Approved）：注册令牌、设备身份与设备令牌、多对多分组、模拟注册、AC-01~AC-54、DoD |
| [`mdm-console/specs/002-device-groups/plan.md`](./mdm-console/specs/002-device-groups/plan.md) | 002 技术方案：5 张表、10 项权限键、13 个审计 action、前后端文件清单、AC 覆盖矩阵 |
| [`mdm-console/specs/002-device-groups/tasks.md`](./mdm-console/specs/002-device-groups/tasks.md) | 002 任务清单（T01~T08） |
| [`mdm-console/specs/003-device-heartbeat/spec.md`](./mdm-console/specs/003-device-heartbeat/spec.md) | 003 规格（Approved v1.2）：设备心跳、`lastSeenAt` 纯派生在线、版本/ROM/SPL 变更审计、模拟心跳、AC-01~AC-46、DoD |
| [`mdm-console/specs/003-device-heartbeat/plan.md`](./mdm-console/specs/003-device-heartbeat/plan.md) | 003 技术方案：无新迁移、`presence.is_online`、配置校验、前后端文件清单、AC 覆盖矩阵 |
| [`mdm-console/specs/003-device-heartbeat/tasks.md`](./mdm-console/specs/003-device-heartbeat/tasks.md) | 003 任务清单（T01~T06） |
| [`mdm-console/specs/004-policy-conflicts/spec.md`](./mdm-console/specs/004-policy-conflicts/spec.md) | 004 规格（Approved v1）：9 字段白名单、策略状态机与版本快照、分组/设备分配、冲突检测与裁定预览、兼容提示、AC-01~AC-59、DoD |
| [`mdm-console/specs/004-policy-conflicts/plan.md`](./mdm-console/specs/004-policy-conflicts/plan.md) | 004 技术方案：迁移 `0003_policies`、`policy_fields.py` 单一来源、冲突算法、12 权限键、前后端文件清单、AC 覆盖矩阵 |
| [`mdm-console/specs/004-policy-conflicts/tasks.md`](./mdm-console/specs/004-policy-conflicts/tasks.md) | 004 任务清单（T01~T06） |
| [`mdm-console/specs/012-navigation-modularity/spec.md`](./mdm-console/specs/012-navigation-modularity/spec.md) | 012 规格（Approved）：一级菜单分组、新路由口径、前后端按业务域分包、AC-01~AC-12、DoD |
| [`mdm-console/specs/012-navigation-modularity/plan.md`](./mdm-console/specs/012-navigation-modularity/plan.md) | 012 技术方案：文件移动表、菜单配置、路由与账号安全页设计、AC 覆盖矩阵 |
| [`mdm-console/specs/012-navigation-modularity/tasks.md`](./mdm-console/specs/012-navigation-modularity/tasks.md) | 012 任务清单（T01~T09） |
| [`mdm-console/docs/verification/001-auth-rbac.md`](./mdm-console/docs/verification/001-auth-rbac.md) | **001 验证记录**：测试命令与通过数、AC 覆盖表、独立 E2E 100 项断言、存储与密钥核对、页面实测与抓包记录、未覆盖项、结论（末尾含 012 轮次追溯补记） |
| [`mdm-console/docs/verification/012-navigation-modularity.md`](./mdm-console/docs/verification/012-navigation-modularity.md) | **012 验证记录**：菜单分组与新路由实测、前后端分包门禁、AC-01~AC-12 覆盖表、浏览器 24 项断言与 1007 公钥轮换重试、DoD 结论 |
| [`mdm-console/docs/verification/002-device-groups.md`](./mdm-console/docs/verification/002-device-groups.md) | **002 验证记录**：后端门禁与 001 回归、AC-01~AC-54 覆盖表、浏览器/设备端 129 项断言（含 P1 修复后复验）、存储与审计核对、DoD 结论 |
| [`mdm-console/docs/verification/003-device-heartbeat.md`](./mdm-console/docs/verification/003-device-heartbeat.md) | **003 验证记录**：后端门禁与 001/002 回归、AC-01~AC-46 覆盖表、真实浏览器与设备端 70 项断言（离线→模拟心跳→在线→筛选→15 秒轮询→无权限 403）、存储与审计核对、DoD 结论（建议放行） |
| [`mdm-console/docs/verification/004-policies.md`](./mdm-console/docs/verification/004-policies.md) | **004 验证记录**：后端门禁与 001/002/003 回归、AC-01~AC-59 覆盖表、真实浏览器全流程（建策略→分配→冲突→停用消失→版本历史）、存储与审计核对、DoD 结论 |
| [`mdm-console/docs/test-cases.md`](./mdm-console/docs/test-cases.md) | 测试用例清单（内部口径：冒烟集、回归触发矩阵、负向边界） |
| [`mdm-console/docs/api-decisions.md`](./mdm-console/docs/api-decisions.md) | 内部接口口径决议（内部文件，不对外投递） |

> `docs/api-decisions.md`、`docs/test-cases.md` 为内部口径文档；对外投递以 `specs/` 与本 README、`docs/01-*`、`docs/requirements-gaps-*` 为主。

---

## 协作方式（SDD）

每个 feature 走同一套可追溯流程（详见 [`specs/000-constitution.md`](./mdm-console/specs/000-constitution.md) §5）：

```
需求沟通（结论写入需求澄清记录）→ spec.md（Draft → 确认后 Approved 冻结）
  → plan.md（技术方案 / AC 覆盖矩阵）→ tasks.md（可勾选任务）
  → 实现（后端 + 前端）→ 验证记录 docs/verification/NNN-*.md → 验收
```

- **实现中要改规格**：先改 spec、说明理由，再动代码 —— 代码与文档始终同源。
- **规范**：分层职责、命名、安全红线、迁移规则、测试命名（`test_acNN_*`）、前端加密红线、提交前检查清单见 [`docs/development-standards.md`](./mdm-console/docs/development-standards.md)。
- **提交**：Conventional Commits（中文描述，如 `feat(001): ...`、`docs(spec): ...`、`fix(xxx): ...`），一个提交只做一件事；`.env`、`*.pem`、`*.db`、`node_modules/` 不入库。
- **待改进优化点回填**：每个 feature 收尾时回填 `specs/backlog.md` 对应条目的状态（待澄清 → 已排期 → 已覆盖），新增条目按编号追加、不删除。

---

## 免责声明

本仓库为**技术演示用途**：种子账号与口令（`admin / Admin@12345`）、代码内默认密钥仅用于本地演示，不得用于生产环境；生产部署前必须替换 `JWT_SECRET`、配置 `TOTP_ENC_KEY` 与 `RSA_PRIVATE_KEY_PEM`、关闭 `SEED_DEMO_ACCOUNTS`，并补齐 HTTPS 终止、限流与密钥托管。
