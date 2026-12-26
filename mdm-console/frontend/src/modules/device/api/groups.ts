/**
 * 设备分组与成员管理接口（见 002 spec §3.2，AC-29~AC-36）。
 * 权限键：GET/POST/PUT/DELETE /api/device-groups。
 */
import { request } from "@/shared/http"
import type {
  DeviceGroupItem,
  DeviceGroupPayload,
  GroupMembersPayload,
} from "@/shared/types"

/** GET /api/device-groups */
export function listDeviceGroups(keyword?: string): Promise<DeviceGroupItem[]> {
  return request<DeviceGroupItem[]>({
    url: "/device-groups",
    method: "GET",
    params: keyword ? { keyword } : undefined,
  })
}

/** POST /api/device-groups */
export function createDeviceGroup(payload: DeviceGroupPayload): Promise<DeviceGroupItem> {
  return request<DeviceGroupItem>({
    url: "/device-groups",
    method: "POST",
    data: payload,
  })
}

/** PUT /api/device-groups/{id} */
export function updateDeviceGroup(
  id: number,
  payload: DeviceGroupPayload,
): Promise<DeviceGroupItem> {
  return request<DeviceGroupItem>({
    url: `/device-groups/${id}`,
    method: "PUT",
    data: payload,
  })
}

/** DELETE /api/device-groups/{id}（仅允许删除空分组） */
export function deleteDeviceGroup(id: number): Promise<null> {
  return request<null>({
    url: `/device-groups/${id}`,
    method: "DELETE",
  })
}

/** POST /api/device-groups/{id}/members（批量加入，幂等） */
export function addGroupMembers(id: number, payload: GroupMembersPayload): Promise<unknown> {
  return request<unknown>({
    url: `/device-groups/${id}/members`,
    method: "POST",
    data: payload,
  })
}

/** DELETE /api/device-groups/{id}/members/{deviceId}（移出成员） */
export function removeGroupMember(id: number, deviceId: number): Promise<unknown> {
  return request<unknown>({
    url: `/device-groups/${id}/members/${deviceId}`,
    method: "DELETE",
  })
}
