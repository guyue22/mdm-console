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
