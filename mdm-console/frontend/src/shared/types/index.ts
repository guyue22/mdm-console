/**
 * 与后端契约对应的类型定义（字段一律 camelCase，见 000 constitution §4.1）。
 * 时间字段统一为 UTC ISO-8601 字符串（如 2026-12-25T10:00:00Z）。
 */

/** 统一响应体：成功 code=0，失败 code ∈ 1001/1002/1003/1004/1005/1006/1007/5000 */
export interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

/** 参数校验失败（1001）时的字段明细；后端不回显原始输入值 */
export interface FieldError {
  field: string
  message: string
}

/** 分页结果 */
export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  size: number
}

/** 密码信封用途，必须与后端校验的 purpose 一致（见 spec §8.3） */
export type PasswordPurpose = "LOGIN" | "CREATE_ADMIN" | "RESET_PASSWORD" | "CHANGE_PASSWORD"

/** 密码信封明文结构（仅在内存中构造，加密后即丢弃） */
export interface CredentialEnvelope {
  purpose: PasswordPurpose
  password: string
  ts: number
  nonce: string
}

export interface PublicKeyResponse {
  keyId: string
  algorithm: string
  publicKey: string
}

/** 登录第一步的两种分支 */
export type LoginStep = "TOTP_REQUIRED" | "TOTP_SETUP"

export interface LoginResponse {
  step: LoginStep
  mfaToken: string
  expiresIn: number
  /** 仅 step=TOTP_SETUP 返回，用于生成二维码 */
  otpauthUri?: string
  /** 仅 step=TOTP_SETUP 返回，用于手动录入 */
  secret?: string
}

export interface MfaVerifyResponse {
  accessToken: string
  tokenType: string
  expiresIn: number
  user: UserInfo
}

/** 账号角色摘要（不含权限明细） */
export interface RoleBrief {
  id: number
  name: string
  isAdmin: boolean
  isDefault: boolean
}

export interface UserInfo {
  id: number
  username: string
  displayName: string
  role: RoleBrief
  totpBound: boolean
  lastLoginAt: string | null
}

export interface MeResponse {
  user: UserInfo
  permissions: string[]
}

/** 接口权限项：key = "METHOD 路径模板" */
export interface PermissionInterface {
  key: string
  method: string
  path: string
  description: string
}

export interface PermissionGroup {
  module: string
  interfaces: PermissionInterface[]
}

export interface RoleItem {
  id: number
  name: string
  description: string | null
  isBuiltin: boolean
  isAdmin: boolean
  isDefault: boolean
  permissions: string[]
  memberCount: number
  createdAt: string
  updatedAt: string
}

export interface RoleCreatePayload {
  name: string
  description: string
  permissions: string[]
}

export interface RoleUpdatePayload {
  name: string
  description: string
  permissions: string[]
}

export type AdminStatus = "ACTIVE" | "DISABLED"

export interface AdminItem {
  id: number
  username: string
  displayName: string
  role: RoleBrief
  status: AdminStatus
  isLocked: boolean
  lockedUntil: string | null
  totpBound: boolean
  lastLoginAt: string | null
  createdAt: string
}

export interface AdminListParams {
  page: number
  size: number
  keyword?: string
}

export interface CreateAdminPayload {
  username: string
  displayName: string
  /** CREATE_ADMIN 信封密文，绝不出现明文 password 字段 */
  passwordCipher: string
  roleId?: number
}

export interface UpdateAdminPayload {
  displayName: string
}

export interface BindRolePayload {
  roleId: number
}

export interface ResetPasswordPayload {
  /** RESET_PASSWORD 信封密文 */
  newPasswordCipher: string
}

export interface ChangePasswordPayload {
  /** CHANGE_PASSWORD 信封密文（旧密码） */
  currentPasswordCipher: string
  /** CHANGE_PASSWORD 信封密文（新密码），与前者 nonce 不同 */
  newPasswordCipher: string
}

