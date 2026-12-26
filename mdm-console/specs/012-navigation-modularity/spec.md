# 012 导航分组与模块化重构 — 规格说明

- 状态：Approved（2026-12-26 用户确认并明确「不兼容旧路由，全部改为新路由」；后续变更须版本 +1 并说明原因）
- 创建日期：2026-12-26
- 类型：架构与界面重构（不新增后端业务接口、不改数据库、不改认证与授权语义）
- 依据：`specs/000-constitution.md` v1.1、`specs/001-auth-rbac/spec.md` Approved v3、`docs/development-standards.md`

## 1. 背景与问题

001 完成后，左侧菜单是平铺的三项（`总览 / 账号管理 / 角色管理`），前端 `views/`、`api/`、`components/` 均为单层平铺；后端按技术层分为 `api/`、`schemas/`、`services/`、`models/`。随着 002~011 陆续加入设备管理、策略、合规等模块，菜单与同名文件会迅速堆积，难以维护。

本 feature 仅做**结构与导航分层**：把菜单改为「一级分组 + 二级页面」，前后端代码都改为按业务域分包，为后续 feature 建立可复制的组织范式。

## 2. 已确认的三项口径（用户 2026-12-25 拍板）

1. 一级菜单：`工作台 / 系统管理 / 个人中心`；空分组（无可见子项）自动隐藏；后续设备、策略、合规等直接追加一级分组。
2. 代码组织：前后端都按业务域分包（前端 `src/modules/`，后端 `app/modules/`）。
3. 路由：改为 `/system/admins`、`/system/roles`，**不保留** `/admins`、`/roles` 旧路径（用户 2026-12-26 明确「不需要兼容旧路由，直接全部改为新路由」）；未知路径统一落现有 catch-all 重定向到 `/` → `/overview`。

## 3. 用户故事与验收标准

### US-01 分组导航（AC-01~AC-03）

**AC-01** 左侧菜单由配置驱动（`src/router/menus.ts`），包含且仅包含三个一级分组：工作台（子项：总览）、系统管理（子项：账号管理、角色管理）、个人中心（子项：账号安全）。不得在 `AppLayout.vue` 中硬编码菜单项数组。

**AC-02** 菜单按权限过滤：子项含 `permission` 时以 `auth.hasPerm(...)` 判定；过滤后**没有任何可见子项的一级分组自动隐藏**。默认角色（0 权限）登录后不应看到「系统管理」分组；管理员角色看到全部三组。

**AC-03** 当前路由所属的一级分组自动展开（`:default-openeds` 或等价机制），当前二级项高亮；顶栏标题与当前路由 `meta.title` 一致；`el-menu` 保持 `router` 模式。

### US-02 路由与权限守卫回归（AC-04~AC-05）

**AC-04** 管理台路由为：
| 路径 | 页面 | 权限 |
|---|---|---|
| `/overview` | 总览 | 无 |
| `/system/admins` | 账号管理 | `GET /api/admins` |
| `/system/roles` | 角色管理 | `GET /api/roles` |
| `/profile/security` | 账号安全（修改密码） | 无（基础端点） |

**AC-05** `router.beforeEach` 守卫顺序与行为与 001 一致（未登录跳 `/login?redirect=`、有 token 未加载拉 `fetchMe()`、已登录访问 `/login` 跳 `/`、无权限提示「无权限」并回 `/overview`）；`/admins`、`/roles` 不再注册，访问时由 `/:pathMatch(.*)*` 统一重定向至 `/` → `/overview`。

### US-03 个人中心页面（AC-06）

**AC-06** 新增「账号安全」页（`/profile/security`）：展示本人信息与修改密码表单，复用 001 的双信封加密提交逻辑（`currentPasswordCipher` + `newPasswordCipher`，各自独立 nonce，统一走 `withCredentialRetry`），成功后按 001 规则清登录态并跳 `/login`。顶栏「账户设置」下拉中的「修改密码」改为跳转该页面（或保留复用同一逻辑的弹窗，不得出现两份独立实现）；「退出登录」保持不变。

### US-04 前端模块化（AC-07~AC-08）

**AC-07** 前端目录按业务域分包，落盘结构如下（原平铺文件为「移动」，不得复制出双份）：

