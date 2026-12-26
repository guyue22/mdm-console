# MDM 管理台 · 内部接口口径决议（api-decisions）

> **内部文件，不对外投递、不写进投标材料。** 用途：Phase 1 契约（`api-contract.md`）暂停期间，把已与 QA 逐条对齐并冻结的字段 / 枚举 / 算法口径落盘，重启契约时逐条抄入。
> 状态：A–I 九条与 QA 二次审查的 12 条均已冻结；契约恢复时不再重新讨论，只做落地。
> 通用约定：JSON 全部 camelCase；时间统一 UTC ISO-8601（`yyyy-MM-dd'T'HH:mm:ss.SSS'Z'`，毫秒截断）；日期型字段（如 SPL）用 `YYYY-MM-DD` 字符串但**服务端按日期解析比较**；响应 `ApiResponse<T>` = `{code, message, data}`，分页 `{items, total, page, size}`。

## 1. 三套鉴权（不变）
- 管理员：`Authorization: Bearer <JWT>`（角色 `SUPER_ADMIN | OPERATOR | AUDITOR`）。
- 设备注册：`X-Enrollment-Token`（一次性/限次、有 `expiresAt`、绑定 `targetGroupId`、可吊销、按 IP+token 限流）。
- 设备后续接口：`X-Device-Token`，**服务端强制 token→deviceUid 绑定**，路径里的 `deviceUid` 必须等于 token 所属设备，否则 403 且写审计。
- **U-2 登录锁定口径**：连续失败达阈值（默认 5 次）即锁 `lockDuration`（默认 15 分钟，可配）并写 `AUTH_LOGIN_LOCKED`。**锁定期内一切登录请求一律拒绝**，且响应与「口令错误」逐字节一致（`code=1002` + 统一文案「用户名或密码错误」），**不得泄露锁定状态或账号是否存在**；该次尝试仍写 `AUTH_LOGIN_FAILED`（`detail.lockActive=true`）。强制先查锁定状态再验口令，不得反过来。用户不存在时仍执行一次 dummy BCrypt 校验，消除计时侧信道。锁定解除只有两条路：`lockUntil` 到期自动解除、或管理员 `ADMIN_UNLOCK`。按 IP 另做限流防撞库。

## 2. 设备上报与在线状态
- 注册/心跳共用字段：`deviceUid`、`deviceName`、`model`、`manufacturer`、`androidVersion`、`sdkInt`、`securityPatchLevel`、`romName`、`romVersion`、`clientVersion`、`serial`（可空、可重复、**不参与唯一约束**）。
- 心跳另带：`batteryLevel`（0..100 整数或 `null`；越界不拒整条心跳，按 `null` 落库并 `telemetryAnomalyCount++`）、`reportedAt`（设备时钟，仅参考）、可选 `goingOffline: true`。
- **`online` 不接受请求写入**，只在响应侧给 `onlineStatus: ONLINE | OFFLINE`：`ONLINE` 当且仅当 `now - lastSeenAt <= heartbeatTtl` 且 `offlineAt IS NULL`。任意不带 `goingOffline` 的心跳清空 `offlineAt` 并恢复 ONLINE；`goingOffline` 重复上报幂等（保留首次 `offlineAt`），该次心跳仍更新 `lastSeenAt`。
- 心跳响应回 `serverTime` + `pendingCommandCount`（与管理台"待执行指令数"同一份计算，不得两处各算）。心跳**不写审计**。

## 3. 设备注册与 deviceUid
- `deviceUid` 由**服务端签发 UUID**，全局唯一，设备须存进自身持久化存储；重装/恢复出厂后凭同一 `deviceUid` 携带有效 enrollment token 重新注册 = 同一设备重新纳管（`RETIRED → ACTIVE`，`reactivatedCount++`，写 `DEVICE_REACTIVATE`）。
- `serial` / `androidId` 不用于匹配，避免模拟器撞号导致注册失败。

