/**
 * 管理员（账号）管理接口（见 001 spec §8.2，AC-23~AC-34）。
 * 权限键即「METHOD 路径模板」，与后端权限目录一一对应。
 */
import { request } from "@/shared/http"
import type {
  AdminItem,
  AdminListParams,
  BindRolePayload,
  CreateAdminPayload,
  PageResult,
  ResetPasswordPayload,
  UpdateAdminPayload,
} from "@/shared/types"

/** GET /api/admins */
export function listAdmins(params: AdminListParams): Promise<PageResult<AdminItem>> {
  return request<PageResult<AdminItem>>({
    url: "/admins",
    method: "GET",
    params,
  })
}

/** POST /api/admins */
export function createAdmin(payload: CreateAdminPayload): Promise<AdminItem> {
  return request<AdminItem>({
    url: "/admins",
    method: "POST",
    data: payload,
  })
}

/** PUT /api/admins/{id}（改显示名） */
export function updateAdmin(id: number, payload: UpdateAdminPayload): Promise<AdminItem> {
  return request<AdminItem>({
    url: `/admins/${id}`,
    method: "PUT",
    data: payload,
  })
}

/** PUT /api/admins/{id}/role（改绑角色，即时生效） */
export function bindRole(id: number, payload: BindRolePayload): Promise<AdminItem> {
  return request<AdminItem>({
    url: `/admins/${id}/role`,
    method: "PUT",
    data: payload,
  })
}

/** POST /api/admins/{id}/enable */
export function enableAdmin(id: number): Promise<AdminItem> {
  return request<AdminItem>({
    url: `/admins/${id}/enable`,
    method: "POST",
  })
}

/** POST /api/admins/{id}/disable */
export function disableAdmin(id: number): Promise<AdminItem> {
  return request<AdminItem>({
    url: `/admins/${id}/disable`,
    method: "POST",
  })
}

/** DELETE /api/admins/{id} */
export function deleteAdmin(id: number): Promise<null> {
  return request<null>({
    url: `/admins/${id}`,
    method: "DELETE",
  })
}

/** POST /api/admins/{id}/reset-password */
export function resetPassword(id: number, payload: ResetPasswordPayload): Promise<null> {
  return request<null>({
    url: `/admins/${id}/reset-password`,
    method: "POST",
    data: payload,
  })
}

/** POST /api/admins/{id}/unlock */
export function unlockAdmin(id: number): Promise<AdminItem> {
  return request<AdminItem>({
    url: `/admins/${id}/unlock`,
    method: "POST",
  })
}

/** POST /api/admins/{id}/reset-totp */
export function resetTotp(id: number): Promise<AdminItem> {
  return request<AdminItem>({
    url: `/admins/${id}/reset-totp`,
    method: "POST",
  })
}
