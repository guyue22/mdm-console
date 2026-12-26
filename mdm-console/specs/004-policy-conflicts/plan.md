# 004 策略管理与冲突检测 — 技术方案（plan）

- 对应规格：`specs/004-policy-conflicts/spec.md`（Approved v1）
- 依赖：002（设备/分组/成员关系、`delete_device`/`delete_group`）、003（`device.api_level`）、001（权限与审计）；新增 1 个迁移 `0003_policies`、12 个权限键、7 个审计 action。

## 1. 关键设计

### 1.1 字段目录单一来源 `app/modules/policy/policy_fields.py`
- `POLICY_FIELDS: tuple[PolicyFieldMeta, ...]`（9 项，顺序固定，含 `key/label/type/min_api_level/strictness/constraints`）。
- `validate_policy_body(body: dict) -> dict`：未知 key → 422/`1001`「策略体包含未知字段」；空 dict → 422/`1001`「策略体至少包含一个控制项」；类型严格（bool 仅接受 `isinstance(v, bool)`；int 拒绝 `bool`/`float`/`str`）；范围按元数据；返回按元数据顺序重排的规范 dict；调用方序列化 `ensure_ascii=False, sort_keys=False` 落 `body_json` 前校验 `len(json_str.encode()) <= 4096`。
- `strictness_rank(field, value) -> int`：bool → `1 if value else 0`；`passwordMinLength` → 数值；`screenLockTimeoutSeconds` → `-数值`；数值越大越严格。
- `conflicts_with_metadata()` 保证 `/api/policy-fields` 输出与校验共用同一常量。

### 1.2 模型与迁移 `0003_policies`（`down_revision="0002_device_groups"`）
- `Policy`、`PolicyVersion`、`PolicyAssignment` 三模型加入 `app/models/__init__.py`；`PolicyStatus(StrEnum)` 加入 `enums.py`（DRAFT/ACTIVE/DISABLED）；`AuditTargetType` 增 `POLICY`；`AuditAction` 增 7 项（顺序：`POLICY_CREATE/POLICY_UPDATE/POLICY_ENABLE/POLICY_DISABLE/POLICY_DELETE/POLICY_ASSIGN/POLICY_UNASSIGN`）。
- 迁移仅建三表与索引/唯一约束（`uq_policy_name`、`uq_policy_version_policy_id_version`、`uq_policy_assignment_policy_id_target_type_target_id`、`ix_policy_assignment_target`、`ix_policy_status`）；`downgrade` 仅删三表。SQLite 外键需沿用 0002 的连接级 `PRAGMA foreign_keys` 策略（与 0002 一致）。

### 1.3 服务 `app/modules/policy/service.py`
- 纯函数 `to_detail(policy, assignments, warnings, conflict_count)` 输出 `PolicyDetail`（白名单字段）。
- `create_policy / update_policy / delete_policy / set_status / add_assignments / remove_assignment / list_policies / get_policy_detail / list_versions`。
- 每次创建/更新都在同一事务内写 `PolicyVersion` 快照；`set_status` 幂等（已是目标状态直接返回、不写审计不升版本），非法流转 400/`1006`。
- 审计：`audit.record(..., actor_type=ADMIN, actor_id=admin.id, target_type=AuditTargetType.POLICY, target_id=str(policy.id), detail=audit.describe(...))`；`UPDATE` 的 detail 只记 `version` 与变更字段名；`ASSIGN` 仅在有新增行时写 1 条（detail 含 count/targetType/targetIds 摘要或前若干个）。
- `field_warnings(db, policy, assignments)`：对当前分配命中的设备集合（GROUP → 成员设备；DEVICE → 该设备；去重）中 `api_level` 非空且 `< field.min_api_level` 的字段聚合 `{field, minApiLevel, affectedDeviceCount, sampleDevices(前 5 个 deviceId)}`。
- `cleanup_policy_assignments_for_targets(db, target_type, target_ids)`：供 002 `delete_group`（target_type=GROUP, [group_id]）与 `delete_device`（target_type=DEVICE, [device_id]）在同一事务内调用（`delete(PolicyAssignment).where(...)`）。

