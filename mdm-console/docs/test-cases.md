# MDM 平台测试用例清单（内部）

> 内部文档，不对外。字段名按 backend 冻结稿（含 J 轮定稿：`dedupe_key`/`active_key` 双列、指令六态、`EXEC_TIMEOUT`、`verifyEvidence` 逐字段判定表、哈希链算法口径、action 42 条）。
> 三块：① 冒烟集（发布阻断）② 回归触发规则矩阵 ③ 关键负向/边界用例。完整用例库待契约文件解冻后展开。
> U-1~U-4 已定稿（见 §4），原先标「待定」的断言已回填为确定值。
> 注意：本文件为内部文档，对外投递前须把 `dedupe_key`/`active_key`/`recordHash` 等内部字段名改写为白话。

## 1. 冒烟集（24 条，10 分钟内跑完，任一失败即阻断发布）

| ID | 场景（步骤） | 预期断言 | 级别 |
|---|---|---|---|
| S-01 | 正确口令登录 | 200 + token；审计 `AUTH_LOGIN_SUCCESS`，actor/actorType=ADMIN/actorRole 齐全 | P0 |
| S-02 | 错误口令登录 | 401；审计 `AUTH_LOGIN_FAILED`，`actor=null`、`actorType=ANONYMOUS`，ip/requestId 齐全 | P0 |
| S-03 | 无 token 访问受保护接口 | 401，不泄露资源是否存在 | P0 |
| S-04 | 非 SUPER_ADMIN 调 `ADMIN_DELETE` | 403 + 审计 `ACCESS_DENIED`（detail 脱敏，见 F-01/F-02） | P0 |
| S-05 | 创建分组 | 201；审计 `GROUP_CREATE`；`seq` 连续 +1 | P0 |
| S-06 | 凭有效 enrollment token 注册设备 | 201；`deviceUid` 为服务端 UUID；`lastSeenAt` 已置；审计 `DEVICE_REGISTER` | P0 |
| S-07 | 同一 `deviceUid` 用有效 token 再次注册 | 视为重新纳管：状态 `ACTIVE`、`reactivatedCount++`、不产生第二条设备行 | P0 |
| S-08 | 用已吊销/不存在的 token 注册 | 401/403；审计 `ENROLLMENT_REJECTED`；不建设备 | P0 |
| S-09 | 心跳（含 `securityPatchLevel`/`romName`/`romVersion`/`clientVersion`/`batteryLevel`） | 200；响应含 `serverTime` + `pendingCommandCount`；`lastSeenAt` 用服务端时间；`onlineStatus=ONLINE` | P0 |
| S-10 | 心跳上报 SPL 后查设备 | `compliance` 三态之一且非空；报表 `reportedPatchLevel` 与上报值一致 | P0 |
| S-11 | 设备拉取 pending-commands | `{items[], serverTime}`；每项含 `commandId/commandType/policyId/policyVersion/payload/issuedAt/expiresAt/attemptCount` | P0 |
| S-12 | 对同设备重复 `POLICY_DEPLOY` 同一 policyVersion | 200 + `deduplicatedCount:1` + `existingCommandIds[]`；不生成第二条活跃指令 | P0 |
| S-13 | ack `ACKED` + `verifyEvidence` 与目标态一致 | `appliedStatus=APPLIED`；`executedPolicyVersion` 落库；`verifiedFields[]` 非空 | P0 |
| S-14 | ack `ACKED` 但 `verifyEvidence` 为空 | `appliedStatus` 仍为 `PENDING`（**禁止 ACKED 自动 APPLIED**） | P0 |
| S-15 | ack `FAILED` + `errorCode=ROM_BLOCKED` | `appliedStatus=FAILED`；errorCode 原样落库；进失败率分母 | P0 |
| S-16 | 同 `receiptId` 原样重传 | 200 + 首次结果；不新增回执、不重复改状态；内容不同则 409（见 D-02） | P0 |
| S-17 | 补丁合规报表 | 每台设备 `compliance` 三态；`missingCves[]` 含 `cveId`+`severity`；`baselineBulletinId` 可追溯 | P0 |
| S-18 | 兼容矩阵按 `capability`+`androidVersion`+`romName` 过滤 | 过滤生效；非 `SUPPORTED` 行必带 `note`；`source` ∈ DOC/TESTED，带 `verifiedAt`/`evidence` | P0 |
| S-19 | 审计日志按 action/actor/时间过滤 + 翻页 | 结果正确、翻页不重不漏；只读查询不新增审计记录 | P1 |
| S-20 | 审计导出 | CSV/JSONL 含 `seq/prevHash/recordHash`；导出自身写一条 `AUDIT_LOG_EXPORT` | P0 |
| S-21 | 契约守卫（自动遍历 action 枚举） | 42 条 action 每条至少一条可达路径（不可达即红）；不得出现已删的 3 条 | P0 |
| S-22 | 仪表盘指标接口 | 200；在线率/合规率/待执行指令数非空、口径自洽（口径见 §5，UNKNOWN 剔除见 G-04） | P1 |
| S-23 | 同设备重复下发 `WIPE` | 409 `COMMAND_ALREADY_ACTIVE` + `details.existingCommandId`；DB 活跃行仅 1 条 | P0 |
| S-24 | 审计完整性校验接口 | `GET /api/audit-logs/integrity?fromSeq=&toSeq=` 返回 `{valid:true, checkedCount, anchorPrevHash}` | P0 |