// ---------------------------------------------------------------------------
// 002 设备注册与分组（camelCase 与后端契约一致，不含任何令牌明文/哈希字段）
// ---------------------------------------------------------------------------

export type DeviceStatus = "ACTIVE" | "DISABLED" | "RETIRED"

export type EnrollmentTokenStatus = "ACTIVE" | "EXHAUSTED" | "EXPIRED" | "REVOKED"

export interface DeviceItem {
  id: number
  deviceId: string
  serial: string | null
  brand: string | null
  model: string | null
  androidVersion: string | null
  apiLevel: number | null
  rom: string | null
  securityPatchLevel: string | null
  status: DeviceStatus
  department: string | null
  owner: string | null
  location: string | null
  assetNo: string | null
  registeredAt: string
  lastSeenAt: string | null
  /** 在线状态（003）：服务端按 lastSeenAt 与心跳 TTL 纯派生，每项响应必带 */
  online: boolean
  createdAt: string
  updatedAt: string
}

export interface DeviceListParams {
  page: number
  size: number
  keyword?: string
  groupId?: number
  status?: DeviceStatus
  /** 003：不传 = 全部；true 仅在线；false 仅离线（含从未心跳） */
  online?: boolean
}

/** PATCH /api/devices/{id}：归属/资产字段与设备基础信息 */
export interface UpdateDevicePayload {
  serial?: string | null
  brand?: string | null
  model?: string | null
  department?: string | null
  owner?: string | null
  location?: string | null
  assetNo?: string | null
}

export interface DeviceGroupItem {
  id: number
  name: string
  description: string | null
  /** 预留动态规则 JSON，本轮只存不解释 */
  ruleJson: string | null
  memberCount: number
  createdBy: number
  createdAt: string
  updatedAt: string
}

export interface DeviceGroupPayload {
  name: string
  description?: string | null
  ruleJson?: string | null
}

export interface GroupMembersPayload {
  deviceIds: number[]
}

export interface EnrollmentTokenItem {
  id: number
  name: string
  /** 派生状态：REVOKED > EXHAUSTED > EXPIRED > ACTIVE */
  status: EnrollmentTokenStatus
  expiresAt: string
  maxUses: number
  usedCount: number
  revokedAt: string | null
  /** 预绑分组 ID（列表响应绝不含明文注册令牌或哈希） */
  groupIds: number[]
  createdBy: number
  createdAt: string
}

export interface CreateEnrollmentTokenPayload {
  name: string
  expiresInMinutes: number
  maxUses: number
  groupIds?: number[]
}

/** 仅创建响应一次性返回明文 token；其余字段按后端返回可选 */
export interface EnrollmentTokenCreateResult extends Partial<EnrollmentTokenItem> {
  token: string
}

export interface SimulateRegisterPayload {
  deviceId?: string
  brand?: string
  model?: string
  androidVersion?: string
  apiLevel?: number
  rom?: string
  securityPatchLevel?: string
}

/** 注册/模拟注册响应：deviceToken 仅此一次 */
export interface DeviceRegistrationResult {
  deviceId: string
  deviceToken: string
  groupIds: number[]
  status: DeviceStatus
  registeredAt: string
}

// ---------------------------------------------------------------------------
// 003 设备心跳与在线状态（管理端模拟心跳响应与真实心跳同构，不含任何令牌/哈希）
// ---------------------------------------------------------------------------

export interface HeartbeatResult {
  /** 本次心跳的服务端时间（UTC ISO ...Z） */
  serverTime: string
  /** 建议的下次心跳间隔（秒） */
  nextHeartbeatSeconds: number
  /** 写入后的 lastSeenAt（UTC ISO ...Z） */
  lastSeenAt: string
  /** 本次心跳是否发生元数据变更（变更才写 DEVICE_METADATA_CHANGED 审计） */
  metadataChanged: boolean
}

/** 模拟心跳可选元数据；全部可选，空对象等价于仅刷新 lastSeenAt */
export interface SimulateHeartbeatPayload {
  androidVersion?: string
  apiLevel?: number
  rom?: string
  securityPatchLevel?: string
}

