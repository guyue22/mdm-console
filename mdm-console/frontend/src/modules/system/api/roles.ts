/**
 * 角色管理接口（见 001 spec §8.2，AC-35~AC-42）。
 */
import { request } from "@/shared/http"
import type { RoleCreatePayload, RoleItem, RoleUpdatePayload } from "@/shared/types"

/** GET /api/roles：返回全部角色（未分页，含 memberCount 与 permissions） */
export function listRoles(): Promise<RoleItem[]> {
  return request<RoleItem[]>({
    url: "/roles",
    method: "GET",
  })
}

/** POST /api/roles */
export function createRole(payload: RoleCreatePayload): Promise<RoleItem> {
  return request<RoleItem>({
    url: "/roles",
    method: "POST",
    data: payload,
  })
}

/** PUT /api/roles/{id}（permissions 整体替换） */
export function updateRole(id: number, payload: RoleUpdatePayload): Promise<RoleItem> {
  return request<RoleItem>({
    url: `/roles/${id}`,
    method: "PUT",
    data: payload,
  })
}

/** DELETE /api/roles/{id} */
export function deleteRole(id: number): Promise<null> {
  return request<null>({
    url: `/roles/${id}`,
    method: "DELETE",
  })
}
