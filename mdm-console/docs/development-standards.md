# 开发规范（Coding & Development Standards）

> 适用：`mdm-console` 前后端代码与文档。**约束力从高到低**：`specs/000-constitution.md` > 本规范 > 各 feature 的 `plan.md` > 个人习惯。规范里没写的，按「后来者能看懂、能改对、改不坏」的原则自行决定；如需偏离先在 `plan.md` 写明理由。
> 目的：**便于后续维护**——任何人接手时能快速定位「哪段代码对应哪条需求、改了影响什么、怎么验证没改坏」。

---

## 1. 总则

1. **可追溯**：每段业务规则代码都要能追到一条 spec AC 或 `specs/backlog.md` 条目（在关键分支写 `# 见 001 spec AC-45` 这类注释）；改动行为 → 先改 spec（Draft → 用户确认 → Approved 版本号 +1）→ 再改代码 → 再改测试。
2. **薄的地方薄、厚的地方厚**：路由只做参数绑定与响应封装；业务规则集中在 `services/`；跨 feature 复用的在 `core/`、`utils/`。
3. **显式优于隐式**：禁止魔法数字/魔法字符串（权限键、动作名、状态枚举、错误码全部用常量或枚举）；默认值只在配置层出现一次。
4. **安全默认**：安全相关逻辑（加密、鉴权、审计、脱敏）只能从统一入口调用，不允许各处手写。
5. **不引入未声明依赖**：新增 Python / npm 依赖必须在 `plan.md` 写明用途，并同步 `README`（含许可证提示）。前端**禁止**引入第三方加密库（密码加密只用浏览器 Web Crypto，封装在 `shared/crypto.ts`）。

---

## 2. 目录与分层职责

### 2.1 后端（`backend/app/`）

| 目录 | 职责 | 禁止 |
|---|---|---|
| `modules/<domain>/`（`auth` / `system` / `health`） | 按业务域聚合：`api.py` 或 `api/` 放路由（路径/方法/状态码、依赖注入、调用 service、套统一响应）；`schemas.py` 或 `schemas/` 放 Pydantic 请求/响应模型与字段校验；`service.py` / `services/` 放业务规则、事务边界、调用模型与审计；`password_policy.py` 等域内工具随域放置 | 路由不写 SQL、不写业务规则、不直接抛 HTTPException；schemas 不查库、不做业务判定；service 不依赖 FastAPI 的 Request/Response（用显式参数） |
| `core/api_model.py` | `ApiModel` 基类（camelCase alias + `extra="forbid"` + strip） | 不放具体业务 |
| `core/` | 配置（`config.py`）、安全原语（`crypto.py` / `security.py`：Argon2id、AES-GCM、RSA 信封、JWT、TOTP）、依赖（`deps.py`：当前用户、权限校验）、异常、统一响应、权限目录、时钟与常量 | 不放具体业务、不 import `modules/` |
| `models/` | SQLAlchemy 2.0 模型（`Mapped[]` / `mapped_column`）与关系、枚举 | 不放业务方法里的查询逻辑 |
| `db/` | engine、Session、迁移与种子 | 不做 schema 定义（模型在 `models/`） |
| `audit.py` | 审计写入（独立 Session） | 不写业务；不抛异常阻断主流程 |
| `main.py` | 应用工厂、lifespan、异常处理器、CORS、聚合注册 `modules/` 路由 | 不写业务规则 |
| `tests/` | pytest；文件名与用例名带 AC 编号 | 不发真实网络请求、不依赖系统当前时间 |

**依赖方向**：`modules/<domain>/api → modules/<domain>/service(s) → models / core / db / audit`；域内 schemas 被 api 与 service 共用；跨域复用走 `core/`、`db/`、`models/`、`audit.py`；**禁止反向依赖**（service 不 import api；`core/` 不 import `modules/`）。

### 2.2 前端（`frontend/src/`）

