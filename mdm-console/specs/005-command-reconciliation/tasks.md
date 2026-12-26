# 005 策略下发与回执对账 — 任务清单

- 规格：`specs/005-command-reconciliation/spec.md`（Draft v1，待用户「确认」后冻结为 Approved v1）
- 方案：`specs/005-command-reconciliation/plan.md`

| # | 任务 | 负责 | 对应 AC | 状态 |
|---|---|---|---|---|
| T01 | 需求沟通四项口径确认 + 编写 spec / plan / tasks（Draft → 用户确认冻结 Approved v1） | lead | — | 🟡 待用户确认 |
| T02 | 后端：迁移 `0004_commands`（`command` 19 列 + `device_policy_state` 6 列）、模型/枚举/配置/异常、7 权限键（37→44，新模块「指令与对账」）、4 审计 action（40→44）+ `AuditTargetType.COMMAND`、`modules/command/`（期望策略计算、惰性过期、下发幂等与重试、设备端拉取/回执、管理端模拟与查询、对账与漂移、002 删除清理联动）、`test_005_*.py` + `support_005.py`、既有数量断言同步、`e2e_001_smoke.py` 37→44；`pytest`+`ruff` 全绿 | 后端 | AC-01~AC-47、AC-57~AC-59 | ⬜ |
| T03 | 前端：`src/modules/command/`（api 2 + views 2 + components 4）、`shared/types`、`menus.ts`「策略管理」分组追加「指令中心」「生效与对账」、两条路由；`type-check`/`build` 0 错 | UI | AC-48~AC-55 | ⬜ |
| T04 | 文档同步：`specs/backlog.md`（A5/B3 已覆盖、B5 备注、H9 现状更新）、`README.md`（导览第 11 步、已实现表、路线图移除 005、已知限制、目录树、文档导航） | lead | AC-61 | ⬜ |
| T05 | QA 独立验收：门禁 + 001~004 回归 + 接口黑盒（含设备端真实 HTTP）+ 真实浏览器全流程 + 存储/审计/TTL/对账实时性核对，产出 `docs/verification/005-commands.md` | QA | AC-56、AC-60、AC-61 | ⬜ |
| T06 | 汇总验收、回填 README 数字、commit、推送 `origin/main` | lead | 全部 | ⬜ |

## 依赖

- T01 冻结后 T02 与 T03 可并行（后端与前端文件集不重叠；前端按 spec §3/§6 契约先行）。
- T05 依赖 T02~T04 全部完成；T06 依赖 T05 通过。

## 备注

- 本轮不删除任何目录/文件；`zaoxiang/`、`zaoxiang-acl-recovery/` 不入库；工程师回报不自行 commit/push（lead 在 T06 统一提交）。
- 新增测试命名 `test_acNN_<slug>`，AC-01~AC-45 无缺号；冻结时钟边界用 `monkeypatch` 替换 `clock.now`。
- 既有测试仅允许改数量类硬编码（权限 37→44、模块分布 `[5,10,10,12,7]`、AuditAction 40→44、OpenAPI 51/62、迁移链、002 删除清理计数），语义断言不改。