// ---------------------------------------------------------------------------
// 004 策略管理与冲突检测（camelCase 与后端契约一致；body 只含白名单字段）
// ---------------------------------------------------------------------------

export type PolicyStatus = "DRAFT" | "ACTIVE" | "DISABLED"

/** 字段类型：bool（开关）/ int（整数，带范围约束） */
export type PolicyFieldType = "bool" | "int"

/** 字段取值：布尔或整数（严格类型由后端校验，前端不做类型转换） */
export type PolicyFieldValue = boolean | number

/** 策略体：字段 key → 取值；只包含用户已设置的字段 */
export type PolicyBody = Record<string, PolicyFieldValue>

/** 字段范围约束（int 字段带 min/max，unit 仅用于提示文案） */
export interface PolicyFieldConstraints {
  min?: number
  max?: number
  unit?: string
}

export interface PolicyFieldMeta {
  key: string
  label: string
  type: PolicyFieldType
  minApiLevel: number
  /** 同优先级冲突裁定用的严格方向标识（前端仅展示，不参与裁定计算） */
  strictness: string
  constraints?: PolicyFieldConstraints | null
}

export interface PolicyFieldListResult {
  items: PolicyFieldMeta[]
}

export interface PolicyListItem {
  id: number
  name: string
  description: string | null
  priority: number
  status: PolicyStatus
  version: number
  fieldCount: number
  assignmentCount: number
  updatedAt: string
}

export type PolicyAssignmentTargetType = "GROUP" | "DEVICE"

export interface PolicyAssignmentItem {
  id: number
  targetType: PolicyAssignmentTargetType
  targetId: number
  /** 分组名或 deviceId（由后端解析） */
  targetName: string
}

/** 字段兼容提示（B4）：受影响设备的 apiLevel < 字段 minApiLevel */
export interface PolicyFieldWarning {
  field: string
  minApiLevel: number
  affectedDeviceCount: number
  sampleDevices: string[]
}

export interface PolicyDetail {
  id: number
  name: string
  description: string | null
  priority: number
  status: PolicyStatus
  version: number
  body: PolicyBody
  assignments: PolicyAssignmentItem[]
  fieldWarnings: PolicyFieldWarning[]
  conflictCount: number
  createdByUsername: string | null
  createdAt: string
  updatedAt: string
}

export interface PolicyVersionItem {
  version: number
  name: string
  description: string | null
  priority: number
  body: PolicyBody
  createdByUsername: string
  createdAt: string
}

export interface PolicyVersionListResult {
  items: PolicyVersionItem[]
}

export interface PolicyListParams {
  page: number
  size: number
  keyword?: string
  status?: PolicyStatus
}

export interface PolicyCreatePayload {
  name: string
  description?: string | null
  priority?: number
  body: PolicyBody
}

/** PUT /api/policies/{id}：支持部分字段更新 */
export interface PolicyUpdatePayload {
  name?: string
  description?: string | null
  priority?: number
  body?: PolicyBody
}

export interface PolicyAssignmentPayload {
  targetType: PolicyAssignmentTargetType
  targetIds: number[]
}

/** 冲突项中的一路取值（策略 + 优先级 + 该字段取值） */
export interface ConflictValue {
  policyId: number
  policyName: string
  priority: number
  value: PolicyFieldValue
}

export interface ConflictItem {
  field: string
  /** 按 priority 降序、同 priority 按严格度降序 */
  values: ConflictValue[]
  /** 裁定预览：优先级最高（并列取更严格值）的策略 id；最终生效值归 005 */
  preferredPolicyId: number
  affectedDeviceCount: number
  /** deviceId 列表，最多 50 条；超出时 devicesTruncated=true */
  affectedDevices: string[]
  devicesTruncated: boolean
}

export interface PolicyConflictParams {
  policyId?: number
}

export interface PolicyConflictResult {
  items: ConflictItem[]
  total: number
}