## 2. 回归触发规则矩阵

| 触发事件 | 必跑范围 | 粒度 | 阻断条件 |
|---|---|---|---|
| R1 任一 API 契约变更（路径/字段/枚举） | 全量 API 回归 + S-01~S-24 + 契约守卫 | 全量 | 任一冒烟失败 |
| R2 新增/修改 `commandType` 或 policy 目标态字段 | 该策略全链路：下发→拉取→ack→复验→effective-policy→审计 + 证据判定表逐字段 | 单策略全路径 | 链路任一点断 |
| R3 客户端版本发布 | 冒烟集 + 矩阵按 `romName` 抽样（每 capability 至少 1 行 `TESTED`）+ 自升级/回滚 | 抽样 | 矩阵无 TESTED 证据 |
| R4 机型/ROM 升级后重测 | 受影响型号矩阵行重测 + 该机型回归 | 单机型 | 该行结论未更新 |
| R5 月度补丁基线录入 | SPL 三态判定（G 组全组）+ 合规报表 + UNKNOWN 排除 | 全量设备集 | 合规率口径不符 |
| R6 权限模型变更（role/permission） | RBAC 负向矩阵全量 + 403 留痕（F 组） | 全量 | 越权通过或未留痕 |
| R7 审计字段/哈希链实现变更 | E 组全组 + 导出/完整性接口 | 全量 | seq 断号或复算不一致 |
| R8 数据库迁移 / 唯一索引变更 | 去重与幂等组（S-12/S-16/S-23、A 组、D 组）+ 并发用例 | 全量 | 出现重复活跃指令 |
| R9 依赖升级（Spring Boot / H2 / 安全相关） | 冒烟集 + 全量单元测试 + 覆盖率门禁 | 全量 | 覆盖率跌破门禁 |
| R10 CVE 修复类变更 | 对应 CVE 场景回归 + 冒烟集 | 单点 + 冒烟 | 冒烟失败 |

## 3. 关键负向 / 边界用例

### A 组：指令去重、重试与状态机
| ID | 场景 | 预期 |
|---|---|---|
| A-01 | 同设备连发两次 `WIPE`（首条仍活跃）；`LOCK_DEVICE`/`REBOOT` 各连发 3 次 | 第二次起 409 `COMMAND_ALREADY_ACTIVE` + `details.existingCommandId`；各仅 1 条活跃；`dedupe_key` 形如 `CMD:LOCK_DEVICE` |
| A-02 | 前条 `WIPE` 已终态（ACKED/FAILED/CANCELED）后再发 | 允许新建一条；`active_key` 置 NULL 仅限 retryExhausted=true / EXPIRED / SUPERSEDED / CANCELED /（ACKED 且 appliedStatus ∈ {APPLIED, UNVERIFIED}） |
| A-03 | 并发 10 个 `WIPE` 请求 | 仅 1 条 201，其余 409；DB 活跃行数 = 1；`(device_id, active_key)` 无重复 |
| A-04 | 策略类重复 deploy（非复验期） | 200 幂等分支 + `deduplicatedCount>0`；`dedupe_key` 形如 `POLICY:{id}:{ver}:{type}` |
| A-05 | ACKED 且 `appliedStatus=PENDING`（复验期）再 deploy 同版本 | 仍走幂等分支，`active_key` 保留不释放 |
| A-06 | `appliedStatus=UNVERIFIED` 后重发同版本 | 允许新建指令行（`active_key` 已释放） |
| A-07 | 可重试 FAILED（errorCode ∈ {NETWORK_ERROR, EXEC_TIMEOUT, ROM_BLOCKED} 且 `attemptCount<maxAttempts`） | 同一行回 PENDING、`attemptCount+1`、不新建行；`active_key` 全程非空（判定与处置同一事务）；**重试窗口内并发再发同 `dedupe_key` 请求 → 409 或幂等分支，不得出现第二条活跃行**（反侧断言，不接受"先释放再回填"） |
| A-08 | FAILED 且重试耗尽 | 终态 FAILED + `retryExhausted=true` + 保留最后 errorCode；`active_key` 置 NULL |
| A-09 | 对非 PENDING 指令调 cancel | 409 `INVALID_STATE_TRANSITION`；PENDING 可取消 → `CANCELED` |
| A-10 | 到 `expiresAt` 仍未被拉取 | 指令 `EXPIRED`（非 SUPERSEDED/FAILED）；不再出现在 pending-commands |

