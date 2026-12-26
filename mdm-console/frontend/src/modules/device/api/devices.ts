/**
 * 设备管理端接口（见 002 spec §3.2，AC-21~AC-28）。
 * 权限键：GET /api/devices、PUT /api/devices、DELETE /api/devices。
 */
import { request } from "@/shared/http"
import type { DeviceItem, DeviceListParams, PageResult, UpdateDevicePayload } from "@/shared/types"

/** GET /api/devices */
export function listDevices(params: DeviceListParams): Promise<PageResult<DeviceItem>> {
  return request<PageResult<DeviceItem>>({
    url: "/devices",
    method: "GET",
    params,
  })
}

/** PATCH /api/devices/{id}（改归属/资产与基础字段） */
export function updateDevice(id: number, payload: UpdateDevicePayload): Promise<DeviceItem> {
  return request<DeviceItem>({
    url: `/devices/${id}`,
    method: "PATCH",
    data: payload,
  })
}

/** POST /api/devices/{id}/disable（禁用并即时吊销设备令牌） */
export function disableDevice(id: number): Promise<DeviceItem> {
  return request<DeviceItem>({
    url: `/devices/${id}/disable`,
    method: "POST",
  })
}

/** POST /api/devices/{id}/enable（启用，不恢复旧设备令牌） */
export function enableDevice(id: number): Promise<DeviceItem> {
  return request<DeviceItem>({
    url: `/devices/${id}/enable`,
    method: "POST",
  })
}

/** POST /api/devices/{id}/retire（退役并即时吊销设备令牌） */
export function retireDevice(id: number): Promise<DeviceItem> {
  return request<DeviceItem>({
    url: `/devices/${id}/retire`,
    method: "POST",
  })
}

/** DELETE /api/devices/{id}（删除设备与全部分组成员关联） */
export function deleteDevice(id: number): Promise<null> {
  return request<null>({
    url: `/devices/${id}`,
    method: "DELETE",
  })
}
