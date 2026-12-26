/**
 * 设备管理端接口（见 002 spec §3.2、AC-21~AC-28；003 spec §3.2、AC-25~AC-27、AC-31~AC-35）。
 * 权限键：GET /api/devices、PUT /api/devices、DELETE /api/devices（003 不新增权限键，模拟心跳复用 PUT）。
 */
import { request } from "@/shared/http"
import type {
  DeviceItem,
  DeviceListParams,
  HeartbeatResult,
  PageResult,
  SimulateHeartbeatPayload,
  UpdateDevicePayload,
} from "@/shared/types"

/** GET /api/devices（online 仅在三态明确时携带：true/false → 查询串 "true"/"false"） */
export function listDevices(params: DeviceListParams): Promise<PageResult<DeviceItem>> {
  const query: Record<string, string | number | boolean | undefined> = {
    page: params.page,
    size: params.size,
    keyword: params.keyword,
    groupId: params.groupId,
    status: params.status,
  }
  if (params.online !== undefined) {
    query.online = params.online
  }
  return request<PageResult<DeviceItem>>({
    url: "/devices",
    method: "GET",
    params: query,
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

/**
 * POST /api/devices/{id}/simulate-heartbeat（003：管理台模拟心跳，需 PUT /api/devices）。
 * 与设备端真实心跳共用同一服务；body 省略时以空对象 `{}` 提交（仅刷新 lastSeenAt）。
 */
export function simulateHeartbeat(
  id: number,
  payload?: SimulateHeartbeatPayload,
): Promise<HeartbeatResult> {
  return request<HeartbeatResult>({
    url: `/devices/${id}/simulate-heartbeat`,
    method: "POST",
    data: payload ?? {},
  })
}
