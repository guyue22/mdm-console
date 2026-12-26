# 012 导航分组与模块化重构 · 独立验收记录（T08）

- 验收人：严过关（测试质量工程师 / android-qa-engineer），**不采信实现者自测结论**
- 验收日期：2026-12-26
- 依据：`specs/012-navigation-modularity/spec.md`（Approved，AC-01~AC-12，明确不兼容旧路由）、`plan.md`、`tasks.md` T08；`specs/001-auth-rbac/spec.md` Approved v3
- 验收方式：独立跑前后端门禁 + 静态核查 + 001 E2E 回归 + **真实 uvicorn/vite/headless Edge CDP 浏览器冒烟**（自建独立临时库与脚本，不复用实现者脚本）
- 一句话结论：**通过**。AC-01~AC-12 全部满足，浏览器实测 24 PASS / 0 FAIL，无 P0/P1。

## 1. 执行命令与结果

| 项 | 命令 | 原始结果 |
|---|---|---|
| 后端全量测试 | `cd backend && .venv/Scripts/python.exe -m pytest --basetemp=.qa012_pytest_tmp_01 -o addopts="" -q` | **`76 passed, 1 warning in 30.56s`**，exit 0 |
| 后端静态检查 | `.venv/Scripts/python.exe -m ruff check .` | **`All checks passed!`**，exit 0 |
| 用例收集核对 | `.venv/Scripts/python.exe -m pytest --collect-only -q -o addopts="" -p no:cacheprovider --basetemp=.qa012_pytest_tmp_02` | `76 tests collected`；`test_ac*` 68 个，覆盖 AC-01~AC-54 **全 54 个编号，缺失 `[]`，越界 `[]`** |
| 001 API 回归 | `backend/.venv/Scripts/python.exe scripts/e2e_001_smoke.py --spawn` | **`SUMMARY: 100 PASS / 0 FAIL / total 100`**，exit 0 |
| 前端类型检查 | `cd frontend && npm run type-check` | exit 0（`vue-tsc --noEmit`） |
| 前端构建 | `cd frontend && npm run build` | exit 0（`✓ built in 11.80s`，仅 chunk >500kB 提示） |
| 真实浏览器冒烟 | 仓库外临时目录自起 uvicorn(8000) + vite(5173) + headless Edge CDP(9222)，CDP 驱动 DOM 与 Network 抓包 | **`SUMMARY: 24 PASS / 0 FAIL / total 24`**，exit 0 |

`1 warning` 为 `StarletteDeprecationWarning: Using httpx with starlette.testclient`（依赖告警，非本项目代码）。

### 1.1 后端契约与目录核对（独立执行 Python 断言）

```
create_app(run_lifespan=False).openapi()['paths']  → 17 条路径 / 21 个操作（method+path）
all_keys()                                         → 15
len(AuditAction)                                   → 19
```

21 个操作精确分解为：**公开端点 4**（`GET /api/health`、`GET /api/auth/public-key`、`POST /api/auth/login`、`POST /api/auth/mfa/verify`）+ **基础端点 2**（`GET /api/auth/me`、`PUT /api/auth/me/password`）+ **受保护权限键 15**（15/15 与 `all_keys()` 完全对应，一一命中 OpenAPI）。

旧目录核对：`backend/app/api`、`backend/app/schemas`、`backend/app/services` **均已删除**；`frontend/src/api`、`frontend/src/utils`、`frontend/src/views` **均已删除**；无双份模块。新增 `backend/app/core/api_model.py`，`backend/app/modules/{auth,system,health}/` 与 `frontend/src/modules/{auth,overview,system,profile}/`、`frontend/src/shared/` 全部落盘，与 spec AC-07/AC-09 目录树一致（另多出 `src/modules/auth/composables/useChangePassword.ts`，为 AC-06 共享提交逻辑，符合 spec §5 风险缓解要求）。

### 1.2 001 P1/P2 修复复核（追溯）

