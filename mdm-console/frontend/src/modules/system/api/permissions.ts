/**
 * 接口权限目录（见 001 spec §8.2 / AC-35）。
 */
import { request } from "@/shared/http"
import type { PermissionGroup } from "@/shared/types"

/** GET /api/permissions：按模块分组的接口权限清单（不含公开与基础端点） */
export function listPermissions(): Promise<PermissionGroup[]> {
  return request<PermissionGroup[]>({
    url: "/permissions",
    method: "GET",
  })
}