## 4. 指令（command）模型
- 状态机**六态**：`PENDING`（待拉取）｜`ACKED`（设备回执成功，≠已生效）｜`FAILED`（设备回执失败，或重试耗尽）｜`EXPIRED`（到 `expiresAt` 仍未被拉取/未执行）｜`SUPERSEDED`（设备回 STALE，已应用更新版本 → 本条作废，**不代表设备状态回滚**）｜`CANCELED`（人工取消，仅 `PENDING` 可取消，否则 409 `INVALID_STATE_TRANSITION`）。
- 去重**双列**（禁止依赖 `policy_id` 参与唯一约束，因 NULL 不参与唯一性）：
  - `dedupe_key NOT NULL`：策略类 = `POLICY:{policyId}:{policyVersion}:{commandType}`；非策略类 = `CMD:{commandType}`。
  - `active_key NULL`：未终结时 = `dedupe_key`，终结置 `NULL`；唯一索引 `(device_id, active_key)`（两库唯一索引均允许多个 NULL）。
- `active_key` 置 NULL 时机（**仅以下情形，无其它出口**；不写条数，避免枚举数与清单不一致）：指令终态且不再重试 —— `FAILED`（`retryExhausted=true`）、`EXPIRED`、`SUPERSEDED`、`CANCELED`，或（ACKED 且 `appliedStatus ∈ {APPLIED, UNVERIFIED}`）。复验期（ACKED+PENDING）内保持活跃，重复 deploy 走幂等分支：不新建行，返回已有 `commandId`，响应标 `deduplicatedCount`。
- 非策略指令重复发起被唯一索引挡下 → 409 `COMMAND_ALREADY_ACTIVE` + `details.existingCommandId`。**两类命令的重复语义不同，见 §5.1 小表。**
- `expiresAt`（TTL）、`attemptCount`（= 已失败次数）、`maxAttempts`（默认 3，可配）。重试：设备回执 FAILED 且 `errorCode ∈ {NETWORK_ERROR, EXEC_TIMEOUT, ROM_BLOCKED}` 且 `attemptCount < maxAttempts` → **同一行**重置 PENDING 且 `attemptCount+1`；耗尽 → 终态 FAILED 保留末次 `errorCode` 并 `retryExhausted=true`。**服务端永不产生 FAILED 的另一来源；服务端等不到证据一律产出 `UNVERIFIED`。**
- **U-1 竞态封堵**：可重试 FAILED **不释放 `active_key`** —— 节点判定（可重试 / 耗尽）与 `active_key` 处置在同一事务内完成，不存在"先置 NULL 再回 PENDING"的窗口；否则 WIPE 重发的口子会从重试路径复活。
- **U-4 配额口径**：`attemptCount` 只在可重试失败时 +1，**被设备拉取不消耗配额**；另设 `pullCount`（诊断用，不参与任何判定）。`pending-commands` 里的 `attemptCount` 与 §5 一致 = 已失败次数。

## 5. 回执（ack）与幂等
- 路径 `POST /api/devices/{deviceUid}/commands/{commandId}/ack`。body：`receiptId`（必填，格式 **`{commandId}:{seq}`**，seq 为该设备对该指令的单调序号）｜`status: ACKED|FAILED|STALE`（必填）｜`errorCode`（FAILED 必填，`NETWORK_ERROR|PERMISSION_DENIED|ROM_BLOCKED|UNSUPPORTED_VERSION|POLICY_CONFLICT|EXEC_TIMEOUT|VERIFY_MISMATCH|UNKNOWN`，**无 `TIMEOUT`**）｜`message`｜`executedPolicyVersion`（仅 `commandType=APPLY_POLICY` 且 status ∈ {ACKED, STALE} 时必填）｜`verifyEvidence`｜`reportedAt`（必填）。
- **ack 不接受 `policyId`/`policyVersion`/`commandType`**：服务端以指令行为准（服务器权威），收到即忽略。设备判 STALE 的依据来自 `pending-commands` 返回的 `policyVersion`（响应 `{items, serverTime}`，item 含 `commandId, commandType, policyId, policyVersion, payload, issuedAt, expiresAt, attemptCount`）。
- 幂等：同 `receiptId` 且 `(status, errorCode, executedPolicyVersion, verifyEvidence)` 语义一致 → 200 + 返回首次结果，不新增行。同 `receiptId` 内容不同 → 409 `RECEIPT_CONFLICT`；`receiptId` 前缀 `commandId` 与路径不符 → 400 `RECEIPT_COMMAND_MISMATCH`；两者均记 anomaly 计数 + 写审计。
- `STALE`：指令置 `SUPERSEDED`，同时把 `executedPolicyVersion` 写入设备生效态（设备实际在跑的版本，不能被吃掉）。终态 `EXPIRED`/`SUPERSEDED` 语义统一为「本条指令作废，设备现状以最后一次 ACKED/STALE 带来的版本为准」。