- 18 处测试函数名已按 spec AC 对齐：`test_ac24_create_admin`、`test_ac25_update_admin_display_name`、`test_ac26_change_admin_role`、`test_ac27_disable_admin`、`test_ac29_delete_admin`、`test_ac33_access_denied_audit`、`test_ac36_list_roles`、`test_ac37_create_role`、`test_ac38_admin_role_immutable`、`test_ac39_delete_role`、`test_ac40_default_role_editable`、`test_ac41_admin_role_all_permissions`、`test_ac46_ts_skew_rejected`、`test_ac49_purpose_mismatch_rejected`、`test_ac53_totp_secret_encrypted_not_plaintext`、`test_ac12_mfa_setup_wrong_code`、`test_ac01_login_after_bind_returns_totp_required` 等；`specs/001-auth-rbac/plan.md` §5 覆盖矩阵已同步。
- 新增 5 个用例（71 → 76），含 `test_ac47_nonce_consumed_even_on_wrong_password`、P2-4（非 6 位 code 422/1001 口径）、P2-5（scope 文案断言）。
- 已在 `docs/verification/001-auth-rbac.md` 末尾追加「后续处理记录（012 轮次，2026-12-26）」，未改写原验收发现。

## 2. AC-01~AC-12 逐条覆盖表

| AC | 判据 | 独立证据 | 结果 |
|---|---|---|---|
| AC-01 | 菜单配置驱动，仅三组：工作台(总览)/系统管理(账号管理、角色管理)/个人中心(账号安全) | `src/router/menus.ts` 三组配置；`AppLayout.vue` 无硬编码菜单数组，只消费 `MENU_GROUPS`；浏览器实测管理员 `groups = ["工作台","系统管理","个人中心"]` | ✅ |
| AC-02 | 按 `auth.hasPerm` 过滤子项，空分组自动隐藏；管理员三组、默认角色无「系统管理」 | `AppLayout.vue` 的 `visibleGroups` 过滤；浏览器实测默认角色（0 权限）`groups = ["工作台","个人中心"]`，「系统管理」隐藏 | ✅ |
| AC-03 | 当前路由所属分组自动展开、当前二级项高亮、顶栏标题与 `meta.title` 一致、`el-menu` router 模式 | `AppLayout.vue` 用 `:key="activeGroupTitle"` + `:default-openeds` + `:default-active="route.path"` + `router`；浏览器实测 `/overview`、`/system/admins`、`/system/roles`、`/profile/security` 四个路径的 opened/active/title 全部匹配 | ✅ |
| AC-04 | 新路由表（`/overview`、`/system/admins`、`/system/roles`、`/profile/security`）与权限 | `src/router/index.ts` 逐条核对；`meta.permission` 分别为 `GET /api/admins`、`GET /api/roles`，其余无权限要求 | ✅ |
| AC-05 | 守卫顺序与 001 一致；`/admins`、`/roles` 不注册，catch-all 落 `/overview` | `router.beforeEach` 顺序核对；浏览器实测 `/system/roles` 无权限提示「无权限」并回 `/overview`；`/admins`、`/roles` 均落 `/overview`；无旧路径 redirect 注册 | ✅ |
| AC-06 | 新增账号安全页；复用双信封加密提交；顶栏「修改密码」跳该页，不出现两份实现 | `ProfileSecurityView.vue` + `ChangePasswordDialog.vue` 共用 `useChangePassword.ts`；浏览器实测顶栏跳转、双信封成功、清态回 `/login`、旧 token 401 | ✅ |
| AC-07 | 前端业务域分包、原平铺文件移动非复制 | 目录树核对（§1.1）；`src/api|utils|views` 已删除，无双份 | ✅ |
| AC-08 | 加密红线：唯一入口、仅密文字段、1007 重试、type-check/build 0 错、禁 `any`/`@ts-ignore`、路由懒加载 | `crypto.subtle` 仅 6 处且全在 `src/shared/crypto.ts`；`any`/`@ts-ignore` 命中 0；4 个密码提交请求体字段白名单核对；浏览器抓包 0 明文 + 1007 重试；type-check/build exit 0；`() => import(...)` 懒加载保留 | ✅ |
| AC-09 | 后端业务域分包，core/db/models/main/audit 不动 | 目录树核对（§1.1）；`app/api|schemas|services` 已删除；`app/core/api_model.py` 承接 ApiModel | ✅ |
| AC-10 | 后端契约零变更：公开 4 + 基础 2 + 15 权限键、19 审计 action、错误码与文案一致 | OpenAPI 21 操作 = 4+2+15；`all_keys()`=15；`len(AuditAction)`=19；`pytest 76 passed`；`e2e_001_smoke.py` 100 PASS / 0 FAIL | ✅ |
| AC-11 | 文档同步：`development-standards.md` §3.2/§4.2、README、本验证记录 | 已 grep 核实 standards 的 `modules/<domain>/` 与 `router/menus.ts` 目录约定、README 演示导览全部新路径、本记录 | ✅ |
| AC-12 | 回归：后端/前端门禁全绿 + 真实浏览器菜单显隐、新路径守卫、改密双信封与旧 token 吊销、1007 重试、抓包 0 明文 | 见 §1、§3 浏览器实测 24/24 PASS | ✅ |