### 1.4 冲突计算 `app/modules/policy/conflicts.py`
- `compute_conflicts(db, policy_id: int | None = None) -> dict`（读时计算，无表无缓存）：
  1. 取全部 `ACTIVE` 策略（`policy_id` 过滤只影响输出，不影响命中计算：先算全量再筛选涉及 X 的项，保证 `values` 完整与设备计数正确——policyId 过滤时 `affectedDeviceCount` 仍为命中「X 与至少一个冲突策略」的设备数，实现上先按全量命中求每台设备的冲突字段，再筛出包含 X 的字段项，设备计数=|命中 X 且在该字段上与他人取值不同| 的设备）。
  2. 取 `PolicyAssignment` 中 `policy_id IN active_ids` 的行；GROUP 目标经 `DeviceGroupMember` 展开为设备 id 集合；DEVICE 目标直接并入；对 `(device_pk, policy_id)` 用 `dict[int, set[int]]` 去重（AC-25/31）。
  3. 读 `Device` 必要列（`id, device_id`）；`Device.api_level` 不参与冲突。
  4. 对每台设备、每个字段收集 `{policy_id: value}`；若不同值 ≥2 → 归入 `by_field[field]`：累积 `values`（策略 → 值）、受影响设备列表。
  5. 每字段生成 `ConflictItem`：`values` 按 `priority` 降序、同优先级按 `strictness_rank` 降序；`preferredPolicyId` = 排序后的第一个策略（等价于「优先级最高，若并列取更严格值」）；`affectedDevices` 按 deviceId 排序，超 50 截断并 `devicesTruncated=true`。
  6. `items` 按「受影响设备数降序、字段元数据顺序」稳定排序；`total = len(items)`。
- 复杂度：单库 2~3 次查询 + 内存聚合，演示规模 O(设备×命中策略×字段)；海量治理留 H9/H5。

### 1.5 路由与权限
- `app/modules/policy/api/__init__.py` 聚合 `policy_router`（`/api/policy-fields`、`/api/policies*`、`/versions`、`/assignments`）与 `conflict_router`（`/api/policy-conflicts`）；`app/main.py` 在 device 之后注册。
- 每个端点分别 `Depends(require_perm(<对应权限键常量>))`；12 个键加入 `core/permissions.py` 的 `MODULE_POLICY`（`策略管理`），`all_keys()` 25→37。
- 路由顺序：`/api/policies/{policy_id}` 为 `int` 路径参数，`/api/policy-conflicts` 与 `/api/policy-fields` 为独立前缀，无路径冲突。

## 2. 后端文件改动清单

| 文件 | 改动 |
|---|---|
| `app/models/__init__.py` | 新增 `Policy`、`PolicyVersion`、`PolicyAssignment` 三模型 |
| `app/models/enums.py` | `PolicyStatus`；`AuditAction` +7（33→40）；`AuditTargetType.POLICY` |
| `app/core/permissions.py` | `MODULE_POLICY` 12 键（25→37） |
| `app/core/exceptions.py` | `MSG_POLICY_NAME_EXISTS`「策略名称已存在」、`MSG_POLICY_NOT_FOUND`「策略不存在」、`MSG_POLICY_BAD_TRANSITION`「当前状态不允许该操作」、`MSG_POLICY_BODY_UNKNOWN_FIELD`「策略体包含未知字段」、`MSG_POLICY_BODY_EMPTY`「策略体至少包含一个控制项」、`MSG_POLICY_ASSIGNMENT_NOT_FOUND`「策略分配不存在」 |
| `alembic/versions/0003_policies.py`（新） | 建 `policy/policy_version/policy_assignment` 与约束索引，可升降级 |
| `app/modules/policy/__init__.py`、`policy_fields.py`、`schemas.py`、`service.py`、`conflicts.py`、`api/__init__.py`、`api/policies.py`、`api/conflicts.py`（新） | 领域元数据与校验、Pydantic 模型、服务与冲突计算、12 个端点 |
| `app/modules/device/service.py` | `delete_device()` 与 `delete_group()` 内调用 `cleanup_policy_assignments_for_targets()`（同事务，不改返回值/错误码） |
| `app/main.py` | 注册 policy 路由 |
| `tests/support_004.py`（新） | 创建策略/分配/冲突断言等测试 helper |
| `tests/test_004_fields_policies.py`（新） | AC-01~AC-13、AC-17~AC-18 |
| `tests/test_004_lifecycle_assignments.py`（新） | AC-14~AC-16、AC-19~AC-27 |
| `tests/test_004_conflicts.py`（新） | AC-28~AC-40 |
| `tests/test_004_permissions_contract.py`（新） | AC-41~AC-45、AC-55 + 契约断言（42 路径 / 53 操作、37 权限、40 action、迁移仅 0001/0002/0003） |
| `tests/test_001_audit_seed.py`、`test_001_auth_me_password.py`、`test_001_roles.py`、`test_002_simulate_permissions.py` | 权限键数 25→37、`len(AuditAction)` 33→40（仅数量类断言） |
| `scripts/e2e_001_smoke.py` | `/api/auth/me` 权限键数断言 25→37（与 002 轮同一类改动，1 处） |