| 目录 | 职责 |
|---|---|
| `modules/<domain>/`（`auth` / `overview` / `system` / `profile`） | 按业务域聚合：`api/` 放该域请求函数（只做「请求 → 解包返回类型」，不写页面状态）；`views/` 放页面级组件；`components/`、`composables/` 放域内复用组件与组合式函数 |
| `shared/` | 跨模块共享：`http.ts`（axios 实例与拦截器）、`crypto.ts`（加密信封唯一入口）、`format.ts`、`validators.ts`、`types/index.ts`（与后端契约对应的 TS 类型） |
| `stores/` | Pinia 状态（`auth.ts` 只放 `token`、`user`、`permissions`） |
| `router/` | `menus.ts`（分组菜单配置）与 `index.ts`（路由表 + `beforeEach` 守卫） |
| `layouts/` | `AppLayout.vue` 等骨架（按 `menus.ts` 渲染分组菜单，不硬编码菜单数组） |
| `components/` | 仅跨模块通用组件（本轮无，保留占位说明） |
| `assets/styles/` | 全局样式 |

**规则**：组件里不直接 `axios`（走 `modules/<domain>/api/`）；不直接调 `crypto.subtle`（走 `shared/crypto.ts`）；菜单由 `router/menus.ts` 配置驱动；不把 token 之外的任何凭证/密码/密文写进 `localStorage`/`sessionStorage`。

---

## 3. Python 后端规范

### 3.1 工具与格式

- Python 3.13；ruff 作为唯一 lint 门禁（`ruff check .`，提交前必须 0 错）。
- `pyproject.toml` 约定：`line-length = 100`、`target-version = "py313"`、`select = ["E","F","I","B","UP","SIM"]`；`tests/` 可放宽 `S101`（assert）类规则；不强制 `ruff format` 重排（只要通过 check）。
- 导入顺序交给 ruff（`I`）：标准库 → 第三方 → 本项目绝对导入（`from app.xxx import ...`），不用相对导入。
- 禁止 `print`（用 `logging`）；禁止 `# type: ignore` 随手加（确需时写明原因）。

### 3.2 命名

| 对象 | 规则 | 例 |
|---|---|---|
| 业务域目录 | `app/modules/<domain>/`，按业务域分包（目录约定见 §2.1） | `app/modules/auth/`、`app/modules/system/`、`app/modules/health/` |
| 域内模块 | 小写、简短；入口 `api.py`、`schemas.py`、`service.py`，多文件时用 `api/`、`schemas/`、`services/` 子目录 | `app/modules/auth/api.py`、`app/modules/system/services/admin_service.py` |
| 模块 | 小写、简短 | `auth.py`、`password_policy.py` |
| 函数/变量 | `snake_case` 动词短语 | `verify_password`、`decrypt_envelope` |
| 类 | `PascalCase` | `RoleService`、`LoginRequest` |
| 常量 | `UPPER_SNAKE` | `PERMISSION_CATALOG`、`ERR_CREDENTIAL_INVALID = 1007` |
| 请求模型 | `<动作>Request` | `LoginRequest`、`CreateAdminRequest` |
| 输出模型 | `<对象>Item` / `<动作>Response` | `RoleItem`、`AdminItem`、`MeResponse` |
| 枚举/常量集合 | `StrEnum` 或模块常量 | `PasswordPurpose`、`AuditAction` |
| 布尔 | `is_` / `has_` 前缀 | `is_admin`、`is_default`、`is_locked` |
| 测试 | `test_ac<编号>_<行为>` | `test_ac45_invalid_credential_returns_1007` |

### 3.3 Pydantic v2 模型约定

```python
class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,      # JSON 一律 camelCase，DB/代码 snake_case
        populate_by_name=True,         # 允许用 snake_case 构造（测试友好）
        extra="forbid",                # 未知字段一律拒绝（含明文 password）
        str_strip_whitespace=True,
    )
```