```
src/
├── App.vue
├── main.ts
├── layouts/AppLayout.vue                # 按 menus.ts 渲染分组
├── router/
│   ├── index.ts                         # 路由注册 + 守卫（仅新路径，无旧路径重定向）
│   └── menus.ts                         # 一级分组与二级页面配置
├── stores/auth.ts                       # 认证状态（不变）
├── modules/                             # 业务域
│   ├── auth/
│   │   ├── api.ts                       # 原 api/auth.ts
│   │   ├── views/LoginView.vue
│   │   └── components/ChangePasswordDialog.vue
│   ├── overview/views/OverviewView.vue
│   ├── system/
│   │   ├── api/{admins,roles,permissions}.ts
│   │   ├── views/{AdminsView,RolesView}.vue
│   │   └── components/PermissionTree.vue
│   └── profile/views/ProfileSecurityView.vue
├── shared/
│   ├── http.ts                          # 原 api/http.ts（401/1007 约定不变）
│   ├── crypto.ts                        # 原 utils/crypto.ts（唯一加密入口）
│   ├── format.ts                        # 原 utils/format.ts
│   ├── validators.ts                    # 原 utils/validators.ts
│   └── types/index.ts                   # 原 types/index.ts
├── components/                          # 仅跨模块通用组件（本轮无，保留占位说明）
└── assets/styles/main.css
```

**AC-08** 前端加密红线与 001 完全一致：唯一加密入口 `shared/crypto.ts`、提交体仅密文字段、密码不落 store/storage/console/URL、`1007` 走 `withCredentialRetry`；`npm run type-check` 与 `npm run build` 均 0 错；禁止 `any` 与 `@ts-ignore`；路由懒加载保留。

### US-05 后端模块化（AC-09~AC-10）

**AC-09** 后端按业务域分包，`core/`、`db/`、`models/`、`audit.py`、`main.py` 保持共享基础设施不动，业务代码移动为：

```
app/
├── main.py  audit.py
├── core/  db/  models/                  # 不变（core/api_model.py 承接 ApiModel 基类）
└── modules/
    ├── auth/{api.py, schemas.py, service.py, password_policy.py}
    ├── system/
    │   ├── api/{admins,roles,permissions}.py
    │   ├── schemas/{admin,role}.py
    │   └── services/{admin_service,role_service}.py
    └── health/api.py
```

**AC-10** 后端契约零变更：公开端点 4 个、基础端点 2 个、受保护权限键 15 个、错误码、审计 action 19 个、响应字段与文案均与 001 一致；`core/permissions.py` 权限目录不变；`tests/` 全部测试文件与用例名零改动；`pytest` 全绿、`ruff check .` 0 错。

### US-06 文档与回归（AC-11~AC-12）

**AC-11** 同步更新：`docs/development-standards.md` §3.2/§4.2 目录约定、`README.md` 目录树与演示导览中的菜单/路径描述、验证记录 `docs/verification/012-navigation-modularity.md`。

**AC-12** 回归验证：后端 pytest 全绿 + ruff 0 错；前端 type-check/build 通过；真实服务联调核对三组菜单按权限显隐、新路径权限守卫（`/admins`、`/roles` 不再注册）、修改密码双信封成功与旧 token 吊销、`1007` 公钥轮换重试、抓包 0 明文密码。

## 4. 非目标

- 不新增 002~011 的业务功能或接口；未实现模块的分组不预设占位。
- 不改数据库表结构、迁移、种子账号、权限目录、密钥管理与审计规则。
- 不引入新依赖、不更换前端/后端技术栈。

## 5. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 文件大面积移动导致 import / alias 断裂 | 移动后用 `pytest`、`ruff`、`vue-tsc`、`vite build` 四道门禁全量校验；后端仅 `main.py` 与 `modules/` 内部 import 变更，tests 不依赖被移动模块 |
| 旧链接/旧联调脚本指向 `/admins`、`/roles` 失效 | 按用户口径不做兼容；README 演示导览与 012 验证记录全部改用新路径，旧地址由 catch-all 回 `/overview` |
| 修改密码逻辑复制到两处产生分叉 | 顶栏弹窗与「账号安全」页共用同一 composable 或同一组件提交方法 |

## 6. DoD

1. AC-01~AC-12 逐条满足并有对应验证记录。
2. 后端 `pytest` 全绿、`ruff check .` 0 错；前端 `npm run type-check`、`npm run build` 0 错。
3. 真实浏览器联调通过菜单分组显隐、新路径权限守卫（含 `/admins`、`/roles` 不注册而回 `/overview`）、账号安全页修改密码与 `1007` 重试，请求体 0 明文。
4. 文档同步完成，无残留旧目录文件，commit 可追溯，推送到 `origin/main`。