新增测试函数命名 `test_acNN_<slug>` 并注释 `# AC-NN`。

## 3. 前端文件改动清单

| 文件 | 改动 |
|---|---|
| `src/shared/types/index.ts` | 新增 `PolicyFieldMeta`、`PolicyListItem`、`PolicyDetail`、`PolicyAssignmentItem`、`PolicyVersionItem`、`PolicyFieldWarning`、`ConflictItem`、`ConflictValue`、`PolicyPayload`、`PolicyListParams` 等 camelCase 类型 |
| `src/modules/policy/api/policies.ts`、`conflicts.ts`（新） | `getPolicyFields`、`listPolicies`、`createPolicy`、`getPolicy`、`updatePolicy`、`deletePolicy`、`enablePolicy`、`disablePolicy`、`listPolicyVersions`、`addPolicyAssignments`、`removePolicyAssignment`；`listPolicyConflicts(params?)`（均走 `shared/http.ts`） |
| `src/modules/policy/views/PoliciesView.vue`（新） | 筛选/分页/表格/行操作/新建；内嵌 `PolicyEditDialog`、`PolicyAssignDialog`、`PolicyVersionsDrawer` 的状态管理 |
| `src/modules/policy/views/PolicyConflictsView.vue`（新） | 冲突清单 + 策略下拉过滤 + 空态 + 说明提示 |
| `src/modules/policy/components/PolicyEditDialog.vue`（新） | 动态字段表单（依据 `/api/policy-fields`：bool→`el-switch`，int→`el-input-number` 带 min/max；展示 `API ≥ N` 提示）；仅提交已启用字段；前端预校验 + 后端错误原样展示；编辑时回显已有 body 与 `fieldWarnings` |
| `src/modules/policy/components/PolicyAssignDialog.vue`（新） | 分组多选与设备勾选（设备列表复用 `listDevices`，支持 keyword 搜索与在线 tag）；保存批量分配；已分配列表可移除 |
| `src/modules/policy/components/PolicyVersionsDrawer.vue`（新） | `el-drawer` + `el-timeline` 版本历史，body 以 `<pre>` 格式化只读展示 |
| `src/router/menus.ts` | 「设备管理」之后、「系统管理」之前新增一级分组「策略管理」（`/policies`、`/policy-conflicts`，`icon` 沿用既有图标集） |
| `src/router/index.ts` | 新增两条懒加载路由及 `meta.title/permission` |

约束：`<script setup lang="ts">`、TS strict、无 `any`/`@ts-ignore`、不新增依赖、不改既有模块逻辑。

## 4. 验证设计（QA 独立验收）

