/**
 * 注册令牌管理端接口（见 002 spec §3.2，AC-01~AC-10 / AC-37~AC-39）。
 * 明文 token 仅在 createEnrollmentToken / simulateRegister 响应中各返回一次，不得持久化或记日志。
 */
import { request } from "@/shared/http"
import type {
  CreateEnrollmentTokenPayload,
  DeviceRegistrationResult,
  EnrollmentTokenCreateResult,
  EnrollmentTokenItem,
  SimulateRegisterPayload,
} from "@/shared/types"

/** GET /api/enrollment-tokens（不含明文或哈希） */
export function listEnrollmentTokens(): Promise<EnrollmentTokenItem[]> {
  return request<EnrollmentTokenItem[]>({
    url: "/enrollment-tokens",
    method: "GET",
  })
}

/** POST /api/enrollment-tokens（一次性返回明文 token） */
export function createEnrollmentToken(
  payload: CreateEnrollmentTokenPayload,
): Promise<EnrollmentTokenCreateResult> {
  return request<EnrollmentTokenCreateResult>({
    url: "/enrollment-tokens",
    method: "POST",
    data: payload,
  })
}

/** POST /api/enrollment-tokens/{id}/revoke（幂等） */
export function revokeEnrollmentToken(id: number): Promise<unknown> {
  return request<unknown>({
    url: `/enrollment-tokens/${id}/revoke`,
    method: "POST",
  })
}

/** POST /api/enrollment-tokens/{id}/simulate-register（一次性返回 deviceToken） */
export function simulateRegister(
  id: number,
  payload: SimulateRegisterPayload,
): Promise<DeviceRegistrationResult> {
  return request<DeviceRegistrationResult>({
    url: `/enrollment-tokens/${id}/simulate-register`,
    method: "POST",
    data: payload,
  })
}