### B 组：appliedStatus 与证据比对
| ID | 场景 | 预期 |
|---|---|---|
| B-01 | ACKED + 仅 `appliedPolicyVersion` 相等 | `APPLIED`；`verifiedFields=[appliedPolicyVersion]`；`evidenceCoverage=1/3`；`verificationLevel=PARTIAL` |
| B-02 | `passwordMinLength` evidence=12、期望=10 | `APPLIED`（单向 ≥ 判定） |
| B-03 | `cameraDisabled` evidence=false、期望=true | `FAILED` + `VERIFY_MISMATCH` + `drift=true` |
| B-04 | `appWhitelist` 多一个应用 | `FAILED`/VERIFY_MISMATCH（集合相等，非子集） |
| B-05 | `minSecurityPatchLevel` evidence 晚于期望 | `APPLIED`（按日期比，非字符串） |
| B-06 | evidence 只有无关键（无可判定键） | 不产生 appliedStatus 变更，维持 PENDING |
| B-07 | 超阈值 T 仍无证据 | `UNVERIFIED`（非 FAILED）；失败率分子分母均不含 |
| B-08 | UNVERIFIED 后补传证据（一致 / 不一致） | 重算 `APPLIED` 或 `FAILED+VERIFY_MISMATCH`，记 `resolvedAt`/`resolvedByReceiptId` |
| B-09 | 已有更新 ACKED 指令时旧行收到迟到证据 | 旧行冻结不改写 + `lateReceiptCount++`（不倒退） |
| B-10 | 设备回 FAILED + `errorCode=EXEC_TIMEOUT` | 落 FAILED（与 B-07 的 UNVERIFIED 互斥，两桶不重合） |
| B-11 | 重算之后对比导出快照与接口现值 | 导出文件保留旧值、接口返回新值，两者并存为预期（导出即快照，不回改） |
| B-12 | 期望键被证据全部覆盖（`evidenceCoverage==1`） | `verificationLevel=FULL`；报表 APPLIED 拆「全量验证 / 部分验证」两格 + `averageEvidenceCoverage` |

### C 组：STALE / effective-policy / drift
| ID | 场景 | 预期 |
|---|---|---|
| C-01 | ack `STALE` + `executedPolicyVersion=v3`（分组当前 v4） | 指令置 `SUPERSEDED`；effective-policy：`effectivePolicyVersion=v3`、`latestAssignedVersion=v4`、`versionLag=true`、`source=GROUP`；该状态取自 `commandId` 最大的一条；合规/生效不得报成 v4 |
| C-02 | `source` 取值域 | 只能 GROUP/DEVICE/NONE；`DEVICE_OVERRIDE` 不得出现（已删） |
| C-03 | 漂移后又被纠正 | `drift` 清 false + 记 `lastDriftedAt`/`driftResolvedAt`；「当前漂移」与「近 N 天曾漂移」两格不混 |
| C-04 | 同 (device, dedupe_key) 存在多条历史 ACKED 行 | effective-policy 取 `commandId` 最大的一条并回传该 `commandId`；被冻结旧行只在 `/api/devices/{id}/commands` 历史可见 |

### D 组：回执幂等与重放
| ID | 场景 | 预期 |
|---|---|---|
| D-01 | 同 `receiptId` 同内容重传 | 200 + 首次结果；不新增行、不重复改状态 |
| D-02 | 同 `receiptId` 但内容不同 | 409 `RECEIPT_CONFLICT` + anomaly 计数 + 审计 `ACCESS_DENIED`（result=FAIL，detail 脱敏） |
| D-03 | receiptId 前缀 commandId ≠ 路径 commandId | 400 `RECEIPT_COMMAND_MISMATCH` |
| D-04 | receiptId 非法格式（非 `{commandId}:{seq}`）/ 跨命令同序号 | 非法格式 400 不落库；`cmdA:1` 与 `cmdB:1` 互不干扰 |