- **所有请求/响应模型继承 `ApiModel`**（`extra="forbid"` 是「拒绝明文密码字段」的硬保障，见 AC-48）。
- 响应模型字段白名单：**禁止**出现 `password_hash`、`totp_secret`、`auth_version`、任何密钥/密文/信封字段；新增响应字段前先对照 spec。
- 校验规则（长度、正则、枚举、密码策略）写进模型 validator；规则文案对齐 spec 的 message；不要出现两套说法。
- 不使用 `from_attributes=True` 直接把 ORM 对象当响应返回（防误带敏感列）；用显式 `XxxItem.model_validate(...)`/工厂函数组装。

### 3.4 统一响应与异常

- 响应统一 `{code, message, data}`；成功 `code=0, message="success"`。
- 业务错误在 `services/` 抛 `AppError(code, message, http_status)`；`api/` 与异常处理器只负责转成标准错误体；**不要返回裸 `HTTPException` 的 `{"detail": ...}` 格式**。
- 错误码只增不改（见宪法 §4.1）；消息文案中文、对用户可读、不泄露内部原因（加密凭证类失败一律「加密凭证无效或已过期」）。
- 参数校验失败（Pydantic `RequestValidationError`）统一转 `422 / 1001`，`data.errors` 列出字段与原因（**不回显原始值**，尤其是密码类字段）。

### 3.5 安全原语使用红线

1. **密码存储**：只调 `core/security.py` 的 `hash_password` / `verify_password`（Argon2id：`PasswordHasher(memory_cost=65536, time_cost=3, parallelism=4, hash_len=32, salt_len=16)`）。禁止任何 `hashlib.sha256(password)`、md5、明文比较。
2. **密码传输**：任何接收密码的接口必须用依赖 `DecryptedPassword(purpose=...)`（解密信封 → 校验 `purpose/ts/nonce` → 消费 nonce → 返回明文密码，失败抛 `1007`）；**禁止**在路由或 service 里自己写 Base64/解密逻辑。
3. **TOTP 密钥**：只经 `core/crypto.py` 的 `encrypt_secret` / `decrypt_secret`（AES-256-GCM，密文 `v1:<base64(nonce12||ct||tag16)>`）读写；禁止以明文形式写 `totp_secret`；解密失败按「未绑定」处理并记日志（不记密钥内容）。
4. **随机数**：一律 `secrets`（`token`、`nonce`、`keyId`）；禁止 `random`。
5. **比较**：哈希比对用 `verify_password`（库内常量时间）；其他敏感比较用 `secrets.compare_digest`。
6. **日志/审计**：禁止记录密码、解密后的密码、信封原文、TOTP 明文、`TOTP_ENC_KEY`、`RSA_PRIVATE_KEY_PEM`、JWT；审计 `detail` 只写原因码（`reason=BAD_CREDENTIALS`）。
7. **SQL**：只用 ORM/参数化查询；禁止字符串拼接 SQL。
8. **密钥**：只从环境变量读（`Settings`）；启动时校验格式（非法直接失败），未配置的开发默认值只允许在演示环境并在日志告警。

### 3.6 数据库与迁移

- 模型用 SQLAlchemy 2.0 风格：`id: Mapped[int] = mapped_column(primary_key=True)`；表名/列名/索引名/外键名显式指定，snake_case。
- 时间一律 **UTC**，由应用写入（`datetime.now(UTC)`），不用数据库 `now()`/方言函数（保证 SQLite/PostgreSQL 双兼容）。
- 事务边界在 `services/`：一个用户动作一个事务；**审计写独立 Session**，不随业务回滚（`session.commit()` 后写或 `audit.record()` 内部开新 Session）。
- 迁移：每次 schema 变更一个 Alembic revision，命名 `NNNN_short_desc`（`0001_init_auth_rbac`）；必须同时写 `upgrade()` 与 `downgrade()` 并在本地验证；不修改已提交的迁移（修错新建迁移）。
- 新表/新列必须同步：`models/`、迁移、`specs` 数据模型章节、`docs` 数据字典（如有）、测试 fixture。
- 删除语义：被引用数据以「不可删」为默认（如角色有成员不可删）；账号硬删但审计保留冗余 `actor_username`；其余按各 feature spec 明确。

### 3.7 配置、日志与启动

