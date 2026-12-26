/**
 * 认证相关接口（见 001 spec §8.1）。
 * 只做「请求 → 解包返回类型」，不写页面状态；请求体绝不出现明文 password 字段。
 */
import { request } from "@/shared/http"
import type {
  ChangePasswordPayload,
  LoginResponse,
  MeResponse,
  MfaVerifyResponse,
  PublicKeyResponse,
} from "@/shared/types"

export interface LoginPayload {
  username: string
  credential: string
}

export interface MfaVerifyPayload {
  mfaToken: string
  code: string
}

/** GET /api/auth/public-key（公开端点） */
export function getPublicKey(): Promise<PublicKeyResponse> {
  return request<PublicKeyResponse>({
    url: "/auth/public-key",
    method: "GET",
  })
}

/** POST /api/auth/login（公开端点，credential 为 LOGIN 信封密文） */
export function login(payload: LoginPayload): Promise<LoginResponse> {
  return request<LoginResponse>({
    url: "/auth/login",
    method: "POST",
    data: payload,
  })
}

/** POST /api/auth/mfa/verify（公开端点） */
export function verifyMfa(payload: MfaVerifyPayload): Promise<MfaVerifyResponse> {
  return request<MfaVerifyResponse>({
    url: "/auth/mfa/verify",
    method: "POST",
    data: payload,
  })
}

/** GET /api/auth/me（登录即可） */
export function getMe(): Promise<MeResponse> {
  return request<MeResponse>({
    url: "/auth/me",
    method: "GET",
  })
}

/** PUT /api/auth/me/password（登录即可；两个信封各自 nonce） */
export function changePassword(payload: ChangePasswordPayload): Promise<null> {
  return request<null>({
    url: "/auth/me/password",
    method: "PUT",
    data: payload,
  })
}
