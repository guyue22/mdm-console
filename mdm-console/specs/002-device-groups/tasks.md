# 002 设备注册与分组 — 任务清单

- 规格：`specs/002-device-groups/spec.md`（Approved）
- 方案：`specs/002-device-groups/plan.md`

| # | 任务 | 负责 | 对应 AC | 状态 |
|---|---|---|---|---|
| T01 | 冻结 spec / plan / tasks | lead | — | ✅ |
| T02 | 后端模型、迁移 `0002_device_groups`、10 项权限键登记、13 个审计 action、设备端与管理端 API、注册服务与设备令牌鉴权；`pytest` + `ruff` 全绿 | 后端 | AC-01~AC-42、AC-51~AC-52 | ✅ |
| T03 | 前端 `src/modules/device/` 三层文件与 `src/shared/types` 类型 | UI | AC-45~AC-49 | ✅ |
| T04 | `menus.ts` 新增「设备管理」一级分组、`router/index.ts` 新增三条新路由；`AppLayout.vue` 保持配置驱动不改逻辑 | UI | AC-43~AC-44、AC-50 | ✅ |
| T05 | 注册令牌页（创建一次性明文展示、列表、吊销、模拟注册）、设备列表页、分组管理页；`type-check` / `build` 0 错 | UI | AC-45~AC-50 | ✅ |
| T06 | 文档同步：`README.md` 目录树/演示导览/已实现/文档导航、`specs/backlog.md` 状态回填 | lead | AC-54 | ✅ |
| T07 | QA 独立验收：后端门禁 + 001 回归（76 项 pytest、100 项 E2E）+ 前端门禁 + 真实浏览器全流程与存储/审计核对，产出 `docs/verification/002-device-groups.md` | QA | AC-51~AC-54 | ✅ |
| T08 | 汇总验收、commit、推送 `origin/main` | lead | 全部 | ✅ |

## 依赖

- T02 与 T03~T05 可并行（后端与前端文件集不重叠）。
- T07 依赖 T02~T06 全部完成；T08 依赖 T07 通过。
- 收尾结论：T07 首轮 128 PASS/0 FAIL 并发现前端 P1-1（成员管理弹窗首开空白）→ 修复后复验 129 PASS/0 FAIL，AC-01~AC-54 全部满足，无 P0/P1 遗留；T08 由 lead 统一 commit + push。