- `core/config.py` 用 `pydantic-settings`：字段名 = 环境变量名（大写自动映射）；新增配置必须同步 `.env.example` 与 README 环境变量表。
- 启动钩子只做：建表/迁移检查（或提示执行 `alembic upgrade head`）、种子数据（`SEED_DEMO_ACCOUNTS=true` 时）、密钥初始化与校验。**种子写入必须幂等**（按唯一键判断存在再写）。
- 日志：模块级 `logger = logging.getLogger(__name__)`；INFO 记关键业务动作（登录成功/失败原因码、锁定、角色变更）；异常记 `logger.exception` 并保留堆栈到日志，响应只返回 `5000/500` 通用文案。

### 3.8 权限目录登记（必做）

- 新增受保护接口时：在 `core/permissions.py` 的 `PERMISSION_CATALOG` 按模块登记 `METHOD 路径模板` + 描述；未登记的受保护路由默认拒绝（写测试断言）。
- 公开端点（`/api/health`、`/api/auth/public-key`、`/api/auth/login`、`/api/auth/mfa/verify`）与基础端点（`/api/auth/me`、`/api/auth/me/password`）单独白名单，**不进入权限目录**。
- 权限键字符串禁止散落（路由装饰器/服务判断统一从目录常量取）。

### 3.9 测试规范

- 目录：`tests/conftest.py`（fixtures）、`tests/test_001_acXX_*.py` 或按模块 `tests/test_auth_login.py`；**用例名必须带 AC 编号**：`test_ac01_login_returns_totp_required`，验证报告可用 `pytest --collect-only -q` 自动生成覆盖矩阵。
- 每条 AC 至少 1 个正向或负向用例；边界场景表（spec §11）中可测项尽量补。
- fixtures：临时 SQLite（`tmp_path` 或 `sqlite://` + `StaticPool`）独立建库 + 跑迁移或 `Base.metadata.create_all`；`client = TestClient(app)`；每个测试函数独立数据；`SEED_DEMO_ACCOUNTS` 测试关闭，种子不改全局状态。
- 测试里 Argon2id 参数用环境变量降到最低（`m=8192,t=1,p=1`）加速；**但至少保留 1 个用例用默认参数验证 `$argon2id$v=19$m=65536,t=3,p=4$` 格式**。
- 时间相关：封装 `core/clock.py`（`now()`）或用 monkeypatch 冻结时间测试过期/锁定到期/`ts` 偏差；禁止 `time.sleep` 等真实时间。
- 加密相关用例：用测试内生成的 RSA 密钥对（或测试专用 `RSA_PRIVATE_KEY_PEM`）签发信封；负向覆盖「非 Base64 / 解密失败 / 非 JSON / 缺字段 / purpose 错 / ts 超窗 / nonce 重放 / 明文 password / 超长密文」。
- 不允许 `@pytest.mark.skip` 长期留坑；确需跳过写原因并登记到验证报告未覆盖项。

---

## 4. 前端规范（Vue 3 + TypeScript）

### 4.1 工具与格式

- `npm run type-check`（`vue-tsc --noEmit`，strict 开启）与 `npm run build` 是硬门禁；未引入 ESLint/Prettier（可选，不强制）。
- 依赖锁定：`package-lock.json` 必须提交；新增依赖写进 plan 并说明用途。
- 禁止 `any`（用 `unknown` + 类型收窄，或定义确切类型）；禁止 `@ts-ignore`（确需 `@ts-expect-error` 并写原因）。

### 4.2 命名与目录

- **目录约定（业务域分包，详见 §2.2）**：域内代码放 `src/modules/<domain>/`（`auth`、`overview`、`system`、`profile`），域内自有 `api/`、`views/`、`components/`、`composables/`；跨模块共享放 `src/shared/`（`http.ts`、`crypto.ts`、`format.ts`、`validators.ts`、`types/index.ts`）；`src/components/` 仅保留跨模块通用组件；分组菜单配置放 `src/router/menus.ts`。
- 视图 `XxxView.vue`、布局 `XxxLayout.vue`、组件 `XxxDialog.vue` / `XxxPanel.vue` / `XxxTree.vue`（PascalCase 文件名）。
- 组合式函数 `useXxx.ts`；store `useXxxStore`（`defineStore("xxx", () => {...})` setup 风格）；API 函数 `getXxx / createXxx / updateXxx / deleteXxx`，集中在 `src/modules/<domain>/api/`。
- 类型集中在 `src/shared/types/`，与后端 camelCase 一致（`AdminItem`、`RoleItem`、`MeResponse`、`PasswordPurpose`）。