### E 组：审计哈希链与留痕覆盖度
| ID | 场景 | 预期 |
|---|---|---|
| E-01 | 并发 20 个写请求 | `seq` 连续、无重号无空洞；integrity `valid=true`、`checkedCount=20` |
| E-02 | 篡改任一条 `detail` 后校验 | `valid=false` 且 `brokenAtSeq` 指向该条 |
| E-03 | `fromSeq=1` 校验 | `anchorPrevHash` = 64 个 `0`；首条 `prevHash` 同值 |
| E-04 | 导出文件独立复算 `recordHash` | 按 `v1\|seq\|prevHash\|canonicalJson(payload)` 可复算；中文不转义、null 保留、键按码点排序、`createdAt` 毫秒截断 |
| E-05 | 导出/校验期间并发写入 | 区间内已有记录哈希不变；`integrity` 不因新增记录变 false |
| E-06 | 对审计发 PUT/DELETE（含 SUPER_ADMIN） | 405/404，记录未变；append-only 不可绕过 |
| E-07 | 留痕覆盖度 | 1 次写请求 = 1 条审计；只读查询 0 条；export/integrity 各 1 条 |

### F 组：403、actor 归属与账号安全
| ID | 场景 | 预期 |
|---|---|---|
| F-01 | 普通管理员删管理员 | 403 + `ACCESS_DENIED`，detail 仅「资源 + 缺失权限点」 |
| F-02 | 403/登录失败 detail | 不含口令、token、完整 `serial`（正则断言，命中即失败） |
| F-03 | 未认证请求被拒 | `actor=null`、`actorType=ANONYMOUS`、`actorRole=null`；ip/requestId 齐全 |
| F-04 | 尝试用户名含注入字符（超长/%/换行） | 仅落 `detail.attemptedUsername`；`actor` 列始终 null，按 actor 检索不被污染 |
| F-05 | 设备侧注册 / 凭证被拒 | `actor="device:{deviceUid}"`、`actorType=DEVICE` |
| F-06 | 定时任务（UNVERIFIED 判定、EXPIRED 扫描、归档） | `actor="system"`、`actorType=SYSTEM` |
| F-07 | 连续错口令达阈值（默认 5 次）、锁定期内再试、到期与 `ADMIN_UNLOCK` | 阈值那次写 `AUTH_LOGIN_LOCKED`；锁定期内**先查锁定再验口令**，口令正确也 401 + `code=1002`，文案与「用户名或密码错误」逐字节一致；锁定期内不重复写 LOCKED，改写 `AUTH_LOGIN_FAILED` + `detail.lockActive=true`；到期（默认 15min）或 `ADMIN_UNLOCK` 后可登录 |
| F-08 | 不存在用户名 vs 已存在用户名的失败登录 | 均执行一次 dummy BCrypt（**用真实 BCrypt，测试中不得 mock**）；响应耗时量级一致（无计时侧信道）、文案一致、不泄露账号是否存在 |

### G 组：SPL 三态判定
| ID | 场景 | 预期 |
|---|---|---|
| G-01 | 基线 `2026-11-05`，上报 `2026-11-5` / `2026-9-01` | 按日期解析比较（非字典序） |
| G-02 | 非法格式（空串 / `2026-13-01` / `abc`） | `compliance=UNKNOWN`，不崩、不判 UP_TO_DATE + 计异常 |
| G-03 | SPL 早于基线 | `OUTDATED` + `missingCves[]` 非空且含 `severity` |
| G-04 | 超 TTL 未心跳 | `UNKNOWN`；合规率分母恒为 `UP_TO_DATE+OUTDATED` |
| G-05 | SPL 为未来日期 / 早于机型出厂 | `UNKNOWN` + 告警，绝不判 UP_TO_DATE |
| G-06 | `androidVersion="14"` 与 `sdkInt=33` 矛盾 | 以 `sdkInt` 为准（已定 D-13） |

## 4. 契约定稿对照（原 D-1~D-13 已回应；本轮只记录，不改设计/不改代码）

