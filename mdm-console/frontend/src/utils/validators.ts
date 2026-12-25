/**
 * 表单校验规则（与后端规则保持一致，仅做即时提示；最终以后端 422/1001 为准）。
 * 见 001 spec §6 业务规则：用户名 3–32 位字母开头可含字母数字 _ . -；密码 8–64 位含字母数字。
 */

export const USERNAME_MIN_LENGTH = 3
export const USERNAME_MAX_LENGTH = 32
export const PASSWORD_MIN_LENGTH = 8
export const PASSWORD_MAX_LENGTH = 64
export const DISPLAY_NAME_MAX_LENGTH = 50
export const ROLE_NAME_MAX_LENGTH = 30
export const ROLE_DESCRIPTION_MAX_LENGTH = 200

/** 字母开头，可含字母、数字、下划线、点、连字符，长度 3–32 */
export const USERNAME_PATTERN = /^[A-Za-z][A-Za-z0-9_.-]{2,31}$/

/** 至少一个字母 + 至少一个数字，长度 8–64 */
export const PASSWORD_PATTERN = /^(?=.*[A-Za-z])(?=.*\d).{8,64}$/

export type ValidatorCallback = (error?: string | Error) => void

/** el-form 自定义校验：密码强度 */
export function validatePasswordRule(
  _rule: unknown,
  value: string,
  callback: ValidatorCallback,
): void {
  if (!value) {
    callback(new Error("请输入密码"))
    return
  }
  if (value.length < PASSWORD_MIN_LENGTH || value.length > PASSWORD_MAX_LENGTH) {
    callback(new Error(`密码长度需为 ${PASSWORD_MIN_LENGTH}–${PASSWORD_MAX_LENGTH} 位`))
    return
  }
  if (!PASSWORD_PATTERN.test(value)) {
    callback(new Error("密码需同时包含字母与数字"))
    return
  }
  callback()
}

/** el-form 自定义校验：用户名格式 */
export function validateUsernameRule(
  _rule: unknown,
  value: string,
  callback: ValidatorCallback,
): void {
  if (!value) {
    callback(new Error("请输入用户名"))
    return
  }
  if (!USERNAME_PATTERN.test(value)) {
    callback(
      new Error(
        `用户名需 ${USERNAME_MIN_LENGTH}–${USERNAME_MAX_LENGTH} 位，字母开头，可含字母、数字、_ . -`,
      ),
    )
    return
  }
  callback()
}