### 5.1 重复发起的行为（按 commandType 分流，两类风格并存，调用方按此表实现）
| 类型 | 场景 | 响应 |
|---|---|---|
| 策略类 `APPLY_POLICY` | 同 `(device, policyId, policyVersion)` 仍有活跃指令 | **200**，`deduplicatedCount:1` + `existingCommandIds:[...]`（幂等，不新建行） |
| 非策略类 `LOCK_DEVICE`/`REBOOT`/`WIPE`/`SYNC_PATCH_STATUS` | 同 `(device, commandType)` 仍有活跃指令 | **409** + `COMMAND_ALREADY_ACTIVE` + `details.existingCommandId` |

## 6. 生效状态（appliedStatus）与复验
- `appliedStatus: PENDING | APPLIED | FAILED | UNVERIFIED`，仅策略类指令有；非策略指令为 `null`。**禁止 ACKED 自动置 APPLIED。**
- `APPLIED` = 证据可判定且全部满足；`FAILED` = 回执失败或证据不符（`VERIFY_MISMATCH`，同时 `drift=true`）；`UNVERIFIED` = ACKED 但超过阈值 T（默认 24h，可配）仍无可判定证据；其余 `PENDING`。
- **`appliedStatus` 是可重算的派生状态**（与审计 append-only 严格区分）：`UNVERIFIED` 可被迟到回执改写为 `APPLIED/FAILED`，记 `resolvedAt` / `resolvedByReceiptId`；但若同 `(device, dedupe_key)` 已有更新的 ACKED 指令则旧行冻结，迟到回执只 `lateReceiptCount++`；已导出的报表与审计不回改（导出即快照）。
- `verifyEvidence`：键名与 policy 目标态字段同名同类型，逐字段判定 —— `appliedPolicyVersion` 相等（≠ → FAILED/VERIFY_MISMATCH）｜`passwordMinLength` **evidence ≥ 期望**｜`minSecurityPatchLevel` **日期(evidence) ≥ 日期(期望)**｜`appWhitelist` **集合相等（忽略顺序）**｜`passwordRequireComplex`/`cameraDisabled`/`encryptionRequired`/`allowUnknownSources` 相等。缺键不判错、多余键忽略，但**至少需有一个可判定键**否则视为未提供证据。记录 `verifiedFields[]` 与 `evidenceCoverage`。例：policy v3 `{passwordMinLength:8, cameraDisabled:true, encryptionRequired:true}`，evidence `{appliedPolicyVersion:3, passwordMinLength:8, cameraDisabled:true, encryptionRequired:true}` → APPLIED；`cameraDisabled:false` → FAILED+VERIFY_MISMATCH+drift；仅 `{appliedPolicyVersion:3}` → APPLIED 且 coverage=0.33。
另加派生字段 `verificationLevel: FULL | PARTIAL`（`FULL` 当且仅当 `evidenceCoverage == 1`，不改 `appliedStatus` 四态）；报表把 APPLIED 拆成「全量验证 / 部分验证」两格并给 `averageEvidenceCoverage` 均值，避免宽松判据稀释"已验证生效"的说服力。
- `drift` = 设备**当前态**布尔（+`firstDriftedAt`、`lastDriftedAt`、`driftResolvedAt`）；报表两格分开：「当前漂移设备数」= `drift=true` 计数，「近 N 天曾漂移」= `lastDriftedAt` 在窗口内计数。