**已定稿**：D-1 → `dedupe_key` + `active_key` 双列，唯一索引 `(device_id, active_key)`，禁止 `policy_id` 参与唯一约束；D-2 → errorCode `TIMEOUT` 改名 `EXEC_TIMEOUT`，UNVERIFIED 独立成桶、不进失败率分子分母；D-3 → `appliedStatus` 为可重算派生状态 + `resolvedAt`/`resolvedByReceiptId` + 不倒退（旧行冻结、`lateReceiptCount++`）；D-4 → `active_key` 保留至 appliedStatus 终态，复验期走幂等分支；D-5 → 指令六态 `PENDING/ACKED/FAILED/EXPIRED/SUPERSEDED/CANCELED`，STALE 落 `SUPERSEDED`、`EXPIRED` 专属"无人拉取"；D-6 → `verifyEvidence` 逐字段判定表（相等 / ≥ / 日期≥ / 集合相等）+ `verifiedFields[]`/`evidenceCoverage`；D-7 → `source` 只表绑定来源、删 `DEVICE_OVERRIDE`、加 `versionLag`/`effectivePolicyVersion`/`latestAssignedVersion`；D-8 → drift 当前态 + `firstDriftedAt`/`lastDriftedAt`/`driftResolvedAt` 双指标；D-9 → 链头行锁 + 创世 64 个 `0` + `v1|seq|prevHash|canonicalJson` + 键码点排序/null 保留/毫秒截断；D-10 → `actorType: ADMIN|DEVICE|SYSTEM|ANONYMOUS`，attemptedUsername 只进 detail；D-11 → action 最终 42 条（删 3 增 3）；D-12 → 409 `RECEIPT_CONFLICT` / 400 `RECEIPT_COMMAND_MISMATCH`；D-13 → 以 `sdkInt` 为准。

**U-1~U-4 已定稿（断言已回填）**：U-1 → `active_key` 置 NULL 改为穷举式（仅以下情形：retryExhausted=true / EXPIRED / SUPERSEDED / CANCELED / ACKED 且 appliedStatus ∈ {APPLIED, UNVERIFIED}），可重试 FAILED 不释放、判定与处置同事务；U-2 → 强制「先查锁定再验口令」，锁定期内一律 401 + `code=1002`、文案与口令错逐字节一致（不泄露锁定状态与账号是否存在），锁定期内不重复写 `AUTH_LOGIN_LOCKED`，到期（默认 15min）或 `ADMIN_UNLOCK` 解除；U-3 → effective-policy 取 `(device_id, dedupe_key, commandType)` 下 `commandId` 最大一条并回传该 commandId；U-4 → `attemptCount` = 已失败次数，仅可重试 FAILED 时 +1、拉取不消耗配额（另设 `pullCount` 纯诊断）。

**两条非阻塞建议已采纳**：① 不新增 appliedStatus 枚举，加派生字段 `verificationLevel: FULL | PARTIAL`（FULL ⇔ evidenceCoverage==1），报表 APPLIED 拆两格 + `averageEvidenceCoverage`；② 幂等分流表：`APPLY_POLICY` 同 (device, policyId, policyVersion) 活跃 → 200 + `deduplicatedCount:1` + `existingCommandIds[]`，非策略同 (device, commandType) 活跃 → 409 + `details.existingCommandId`。

**对外提示**：**已定（主理人）：本文件保持内部版、不进对外投递包**；对外白话版待投递阶段另出（届时删本节、字段名改白话、150 行内）。故 `dedupe_key`/`active_key`/`recordHash` 等内部名可保留在本文内。

## 5. 门禁与度量口径（提议，数值需甲方确认）

- 冒烟集 24 条 100% 通过才可发布；阻断不看覆盖率，看 S 组全绿。
- 行覆盖率 ≥ 70%；补丁合规判定、审计哈希链、RBAC 判定分支覆盖 ≥ 85%；detekt/ktlint/Android Lint 零 error。
- 合规率 = `UP_TO_DATE / (UP_TO_DATE + OUTDATED)`，UNKNOWN 不进分子分母。
- 生效失败率 = `FAILED / (APPLIED + FAILED)`；UNVERIFIED 单列（不进分子分母）、PENDING 单列。
- 指标加两格：当前漂移设备数（`drift=true`）、近 N 天曾漂移（`lastDriftedAt` 在窗口内）。
- APPLIED 拆「全量验证（FULL）/ 部分验证（PARTIAL）」两格 + `averageEvidenceCoverage`；`pullCount` 仅诊断、不进任何指标。
