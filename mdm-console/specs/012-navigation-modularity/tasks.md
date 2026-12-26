# 012 导航分组与模块化重构 — 任务清单

- 规格：`specs/012-navigation-modularity/spec.md`（Approved）
- 方案：`specs/012-navigation-modularity/plan.md`

| # | 任务 | 负责 | 对应 AC | 状态 |
|---|---|---|---|---|
| T01 | 冻结 spec / plan / tasks（确认不兼容旧路由，全部改为新路由） | lead | — | ✅ |
| T02 | 后端按业务域迁移到 `app/modules/{auth,system,health}/`，`ApiModel` 移到 `core/api_model.py`，更新 `main.py` 与内部 import，删除旧空目录；`pytest` + `ruff` 全绿 | 后端 | AC-09、AC-10 | ✅ |
| T03 | 顺带收尾 001 两条 P1 + 两条 P2：测试函数名按 spec AC 对齐并同步 `plan.md` 覆盖矩阵；补 AC-47「密码校验失败也消费 nonce」反例；`mfa/verify` 非 6 位 code 返 422/1001 口径写入 `docs/api-decisions.md` 并加断言；`test_ac17` 补文案断言 | 后端 | AC-10 | ✅ |
| T04 | 前端迁移到 `src/modules/{auth,overview,system}/` 与 `src/shared/`，更新所有 import/懒加载路径，删除旧平铺文件 | UI | AC-07、AC-08 | ✅ |
| T05 | 新增 `src/router/menus.ts`；`AppLayout.vue` 配置渲染一级分组、权限过滤、空分组隐藏、自动展开与高亮；顶栏「修改密码」改跳账号安全页 | UI | AC-01~AC-03 | ✅ |
| T06 | `router/index.ts` 改为仅注册新路径（`/overview`、`/system/admins`、`/system/roles`、`/profile/security`），不注册 `/admins` `/roles`；守卫行为不变；新增 `ProfileSecurityView.vue` + 共用 `useChangePassword.ts` | UI | AC-04~AC-06、AC-08 | ✅ |
| T07 | 同步 `docs/development-standards.md`、`README.md` 目录树与新路径演示导览 | 后端 / UI / lead | AC-11 | ✅ |
| T08 | 独立回归：后端 pytest/ruff、前端 type-check/build、真实浏览器菜单权限/新路由守卫/账号安全改密/1007 重试/请求体 0 明文，产出 `docs/verification/012-navigation-modularity.md` | QA | AC-12 | ✅ |
| T09 | 汇总验收、commit、推送 `origin/main` | lead | 全部 | ✅ |

## 依赖

- T02、T03 → 后端文件集；T04、T05、T06 → 前端文件集；两组可并行。
- T08 依赖 T02~T07 全部完成。
- T09 依赖 T08 通过。