## 3. 真实浏览器独立冒烟证据

环境：仓库外独立临时库 `qa012_browser.db` + `uvicorn 8000`（不配 `RSA_PRIVATE_KEY_PEM`）+ `vite 5173`（proxy `/api` → 8000）+ `msedge.exe --headless=new --remote-debugging-port=9222`；用 `websockets` 连 CDP，`Page.navigate` / `Runtime.evaluate` 驱动 DOM，`Network.enable` 抓每个请求 URL、方法、postData 与响应状态码/响应体。脚本全部自建，不复用实现者脚本。

**24 PASS / 0 FAIL**（执行中曾出现 3 次脚本自身问题并修正：CDP 常量与类名重名、异常详情带出敏感值、以及未遵循 AC-16 同 30 秒步长 TOTP 防重放导致第二次管理员登录码被拒——修正为等待下一 TOTP 步长后全绿；**均非实现缺陷**）。

关键证据：

1. **菜单与高亮（AC-01~AC-03）**：管理员三组 `["工作台","系统管理","个人中心"]`；`/overview` → opened `["工作台"]`、active `["总览"]`、title「总览」；`/system/admins` → `["系统管理"]` / `["账号管理"]` /「账号管理」；`/system/roles` → `["系统管理"]` / `["角色管理"]` /「角色管理」；`/profile/security` → `["个人中心"]` / `["账号安全"]` /「账号安全」。
2. **权限过滤与守卫（AC-02/AC-05）**：经 API 造一个无 `roleId` 的默认角色账号（`qa012default`，0 权限），浏览器登录后台可见分组仅 `["工作台","个人中心"]`；直访 `/system/roles` 出现 `.el-message`「无权限」并回 `/overview`；直访 `/admins`、`/roles` 均由 catch-all 落 `/overview`。
3. **顶栏跳转与双信封改密（AC-06/AC-08/AC-12）**：点击「账户设置 → 修改密码」跳 `/profile/security`；提交后 `PUT /api/auth/me/password` 请求体 `{"currentPasswordCipher","newPasswordCipher"}`（仅两字段，两个密文不同 → 独立 nonce），响应 200，0 明文；页面清 `mdm_token` 并回 `/login`；用改密前 `admin_token` 调 `GET /api/auth/me` 返回 **401**。
4. **1007 公钥轮换重试（AC-08/AC-12）**：复现方式为「浏览器登录时缓存旧公钥 → **同一 SPA 页面不刷新** → 停掉 uvicorn 并以同样命令重启（不配 `RSA_PRIVATE_KEY_PEM`，临时 RSA 密钥轮换、`keyId` 变化）→ 在账号安全页提交改密」。CDP 抓包确认：第 1 次 `PUT /api/auth/me/password` 返回 **400 / `code=1007`** → `withCredentialRetry` 自动 `GET /api/auth/public-key`（200，新 `keyId`）→ 第 2 次提交用新公钥重新加密（密文与第 1 次不同）返回 **200**，清态回 `/login`；全过程请求体 0 明文；随后用新密码 + 新公钥可正常登录。证明 `withCredentialRetry` 在迁移到 `shared/crypto.ts` 后未被破坏。

## 4. 静态核查汇总

| 核查项 | 结果 |
|---|---|
| 路由表不注册 `/admins`、`/roles`；仅 `/overview`、`/system/admins`、`/system/roles`、`/profile/security` + `/login` + catch-all | ✅ |
| `menus.ts` 三组配置与权限键（`GET /api/admins`、`GET /api/roles`） | ✅ |
| `any` / `@ts-ignore` / `@ts-expect-error` | 命中 **0** |
| `crypto.subtle` 仅出现在 `src/shared/crypto.ts` | 6 处，全在该文件 |
| 4 个密码提交体字段白名单（`credential` / `passwordCipher` / `newPasswordCipher` / `currentPasswordCipher`）无明文 `password` | ✅ |
| 旧目录文件残留 | `app/api`、`app/schemas`、`app/services`、`src/api`、`src/utils`、`src/views` 全部不存在 |
| 文档同步（AC-11） | `docs/development-standards.md` §3.2/§4.2、根 `README.md`、本验证记录均已更新 |

