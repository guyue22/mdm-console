/**
 * 策略管理端接口（见 004 spec §3.1、AC-01~AC-27）。
 * 权限键：GET /api/policy-fields、GET/POST /api/policies、GET/PUT/DELETE /api/policies/{policy_id}、
 * POST /api/policies/{policy_id}/enable|disable|assignments、DELETE /api/policies/{policy_id}/assignments/{assignment_id}。
 * url 不带 /api 前缀（request 的 baseURL 已为 /api）。
 */
import { request } from "@/shared/http"
import type {
  PageResult,
  PolicyAssignmentItem,
  PolicyAssignmentPayload,
  PolicyCreatePayload,
  PolicyDetail,
  PolicyFieldListResult,
  PolicyListItem,
  PolicyListParams,
  PolicyUpdatePayload,
  PolicyVersionListResult,
} from "@/shared/types"

/** GET /api/policy-fields（字段目录，顺序稳定，表单动态渲染的唯一来源） */
export function getPolicyFields(): Promise<PolicyFieldListResult> {
  return request<PolicyFieldListResult>({
    url: "/policy-fields",
    method: "GET",
  })
}

/** GET /api/policies（分页 + keyword/status 筛选） */
export function listPolicies(params: PolicyListParams): Promise<PageResult<PolicyListItem>> {
  return request<PageResult<PolicyListItem>>({
    url: "/policies",
    method: "GET",
    params: {
      page: params.page,
      size: params.size,
      keyword: params.keyword,
      status: params.status,
    },
  })
}

/** POST /api/policies（创建后 status=DRAFT、version=1） */
export function createPolicy(payload: PolicyCreatePayload): Promise<PolicyDetail> {
  return request<PolicyDetail>({
    url: "/policies",
    method: "POST",
    data: payload,
  })
}

/** GET /api/policies/{id}（含 body / assignments / fieldWarnings / conflictCount） */
export function getPolicy(id: number): Promise<PolicyDetail> {
  return request<PolicyDetail>({
    url: `/policies/${id}`,
    method: "GET",
  })
}

/** PUT /api/policies/{id}（部分字段更新，成功后 version+1 并追加快照） */
export function updatePolicy(id: number, payload: PolicyUpdatePayload): Promise<PolicyDetail> {
  return request<PolicyDetail>({
    url: `/policies/${id}`,
    method: "PUT",
    data: payload,
  })
}

/** DELETE /api/policies/{id}（级联删除版本快照与全部分配） */
export function deletePolicy(id: number): Promise<null> {
  return request<null>({
    url: `/policies/${id}`,
    method: "DELETE",
  })
}

/** POST /api/policies/{id}/enable（DRAFT/DISABLED → ACTIVE；已 ACTIVE 幂等返回） */
export function enablePolicy(id: number): Promise<PolicyDetail> {
  return request<PolicyDetail>({
    url: `/policies/${id}/enable`,
    method: "POST",
  })
}

/** POST /api/policies/{id}/disable（ACTIVE → DISABLED；分配保留） */
export function disablePolicy(id: number): Promise<PolicyDetail> {
  return request<PolicyDetail>({
    url: `/policies/${id}/disable`,
    method: "POST",
  })
}

/** GET /api/policies/{id}/versions（倒序快照列表） */
export function listPolicyVersions(id: number): Promise<PolicyVersionListResult> {
  return request<PolicyVersionListResult>({
    url: `/policies/${id}/versions`,
    method: "GET",
  })
}

/** POST /api/policies/{id}/assignments（批量幂等，返回更新后的全部 assignments） */
export function addPolicyAssignments(
  id: number,
  payload: PolicyAssignmentPayload,
): Promise<PolicyAssignmentItem[]> {
  return request<PolicyAssignmentItem[]>({
    url: `/policies/${id}/assignments`,
    method: "POST",
    data: payload,
  })
}

/** DELETE /api/policies/{id}/assignments/{assignmentId}（移除单条分配） */
export function removePolicyAssignment(id: number, assignmentId: number): Promise<null> {
  return request<null>({
    url: `/policies/${id}/assignments/${assignmentId}`,
    method: "DELETE",
  })
}