## 7. 生效策略解析（GET /api/devices/{id}/effective-policy）
- 返回值：`source: GROUP | DEVICE | NONE`（**仅表绑定来源**，`DEVICE_OVERRIDE` 已删除——不可达枚举不得存在）、`policyId`、`policyVersion`（策略当前版本）、`effectivePolicyVersion`（设备实际版本）、`latestAssignedVersion`、`versionLag: boolean`、`appliedStatus`、`drift`。
- 规则：`DEVICE 级 > GROUP 级`，同级按 `priority` 降序 → `updatedAt` 降序取第一条命中；不做字段级合并；一设备一分组（`device.group_id`）。
- **U-3 多行历史时取值口径**：按 `(device_id, dedupe_key, commandType)` 取 `commandId` **最大**的一条（自增主键即指令序）作为 `appliedStatus` / `verificationLevel` / `commandId` 的来源；被冻结的旧行（UNVERIFIED 且已重发）只在 `/api/devices/{id}/commands` 历史里可见。响应附 `commandId`，便于"这条状态来自哪条指令"可追溯。

## 8. 兼容矩阵与补丁合规
- 兼容矩阵行：`androidVersion × capability × (romName, romVersion 缺省 "*")`；字段 `supportStatus: SUPPORTED | LIMITED | UNSUPPORTED | OUT_OF_SCOPE`、`note`（非 SUPPORTED 必填）、`source: DOC | TESTED`、`verifiedAt`、`evidence`。
- 补丁合规：`compliance: UP_TO_DATE | OUTDATED | UNKNOWN`；附 `requiredPatchLevel`、`reportedPatchLevel`、`baselineBulletinId`、`missingCves[]`。SPL 非法/缺失 → `UNKNOWN`，**不计入合规分子与分母**；判定依赖设备自报，报表须注明。合规率分母固定为 `UP_TO_DATE + OUTDATED`。

## 9. 审计日志（append-only）
- 字段：`seq`（全局单调、无空洞）｜`prevHash`｜`recordHash`｜`actor`｜`actorType: ADMIN|DEVICE|SYSTEM|ANONYMOUS`｜`actorRole`｜`action`｜`targetType`｜`targetId`｜`detail`｜`httpMethod`｜`requestPath`｜`result: SUCCESS|FAIL`｜`ip`｜`userAgent`｜`requestId`｜`createdAt`。**无 update/delete 接口，SUPER_ADMIN 也没有。**
- `actor` 口径：未认证（登录失败/被锁/匿名 401·403）→ `actor=null, actorType=ANONYMOUS`，尝试的用户名只进 `detail.attemptedUsername`（不进 actor 列）；设备侧单方操作 → `actor="device:{deviceUid}", actorType=DEVICE`；定时任务 → `actor="system", actorType=SYSTEM`；管理员 → `actor=username, actorRole=角色名`。
- 计数口径：**一次写请求 = 一条审计**（action 取端点主语义，`detail` 放全部字段 diff）；导出/校验两条 GET 也各记一条；其余只读查询不留痕。设备 `heartbeat`/`ack`/`pull commands` 不入审计（只在指令表留痕）。
- 哈希链：`recordHash = SHA-256(ASCII("v1|" + seq + "|" + prevHash + "|" + canonicalJson(payload)))`，小写 hex；创世 `prevHash` = 64 个 `0`。`canonicalJson`：UTF-8；对象键按 Unicode 码点升序递归排序；无多余空白；null 值保留不省略；`detail` 内部同样递归排序；非 ASCII 不转义；`createdAt` 毫秒截断。
- `seq` 无空洞实现：单行链头表 `audit_chain_head(id=1, last_seq, last_hash)`，`SELECT ... FOR UPDATE` 串行写；取不到链头整个事务回滚（宁可 500 不跳号）。DB 行锁使多实例也不破链；**已知限制** = 审计写吞吐受单行锁串行化约束，量级上来改分段链（`seq_bucket`）。
- 校验 `GET /api/audit-logs/integrity?fromSeq=&toSeq=` → `{valid, checkedCount, brokenAtSeq, anchorPrevHash}`（闭区间，多读 `fromSeq-1` 作锚点）；导出按 seq 闭区间快照，期间新增记录 seq 更大不影响区间内 hash，无需加锁；导出记 `AUDIT_LOG_EXPORT`、校验记 `AUDIT_INTEGRITY_CHECK`。
- `detail` 脱敏：只存字段名 + 前后值，密码 / token / 完整序列号一律 `***`；403 留痕只写「尝试访问的资源 + 缺失权限点」。
- **`action` 枚举（42 条，`RESOURCE_VERB`，每条须有可达端点）**：
  - 认证 5：`AUTH_LOGIN_SUCCESS` `AUTH_LOGIN_FAILED` `AUTH_LOGIN_LOCKED` `AUTH_LOGOUT` `ACCESS_DENIED`
  - 管理员 9：`ADMIN_CREATE` `ADMIN_UPDATE` `ADMIN_DELETE` `ADMIN_ROLE_CHANGE` `ADMIN_PASSWORD_RESET` `ADMIN_PASSWORD_CHANGE`（自助改密 `PUT /api/auth/me/password`）`ADMIN_DISABLE` `ADMIN_ENABLE` `ADMIN_UNLOCK`
  - 设备 4：`DEVICE_REGISTER` `DEVICE_UPDATE` `DEVICE_RETIRE` `DEVICE_REACTIVATE`
  - 注册凭证 3：`ENROLLMENT_TOKEN_CREATE` `ENROLLMENT_TOKEN_REVOKE` `ENROLLMENT_REJECTED`
  - 分组 5：`GROUP_CREATE` `GROUP_UPDATE` `GROUP_DELETE` `GROUP_MEMBER_ADD` `GROUP_MEMBER_REMOVE`
  - 策略 8：`POLICY_CREATE` `POLICY_UPDATE` `POLICY_DELETE` `POLICY_ASSIGN` `POLICY_UNASSIGN` `POLICY_DEPLOY` `POLICY_ROLLBACK` `COMMAND_CANCEL`
  - 高危指令 3：`COMMAND_HIGH_RISK_REQUEST` `COMMAND_HIGH_RISK_APPROVE` `COMMAND_HIGH_RISK_CANCEL`
  - 补丁/合规 3：`PATCH_BASELINE_CREATE` `PATCH_BASELINE_UPDATE` `COMPLIANCE_EXPORT`
  - 审计 2：`AUDIT_LOG_EXPORT` `AUDIT_INTEGRITY_CHECK`
  - 已删除（无对应端点或语义重叠）：`DEVICE_GROUP_CHANGE`（并入 `DEVICE_UPDATE`，detail 带 groupId 前后值）、`DEVICE_METADATA_UPDATE`、`AUTH_TOKEN_REFRESH_FAILED`（无 refresh token 端点）。