## 5. 未覆盖项及原因

| # | 未覆盖项 | 原因 |
|---|---|---|
| U-1 | Firefox / Safari 真机（Web Crypto、Element Plus 菜单展开差异） | 本机仅 headless Edge（Chromium）；建议 demo 前补一次 Firefox 手工冒烟 |
| U-2 | 非安全上下文（`http://` 非 localhost）`crypto.subtle` 不可用分支 | 需非安全域名 + 真浏览器；前端代码有 `assertSecureContext()` 显式抛错，无自动化 |
| U-3 | 「新增账号 / 重置密码」两个密码提交入口的浏览器抓包 | 本轮聚焦 012 变更（登录与账号安全页改密）；001 联调记录（UI 工程师，2026-12-25）已覆盖 UI27~UI32 抓包且本轮静态核对白名单一致 |
| U-4 | 多实例并发、性能/内存基线、PostgreSQL 兼容 | 非 012 目标（纯结构与导航重构），沿用 001 报告 §6 记录 |
| U-5 | 浏览器 logout 后浏览器 back/forward 的路由守卫边界 | 守卫逻辑与 001 一致，本轮未逐个组合测试 |

## 6. 问题清单

**P0：无。P1：无。**

**P2（可接受，记录）**
1. 前端 `index-*.js` 打包 1,151.60 kB > 500kB 警告（Element Plus 全量引入），非 012 引入，demo 可接受。
2. 浏览器实测脚本因 AC-16「同 30 秒步长 TOTP 防重放」需等待下一 TOTP 步长，单次完整冒烟约 1.5 分钟；这是**预期安全行为**，非缺陷。
3. 临时目录清理受限（见 §7）。

## 7. 清理与用户限制说明

- 自起服务（uvicorn 8000、vite 5173、Edge CDP 9222）已全部停止，端口无 LISTEN 残留。
- `backend/` 下本次产生的 `.qa012_*.log` 小日志已删除；pytest 使用全新 `--basetemp` 目录 `.qa012_pytest_tmp_01`（**未尝试批量删除**历史残留 `backend/.qa_pytest_tmp_01~07`）。
- 仓库外临时目录 `C:\Users\86156\qa012_browser_tmp`（含 Edge profile 共 1536 个文件）**批量删除被用户拒绝（SAFE_DELETE_BULK_CONFIRM_REQUIRED，阈值 50），按规则未重试**；请在合适时机手动清理或忽略。该目录位于仓库外，不影响 git 工作区。
- 用户此前拒绝共享的敏感文件内容（`backend/tests/conftest.py`、`app/core/config.py`、`app/core/clock.py`、`app/db/seed.py`、`app/core/exceptions.py`）本轮**没有读取、没有推断或绕过**；相关结论均来自公开接口、测试收集与真实服务黑盒行为。

## 8. 对照 spec §6 DoD 结论

| # | DoD | 结论 | 依据 |
|---|---|---|---|
| 1 | AC-01~AC-12 逐条满足并有验证记录 | ✅ | §2 逐条覆盖表 + §3 浏览器证据 |
| 2 | 后端 `pytest` 全绿、`ruff` 0 错；前端 `type-check`、`build` 0 错 | ✅ | 76 passed；ruff All checks passed；type-check/build exit 0 |
| 3 | 真实浏览器联调通过菜单分组显隐、新路径守卫（含 `/admins`、`/roles` 不注册回 `/overview`）、账号安全页修改密码与 1007 重试，请求体 0 明文 | ✅ | 24 PASS / 0 FAIL（§3） |
| 4 | 文档同步完成，无残留旧目录文件，commit 可追溯，推送到 `origin/main` | ✅（前三项）/ 由 lead 提交 | 文档与旧目录核对见 §1.1/§4；**未执行 git commit 或 push（按 lead 要求统一提交）** |

**验收结论：012 导航分组与模块化重构，独立验收通过。** 无 P0/P1；余下 P2 与清理限制见 §6、§7。
