# 012 导航分组与模块化重构 — 技术方案

- 依据：`specs/012-navigation-modularity/spec.md`（Approved，2026-12-26）、`docs/development-standards.md`
- 原则：**只动组织与导航，不动业务契约**；用四道门禁（`pytest`、`ruff`、`vue-tsc`、`vite build`）保证零回归。

## 1. 后端改造（app/modules/ 业务域分包）

共享层 `core/`、`db/`、`models/`、`audit.py`、`main.py` 位置不变；`ApiModel` 基类从 `schemas/common.py` 移到 `core/api_model.py`。

| 原路径 | 目标路径 |
|---|---|
| `app/api/auth.py` | `app/modules/auth/api.py` |
| `app/schemas/auth.py` | `app/modules/auth/schemas.py` |
| `app/services/auth_service.py` | `app/modules/auth/service.py` |
| `app/services/password_policy.py` | `app/modules/auth/password_policy.py` |
| `app/api/admins.py` / `roles.py` / `permissions.py` | `app/modules/system/api/{admins,roles,permissions}.py` |
| `app/schemas/admin.py` / `role.py` | `app/modules/system/schemas/{admin,role}.py` |
| `app/services/admin_service.py` / `role_service.py` | `app/modules/system/services/{admin_service,role_service}.py` |
| `app/api/health.py` | `app/modules/health/api.py` |
| `app/schemas/common.py` | `app/core/api_model.py` |

- 每个 `modules/` 目录加 `__init__.py`；移动后删除空的旧目录（`api/`、`schemas/`、`services/`）。
- 更新 `app/main.py` 的 router import 与 `modules/` 内部 import；`core/permissions.py` 权限目录、`core/deps.py`、`core/crypto.py`、`core/security.py`、`db/`、`models/` 不改。
- 已盘点 `tests/` 仅 import `app.core.*`、`app.db.*`、`app.main`、`app.models.*`，**不依赖被移动模块**，因此测试文件与用例名零改动（顺带 001 P1 修复除外，见 T03）。
- 契约红线：公开 4 端点、基础 2 端点、受保护 15 权限键、19 审计 action、错误码与文案全部不变。

## 2. 前端改造（src/modules/ + src/shared/ + router/menus.ts）

| 原路径 | 目标路径 |
|---|---|
| `src/api/http.ts` | `src/shared/http.ts` |
| `src/utils/{crypto,format,validators}.ts` | `src/shared/{crypto,format,validators}.ts` |
| `src/types/index.ts` | `src/shared/types/index.ts` |
| `src/api/auth.ts` | `src/modules/auth/api.ts` |
| `src/views/LoginView.vue` | `src/modules/auth/views/LoginView.vue` |
| `src/components/ChangePasswordDialog.vue` | `src/modules/auth/components/ChangePasswordDialog.vue` |
| `src/views/OverviewView.vue` | `src/modules/overview/views/OverviewView.vue` |
| `src/api/{admins,roles,permissions}.ts` | `src/modules/system/api/{admins,roles,permissions}.ts` |
| `src/views/{AdminsView,RolesView}.vue` | `src/modules/system/views/{AdminsView,RolesView}.vue` |
| `src/components/PermissionTree.vue` | `src/modules/system/components/PermissionTree.vue` |
| 新增 | `src/modules/profile/views/ProfileSecurityView.vue` |
| 新增 | `src/router/menus.ts` |
| 修改 | `src/router/index.ts`、`src/layouts/AppLayout.vue` |

- `src/router/menus.ts` 导出 `MenuGroup[]`（`title/icon/children`，子项含 `path/title/permission/icon`）；三组固定为工作台、系统管理、个人中心。
- `AppLayout.vue` 由 `MENU_GROUPS` 计算可见分组与子项（`auth.hasPerm`），`v-for` 渲染 `el-sub-menu` + `el-menu-item`；空分组隐藏；`default-openeds` 绑定当前路由所在分组；顶栏标题仍取 `route.meta.title`；顶栏「账户设置」中「修改密码」改为 `router.push("/profile/security")`，「退出登录」保持原逻辑。
- `src/router/index.ts`：仅注册新路径（`/overview`、`/system/admins`、`/system/roles`、`/profile/security`），**不注册 `/admins`、`/roles`**；catch-all 保持 `redirect: "/"`；`beforeEach` 守卫顺序与 001 完全一致；路由组件全部懒加载并同步更新 `import()` 路径。
- 修改密码逻辑抽取 composable（如 `src/modules/auth/composables/useChangePassword.ts`）供 `ChangePasswordDialog.vue` 与 `ProfileSecurityView.vue` 共用，统一走 `shared/crypto.ts` 的 `encryptCredential` 与 `withCredentialRetry`；成功后 `auth.logout()` + 跳 `/login`。
- 前端加密红线与 001 一致；`@/` alias 不变；禁止 `any` 与 `@ts-ignore`。

## 3. 文档同步

- `docs/development-standards.md` §3.2/§4.2 目录约定改为业务域分包。
- `README.md` 目录树、演示导览路径（`/roles` → `/system/roles`）与菜单描述同步。
- 产出 `docs/verification/012-navigation-modularity.md`。

## 4. AC 覆盖矩阵

| AC | 交付物 / 验证方式 |
|---|---|
| AC-01 | `src/router/menus.ts` + `AppLayout.vue` 配置渲染 |
| AC-02 | `AppLayout.vue` 权限过滤与空分组隐藏；默认角色 / 管理员浏览器实测 |
| AC-03 | `AppLayout.vue` 分组展开、高亮、标题 |
| AC-04 | `router/index.ts` 新路径表、无 `/admins` `/roles` |
| AC-05 | `router/index.ts` 守卫回归 + 浏览器实测 |
| AC-06 | `ProfileSecurityView.vue` + `useChangePassword.ts` + 顶栏跳转 |
| AC-07 | 前端 `src/modules/`、`src/shared/` 文件清单 |
| AC-08 | 前端 `npm run type-check` / `build` + 抓包 0 明文 + 1007 重试 |
| AC-09 | 后端 `app/modules/` 文件清单 |
| AC-10 | 后端 `pytest` 全绿、`ruff check .` 0 错、tests 零改动（P1 修复除外） |
| AC-11 | 开发规范、README、验证记录 |
| AC-12 | 真实浏览器端到端联调与验证记录 |

## 5. 执行顺序

1. 后端模块化迁移与门禁（T02）+ 顺带 001 P1 修复（T03）—— 与前端目录迁移（T04~T06）并行，文件集互不重叠。
2. 文档同步（T07）。
3. QA 独立回归与验证记录（T08）。
4. lead 汇总、commit 并推送 `origin/main`（T09）。