## 10. 错误码补充（并入全局错误码表）
- 全局：`0` 成功｜`1001` 参数错误｜`1002` 未认证｜`1003` 无权限｜`1004` 资源不存在｜`1005` 冲突｜`1006` 业务规则失败。
- 新增业务码：`COMMAND_ALREADY_ACTIVE`(409)、`INVALID_STATE_TRANSITION`(409)、`RECEIPT_CONFLICT`(409)、`RECEIPT_COMMAND_MISMATCH`(400)。
- 设备端可重试判定：5xx / 超时可重试；4xx 一律不自动重试（除 `RECEIPT_CONFLICT` 属逻辑错误需修正数据）。

## 11. 待 demo 范围决策（未定，主理人暂未拍板）
1. **审计哈希链**（`seq` + `prevHash` + `recordHash` + 校验接口）：本地 SHA-256，成本低；建议最少做 seq+hash 落库，校验/导出接口可按剩余工期裁。
2. **`UNVERIFIED` 定时判定**：需一个 `@Scheduled` 扫 ACKED+PENDING 超 T 的行；无它则 demo 只演示 APPLIED/FAILED，四态不全。
3. **`goingOffline`**：心跳可选字段，实现极小；不做则在线状态只能靠 TTL 自然过期。
4. **兼容矩阵 ROM 维度**（`romName/romVersion` + `source/verifiedAt/evidence`）：只影响种子数据与表格列；不做则矩阵退化为「Android 版本 × 能力」。
- 以上 4 项均属「口径已冻结、实现可选」；恢复 Phase 1 时按主理人划定的 demo 范围实现，未选中的项在契约中仍保留字段与枚举（标注「demo 未实现」），避免后续返工。

## 12. 001 口径补充（P2-4 拍板，2026-12-26）
- mfa/verify 的 code 非 6 位数字 → 422/1001（请求校验），6 位但错误/过期 → 401/1002。