### 4.3 Vue 组件约定

- 一律 `<script setup lang="ts">`；顺序：`defineProps` → `defineEmits` → stores → 响应式状态 → `computed` → 方法 → `onMounted`。
- props 用类型声明 + `withDefaults`；对外事件用 `defineEmits<{ (e: "success"): void }>()`。
- 页面容器负责取数与提交，展示型组件只接 props/emit；弹窗组件用 `v-model`（`defineModel`）或 `visible` + `@update:visible`。
- 表单校验规则与后端一致（用户名 3–32、密码 8–64 含字母数字等），**但以后端校验为准**：前端规则只是即时提示，后端 422 的 `errors` 要展示到对应字段或 message 上。
- 所有请求按钮加 `:loading` 防重复提交；删除/禁用/重置/擦除类操作必须 `ElMessageBox.confirm` 二次确认；成功/失败统一 `ElMessage` 展示后端 message（不自己编文案）。
- 样式：`<style scoped>`；颜色/间距用 Element Plus 变量或全局 `assets/styles/variables.css`；不写 `!important`（除非覆盖第三方组件且加注释）。

### 4.4 状态与请求

- `stores/auth.ts`：`token`（persist localStorage）、`user`、`permissions`；`fetchMe()` 每次启动/刷新后重新拉（权限可能已被改）；`logout()` 同时清 store 与 localStorage。
- `shared/http.ts`：请求拦截加 `Authorization: Bearer`；响应拦截解包 `{code,message,data}`，`code !== 0` 时 `reject(new ApiError(code, message))`；401 清登录态跳 `/login`（登录接口自身请求除外）；**不吞错误**（每个调用点 catch 后必须提示或有意忽略并注释）。
- `code=1007`：由 `shared/crypto.ts` 的 `withCredentialRetry` 统一处理（重取公钥并重试一次；重试仍失败则提示「安全凭证已过期，请重试」），不在业务页面里散写。
- 路由 `beforeEach`：无 token → `/login?redirect=`；有 token 未加载 user → `fetchMe()`；`meta.permission` 不满足 → `/overview` + 提示「无权限」；已登录访问 `/login` → `/`。

### 4.5 加密与敏感数据（前端红线）

1. **唯一入口** `shared/crypto.ts`：`getPublicKey(forceRefresh?)`、`encryptCredential(purpose, password)`、`withCredentialRetry(fn)`；任何页面不得直接 `crypto.subtle` 或手拼信封 JSON。
2. 提交密码的请求体**只能有** `credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher`；禁止出现 `password` 等明文键（后端还会 422 兜底）。
3. 密码只在表单组件的本地 `ref` 中存在，提交成功后立即清空；不写入 store、不写入 storage、不进 `console.log`、不进 URL。
4. 收到 1007 或公钥轮换：丢弃公钥缓存重取；非安全上下文（`!window.isSecureContext || !crypto.subtle`）时直接报错，**不降级发明文**。
5. 错误提示不得回显用户输入（尤其是密码）。

---

## 5. Git、提交与评审

### 5.1 分支

- `main` 始终可运行、可验证；个人/功能开发在分支上小步提交：`feat/001-auth-rbac`、`fix/xxx`、`docs/xxx`；演示项目允许在 `main` 上直接提交小步文档/代码，但每个 feature 结束打一个语义化提交或合并提交。

### 5.2 提交信息（Conventional Commits，中文描述）

