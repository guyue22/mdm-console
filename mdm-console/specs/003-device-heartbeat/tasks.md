# 003 设备心跳与在线状态 — 任务清单

- 规格：`specs/003-device-heartbeat/spec.md`（Approved v1.2）
- 方案：`specs/003-device-heartbeat/plan.md`

| # | 任务 | 负责 | 对应 AC | 状态 |
|---|---|---|---|---|
| T01 | 需求沟通四项口径确认 + 冻结 spec / plan / tasks | lead | — | ✅ |
| T02 | 后端：配置与校验、`presence.is_online`、`DEVICE_METADATA_CHANGED`、`heartbeat()`/`simulate_heartbeat()`、设备端心跳与模拟心跳路由、`online` 字段与筛选、测试 `test_003_*.py`；`pytest` + `ruff` 全绿；无新迁移 | 后端 | AC-01~AC-35、AC-43~AC-45 | ✅ |
| T03 | 前端：`DeviceItem.online` / `HeartbeatResult` / `SimulateHeartbeatPayload` 类型、`simulateHeartbeat` API、设备列表在线列/最后心跳列/在线筛选/模拟心跳按钮/15 秒静默轮询；`type-check`/`build` 0 错 | UI | AC-36~AC-41 | ✅ |
| T04 | 文档同步：`specs/backlog.md`（B3/H9/A6 回填）、`README.md`（演示导览、已实现表、路线图、目录树、测试数、文档导航） | lead | AC-46 | ✅ |
| T05 | QA 独立验收：后端门禁 + 001/002 回归 + 前端门禁 + 真实浏览器（离线→模拟心跳→在线→筛选→轮询）+ 存储/审计核对，产出 `docs/verification/003-device-heartbeat.md` | QA | AC-42~AC-46 | ✅ |
| T06 | 汇总验收、commit、推送 `origin/main` | lead | 全部 | ✅ |

## 依赖

- T02 与 T03 可并行（后端与前端文件集不重叠）。
- T05 依赖 T02~T04 全部完成；T06 依赖 T05 通过。
- 收尾结论：T05 通过——`pytest 159 passed`（76+46+37）、`ruff` 0 错、`e2e_001_smoke.py` 100/100、OpenAPI 33/41、权限键 25、AuditAction 33、无新迁移；浏览器 + 设备端 HTTP + 存储审计 **70 PASS / 0 FAIL**，无 P0/P1，2 个 P2 文档项（spec AC-46 文件名口径、README 数字回填）已在 T06 关闭（spec 升 v1.2）；T06 由 lead 统一 commit + push。
