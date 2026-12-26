# 002 设备注册与分组 — 技术方案

- 依据：`specs/002-device-groups/spec.md`（Approved，AC-01~AC-54）、`docs/development-standards.md`、`specs/000-constitution.md` v1.1
- 原则：延续 001 的契约/加密/审计约定与 012 的业务域分包；不新增错误码、不引入新依赖、不改动 001 表结构与接口语义。

## 1. 后端分层与文件清单

沿用 `app/modules/` 业务域分包，新增 `app/modules/device/`：

```
backend/app/modules/device/
├── __init__.py
├── api.py                 # 设备端路由聚合器（/api/device/v1/*）+ 管理端 router 集合
├── api/
│   ├── __init__.py
│   ├── device_portal.py   # POST /api/device/v1/register、GET /api/device/v1/me
│   ├── devices.py         # GET/PATCH /api/devices、disable/enable/retire/delete
│   ├── groups.py          # /api/device-groups CRUD + members
│   └── tokens.py          # /api/enrollment-tokens CRUD + revoke + simulate-register
├── schemas.py             # 全部请求/响应 ApiModel（camelCase、extra="forbid"）
├── service.py             # 注册令牌、设备、分组、成员服务；真实注册与模拟注册共用 register_device()
└── device_auth.py         # 设备令牌鉴权依赖 get_current_device（sha256 查库 + ACTIVE 校验）
```

共享层仅做**增量扩展**：
- `app/models/__init__.py`：新增 `EnrollmentToken`、`DeviceGroup`、`Device`、`EnrollmentTokenGroup`、`DeviceGroupMember`；保持 `Base` 与 001 模型不变。
- `app/models/enums.py`：新增 `DeviceStatus(str, Enum)` = ACTIVE/DISABLED/RETIRED、`EnrollmentTokenStatus`（派生状态）。
- `app/core/permissions.py`：新增模块「设备管理」10 项权限键常量与目录登记（15 → 25）。
- `app/audit.py` + `app/models/enums.py` `AuditAction`：新增 13 个 action（19 → 32），`detail` 白名单不含令牌/哈希。
- `app/main.py`：注册设备端 router（独立鉴权，不挂 `require_perm`）与管理端 router（挂 `require_perm`）。
- `alembic/versions/0002_device_groups.py`：新建 5 张表 + 索引，`down_revision = "0001_init_auth_rbac"`，可升可降。

## 2. 关键实现约束

1. **令牌哈希**：`hashlib.sha256(plaintext.encode()).hexdigest()`；明文由 `secrets.token_urlsafe(32)` 生成，仅注册/创建响应返回一次，禁止进日志、审计、DB。
2. **注册原子性**：`register_device(session, token_plaintext, payload)` 内同一事务完成「令牌状态校验 → `used_count += 1` → 设备落库 → 预绑分组写入成员表」，冲突回滚。
3. **设备令牌鉴权**：`Authorization: Bearer <deviceToken>` → 查 `device_token_hash` → 仅 `status == ACTIVE` 放行；禁用/退役即时失效，启用不恢复旧令牌。
4. **时钟可注入**：令牌过期判断用 `app.core.clock.now()`，测试冻结时钟，禁止 `time.sleep`。
5. **冻结时钟/低 Argon2 参数**：沿用 001 `tests/conftest.py` 与 `support.py`；001 全部 76 项零回归。
6. **错误码不新增**：失效令牌 400/1006、冲突 409/1005、参数 422/1001、未认证 401/1002、未找到 404/1004、无权限 403/1003。

## 3. 前端分层与文件清单

沿用 `src/modules/` + `src/router/menus.ts`：

```
frontend/src/modules/device/
├── api/{devices,groups,tokens}.ts
├── views/{DevicesView,DeviceGroupsView,EnrollmentTokensView}.vue
└── components/{DeviceEditDialog,GroupMembersDialog,TokenCreateDialog,SimulateRegisterDialog}.vue
```

- `src/router/menus.ts`：在「工作台」后、「系统管理」前插入一级分组「设备管理」，子项 `/devices`、`/device-groups`、`/enrollment-tokens`，各带对应 GET 权限键；空分组隐藏机制不变。
- `src/router/index.ts`：新增三条懒加载路由与 `meta.permission`。
- `src/shared/types/index.ts`：新增 `DeviceItem`、`DeviceGroupItem`、`EnrollmentTokenItem` 等 camelCase 类型。
- 明文令牌/设备令牌仅在创建/模拟注册成功弹窗本地 `ref` 展示一次，关闭即清空；不写 store/storage/console/URL。
- 不新增 npm 依赖；禁用 `any` 与 `@ts-ignore`；所有危险操作 `ElMessageBox.confirm` 二次确认、`ElMessage` 原样展示后端文案。

## 4. 文档与验证

- `docs/verification/002-device-groups.md`：命令、AC-01~AC-54 覆盖表、存储与审计核对、浏览器实测、问题清单、DoD 结论。
- `specs/backlog.md`：A3、C2 回填「已覆盖（002）」；A4（路径预留）、C1（`rule_json` 预留）、C4/A6（模拟注册入口）标注部分覆盖/预留。
- `README.md`：目录树、演示导览、已实现表、文档导航同步。

## 5. AC 覆盖矩阵

| AC 段 | 覆盖方式 |
|---|---|
| AC-01~AC-10 注册令牌管理 | 后端 pytest + 审计 + 存储核对 |
| AC-11~AC-20 设备注册与令牌鉴权 | 后端 pytest + 事务回滚负向用例 + DB 哈希核对 |
| AC-21~AC-28 设备主数据 | 后端 pytest + 响应字段白名单断言 |
| AC-29~AC-36 分组与成员 | 后端 pytest + 多对多与幂等断言 |
| AC-37~AC-42 模拟注册与权限 | 后端 pytest + `all_keys()`=25 + 角色即时生效 |
| AC-43~AC-50 前端 | `type-check`/`build` + 真实浏览器 CDP 实测 |
| AC-51~AC-54 质量与文档 | Alembic 升降级 + 001 回归 76 项 + E2E 100 项 + 验证记录与文档导航 |

## 6. 执行顺序

1. T02 后端模型/迁移/权限/服务/接口 + 测试，与 T05/T06 前端模块/菜单/路由并行（文件集不重叠，`src/shared/types` 由 UI 改、后端不涉及）。
2. T07 文档同步（lead）。
3. T08 QA 独立验收与验证记录。
4. T09 commit + push `origin/main`。