- 格式：`<type>(<scope>): <一句话说明>`；type：`feat` / `fix` / `docs` / `test` / `refactor` / `chore`；scope 用 feature 编号或模块（`001`、`spec`、`backend`、`frontend`）。
- 例：`feat(001): 登录接口支持 RSA 加密信封并返回 1007 错误码`；`test(001): 补齐 AC-43~AC-54 加密相关用例`；`docs(spec): 001 v3 增加密码加密`。
- 一个提交只做一件事；不提交 `.db`、`.env`、`node_modules/`、`.pytest_cache/` 等（见根目录 `.gitignore`）。
- 禁止提交任何真实密钥/口令/私钥（测试用固定串只限演示值）。

### 5.3 提交前检查清单（Pre-commit Checklist）

- [ ] `cd backend && ruff check . && pytest` 全绿
- [ ] `cd frontend && npm run type-check && npm run build` 通过
- [ ] 改动涉及行为 → 对应 spec/AC 已更新；涉及盲区 → `specs/backlog.md` 状态已回填
- [ ] 新增环境变量 → `.env.example` 与 README 已同步
- [ ] 新增接口 → 已登记权限目录（受保护）或公开白名单；响应不含敏感字段
- [ ] 新增/修改敏感逻辑（密码、TOTP、JWT、审计）→ 有对应正/负向测试
- [ ] 没有 `console.log` / `print` / 被注释掉的死代码

### 5.4 评审要点（feature 完成时由非实现者复核）

- AC 逐条对照：有没有测试名带 AC 编号？断言的是行为还是实现细节？
- 安全红线：有没有明文密码、密钥/密文落日志、响应泄露敏感字段、越权路径？
- 可维护性：业务规则是否在 service 层、是否有魔法值、错误码/文案是否统一、注释是否指向 AC？
- 回归：改动是否触碰已有权限键/路由模板/DB 列？已有测试是否需要更新（更新时说明理由）？

---

## 6. 文档与变更维护

| 时点 | 必须产出/更新 |
|---|---|
| 新 feature | `specs/NNN-xxx/spec.md`（Draft → 用户确认 → Approved 冻结）→ `plan.md` → `tasks.md` |
| 实现完成 | `docs/verification/NNN-xxx.md`（命令、通过数、AC 覆盖表、未覆盖项原因、手工验证记录） |
| 行为变更 | 先改 spec（版本 +1 并写「变更原因」）→ 改计划/任务 → 改代码测试 → 改验证记录 |
| 盲区/新待办 | 追加到 `specs/backlog.md`（编号追加不删除；完成回填状态） |
| 接口变更 | 更新 spec API 章节 + OpenAPI 自动同步 + README 接口一览 |
| 配置/依赖变更 | `.env.example`、README、`plan.md`（理由）同步 |
| 每个 feature 收尾 | `README.md` 保持「能按文档从零跑起来」；打 git 提交 |

- 文档写在仓库里（代码同仓库同 PR/提交），不要散落在聊天记录；聊天里的口头约定要落回对应文件才算数。
- 删掉旧内容比注释掉好；历史留在 git，不留死代码。
- README 目录建议：项目简介 / 架构图 / 快速开始（后端、前端、种子账号）/ 环境变量表 / 目录说明 / 已实现功能与对应 spec / 测试与验证命令 / 已知限制与演示说明。

---

## 7. 新功能自检小抄（10 问）

1. 这个功能对应哪条需求 / AC？代码里有注释指过去吗？
2. 业务规则写在 service 了吗？路由是否只是薄壳？
3. 新增字段/表同步到模型、迁移、spec、测试了吗？
4. 新接口是公开、基础还是受保护？受保护的是否登记权限目录？
5. 错误的 code / HTTP 状态 / message 按表来了吗？文案是否泄露内部信息？
6. 有没有把密码/凭证/密钥/密文写进日志、审计或响应？
7. 前端有没有绕开 `api/` 或 `utils/crypto.ts`？有没有 `any`？
8. 测试名带 AC 编号吗？负向路径测了吗？
9. 同步 `.env.example`、README、backlog 了吗？
10. 让另一个人只读仓库，能按 README 跑起来并看懂这次改动吗？
