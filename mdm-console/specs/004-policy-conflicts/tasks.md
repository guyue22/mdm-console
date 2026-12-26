# 004 策略管理与冲突检测 — 任务清单

- 规格：`specs/004-policy-conflicts/spec.md`（Approved v1）
- 方案：`specs/004-policy-conflicts/plan.md`

| # | 任务 | 负责 | 对应 AC | 状态 |
|---|---|---|---|---|
| T01 | 需求沟通四项口径确认 + 冻结 spec / plan / tasks | lead | — | ✅ |
| T02 | 后端：策略字段目录与校验、三模型与迁移 `0003_policies`、12 权限键（25→37）、7 审计 action（33→40）、策略 CRUD/状态机/版本快照/分配/冲突计算/兼容提示、002 删除清理联动、`test_004_*.py`、`e2e_001_smoke.py` 权限数 25→37；`pytest`+`ruff` 全绿 | 后端 | AC-01~AC-45、AC-55~AC-57 | ✅ |
| T03 | 前端：`modules/policy/`（api 2 + views 2 + components 3）与共享类型、`menus.ts` 新增「策略管理」分组、两条路由；`type-check`/`build` 0 错 | UI | AC-46~AC-53 | ✅ |
| T04 | 文档同步：`specs/backlog.md`（B1/B2/B4 回填）、`README.md`（导览第 10 步、已实现表、路线图、目录树、文档导航） | lead | AC-59 | ✅ |
| T05 | QA 独立验收：门禁 + 001/002/003 回归 + 真实浏览器全流程 + 存储/审计/冲突实时性核对，产出 `docs/verification/004-policies.md` | QA | AC-54、AC-58、AC-59 | ✅ |
| T06 | 汇总验收、回填 README 数字、commit、推送 `origin/main` | lead | 全部 | ✅ |

## 依赖

- T02 与 T03 可并行（后端与前端文件集不重叠）。
- T05 依赖 T02~T04 全部完成；T06 依赖 T05 通过。

## 收尾结论（lead，2026-12-26）

- **交付**：后端 `modules/policy/`（9 字段白名单单一来源、策略 CRUD + 状态机 + 版本快照、分组/设备分配、读时冲突检测与裁定预览、`fieldWarnings` 兼容提示、002 删除清理联动）+ 迁移 `0003_policies`（`policy` 11 列 / `policy_version` 9 列 / `policy_assignment` 6 列，可升降级）+ 权限键 25→37（新增「策略管理」模块 12 项）+ 审计 action 33→40（7 个 `POLICY_*` + `AuditTargetType.POLICY`）；前端 `modules/policy/`（api 2 + views 2 + components 3）、菜单新增「策略管理」分组、两条路由；`scripts/e2e_001_smoke.py` 权限数 25→37。
- **门禁**：`pytest 205 passed`（001 76 + 002 46 + 003 37 + 004 46，零回归）、`ruff All checks passed!`、`e2e 100/100`、`type-check`/`build` 0 错、OpenAPI 42 路径 / 53 操作、权限 37（模块分布 `[5,10,10,12]`）、AuditAction 40、Alembic 独立库升→降→再升通过。
- **独立验收（T05）**：接口黑盒 142 PASS / 0 FAIL；真实浏览器 79 PASS / 0 FAIL（菜单/权限、策略全流程、冲突实时性、版本抽屉、分配弹窗、`fieldWarnings`、筛选分页、只读账号 403/1003、001/012/002/003 回归）；无 P0 / P1；3 个 P2 处置见 `docs/verification/004-policies.md` §9（P2-1 README 回填 79/79 已关闭；P2-2 以 backlog「部分覆盖」为准、不改冻结 spec；P2-3 行按钮裁剪记入 README 已知限制与 backlog 后续迭代）。
- **DoD**：五项满足；004 关闭，下一 feature 为 005 策略下发与回执对账。
