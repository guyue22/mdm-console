/**
 * HTTP 请求层：axios 实例 + 统一解包 + ApiError（携带业务 code）。
 * 见 000 constitution §4.1 统一响应、dev standards §4.4。
 */
import axios, { type AxiosError, type AxiosInstance, type AxiosRequestConfig } from "axios"
import type { ApiResponse } from "@/shared/types"

/** localStorage 中 access token 的 key（只存 token，其它凭证一律不落 storage） */
export const TOKEN_STORAGE_KEY = "mdm_token"

/** 未认证 / 凭证无效（401） */
export const UNAUTHORIZED_CODE = 1002

/** 不需要「401 跳登录」的端点：登录、MFA 验证、公钥（均为公开端点） */
const AUTH_ENDPOINT_WHITELIST = ["/auth/login", "/auth/mfa/verify", "/auth/public-key"]

const LOGIN_PATH = "/login"
const NETWORK_ERROR_MESSAGE = "网络异常，请检查后端服务是否已启动"
const TIMEOUT_ERROR_MESSAGE = "请求超时，请稍后重试"
const UNKNOWN_ERROR_MESSAGE = "请求失败，请稍后重试"

/** 业务错误：code 与后端错误码一一对应；本地校验/网络类错误 code 为 -1 */
export class ApiError extends Error {
  readonly code: number

  constructor(code: number, message: string) {
    super(message)
    this.name = "ApiError"
    this.code = code
  }
}

/** 统一把未知异常转成可展示文案（不回显任何用户输入） */
export function toErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  if (error instanceof Error && error.message) {
    return error.message
  }
  return UNKNOWN_ERROR_MESSAGE
}

const instance: AxiosInstance = axios.create({
  baseURL: "/api",
  timeout: 15000,
  headers: { "Content-Type": "application/json" },
})

instance.interceptors.request.use((config) => {
  // token 直接读 localStorage，避免 http ↔ store 的循环依赖（store 写入同一 key）
  const token = localStorage.getItem(TOKEN_STORAGE_KEY)
  if (token) {
    config.headers.set("Authorization", `Bearer ${token}`)
  }
  return config
})

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error
  }
  if (axios.isAxiosError(error)) {
    const axiosError = error as AxiosError<ApiResponse<unknown>>
    const payload = axiosError.response?.data
    if (payload && typeof payload.code === "number" && payload.code !== 0) {
      return new ApiError(payload.code, payload.message || UNKNOWN_ERROR_MESSAGE)
    }
    const status = axiosError.response?.status
    if (status === 401) {
      return new ApiError(UNAUTHORIZED_CODE, "未认证或凭证无效")
    }
    if (status !== undefined) {
      return new ApiError(-1, `请求失败（HTTP ${status}）`)
    }
    if (axiosError.code === "ECONNABORTED") {
      return new ApiError(-1, TIMEOUT_ERROR_MESSAGE)
    }
    return new ApiError(-1, NETWORK_ERROR_MESSAGE)
  }
  if (error instanceof Error && error.message) {
    return new ApiError(-1, error.message)
  }
  return new ApiError(-1, UNKNOWN_ERROR_MESSAGE)
}

function isWhitelisted(url: string | undefined): boolean {
  if (!url) {
    return false
  }
  return AUTH_ENDPOINT_WHITELIST.some((path) => url.endsWith(path))
}

let redirecting = false

/** 401（1002）统一处理：清登录态并跳 /login（当前已在 /login 或白名单端点则跳过） */
async function handleUnauthorized(error: ApiError, url: string | undefined): Promise<void> {
  if (error.code !== UNAUTHORIZED_CODE || isWhitelisted(url)) {
    return
  }
  if (typeof window !== "undefined" && window.location.pathname === LOGIN_PATH) {
    return
  }
  if (redirecting) {
    return
  }
  redirecting = true
  try {
    // 动态导入避免 http → store → api → http 的循环依赖
    const [{ useAuthStore }, { default: router }] = await Promise.all([
      import("@/stores/auth"),
      import("@/router"),
    ])
    useAuthStore().logout()
    const currentPath = router.currentRoute.value.fullPath
    await router.replace({
      path: LOGIN_PATH,
      query: currentPath && currentPath !== "/" ? { redirect: currentPath } : {},
    })
  } finally {
    redirecting = false
  }
}

/**
 * 统一请求入口：解包 `{code,message,data}`，成功返回 data；失败抛 ApiError。
 */
export async function request<T>(config: AxiosRequestConfig): Promise<T> {
  let payload: ApiResponse<T>
  try {
    const response = await instance.request<ApiResponse<T>>(config)
    payload = response.data
  } catch (error) {
    const apiError = toApiError(error)
    await handleUnauthorized(apiError, config.url)
    throw apiError
  }
  if (!payload || typeof payload.code !== "number") {
    throw new ApiError(-1, "响应格式异常，请稍后重试")
  }
  if (payload.code !== 0) {
    const apiError = new ApiError(payload.code, payload.message || UNKNOWN_ERROR_MESSAGE)
    await handleUnauthorized(apiError, config.url)
    throw apiError
  }
  return payload.data
}