- 后端门禁：`pytest`（159 + 004 新增）、`ruff`；`alembic upgrade head`（新库）到 `0003_policies`，`downgrade 0002_device_groups` 后再升级通过；OpenAPI 42 路径 / 53 操作；`all_keys()`=37；`len(AuditAction)`=40；`e2e_001_smoke.py --spawn` 100/100。
- 功能黑盒（真实 HTTP + 仓库外临时库）：建策略（含未知字段/越界/空 body/超长/重名负向）→ 改两次看版本快照 v1/v2/v3 → 非法状态流转 / 幂等 enable → 分配多分组+直挂 → 冲突清单（同值不冲突、不同字段不冲突、DRAFT/DISABLED 不参与、priority 与严格度裁定、policyId 过滤、移除分配/停用后消失、删除设备/分组后分配清理）→ `fieldWarnings`（apiLevel 低版本设备提示、无 apiLevel 不计、心跳更新 apiLevel 后重算）。
- 存储/审计：`policy/policy_version/policy_assignment` 行数与内容核对；删除策略级联；7 个新 action 真实触发且 detail 无敏感；连续幂等操作不产生多余审计。
- 真实浏览器（仓库外临时库 + uvicorn + vite + headless Edge CDP）：AC-46~AC-54 全流程 + 001/012/002/003 菜单与核心页回归。
- 文档：`docs/verification/004-policies.md`、backlog B1/B2/B4、README（导览第 10 步、已实现表、路线图、目录树、文档导航）。

## 5. AC 覆盖矩阵

| AC | 覆盖方式 | 责任 |
|---|---|---|
| AC-01~AC-13 | `test_004_fields_policies.py` | 后端 |
| AC-14~AC-16、AC-19~AC-20 | `test_004_lifecycle_assignments.py` | 后端 |
| AC-17~AC-18 | `test_004_fields_policies.py` / `test_004_lifecycle_assignments.py` | 后端 |
| AC-21~AC-27 | `test_004_lifecycle_assignments.py` | 后端 |
| AC-28~AC-36 | `test_004_conflicts.py` | 后端 |
| AC-37~AC-40 | `test_004_conflicts.py`（含心跳更新 apiLevel 后重算） | 后端 |
| AC-41~AC-45 | `test_004_permissions_contract.py` + 契约断言 + QA 复跑 `e2e_001_smoke.py` | 后端 + QA |
| AC-46~AC-54 | 前端门禁（type-check/build）+ 真实浏览器 CDP 实测 | UI + QA |
| AC-55 | QA 核对 `alembic/versions/`（0001~0003）与升降级 | QA |
| AC-56~AC-57 | QA 独立跑 pytest/ruff/OpenAPI/e2e_001 | QA |
| AC-58~AC-59 | QA 产出 `docs/verification/004-policies.md`；lead 回填 backlog 与 README | QA + lead |

## 6. 实施顺序与分工

1. T01 lead：spec 冻结 + plan/tasks。
2. T02 后端（android-backend-engineer）：按 §2 实现 + 测试，自验 pytest/ruff/e2e_001，回报数字与遗留（不 commit）。
3. T03 前端（android-ui-engineer）：按 §3 实现，自验 type-check/build（不 commit）。
4. T04 lead：文档同步（backlog、README 结构与数字占位）。
5. T05 QA（android-qa-engineer）：独立验收 + 复验至放行，产出验证记录（不 commit）。
6. T06 lead：回填 README 数字、关闭 P2、统一 commit + push `origin/main`。

T02 与 T03 可并行；T05 依赖 T02~T04 完成。

## 7. 风险与回退

- `delete_group/delete_device` 加清理调用触及 002 既有服务 → 以 002 现有 46 项测试全绿为回归判据；清理只加 `DELETE policy_assignment WHERE target_type=? AND target_id=?`，不改返回值与错误分支。
- 权限键 / AuditAction 数量变化导致既有测试硬编码失败 → 已列出允许更新的文件清单（仅数量断言），其余断言不得改。
- 前端动态表单与后端字段元数据漂移 → 表单完全由 `GET /api/policy-fields` 驱动，前端只按 `type` 渲染，不硬编码字段清单（仅字段中文标签来自后端 `label`）。
- 回退：回退本 feature 需删三表（`downgrade 0002_device_groups`）并还原权限/枚举/路由/前端文件；不影响 001~003 数据。
