/**
 * 策略冲突检测接口（见 004 spec §3.1、AC-28~AC-36、AC-51）。
 * 冲突为读时实时计算（无缓存、无冲突表），故不传分页参数；policyId 可选过滤。
 */
import { request } from "@/shared/http"
import type { PolicyConflictParams, PolicyConflictResult } from "@/shared/types"

/** GET /api/policy-conflicts（policyId 仅在明确选择某策略时携带） */
export function listPolicyConflicts(params?: PolicyConflictParams): Promise<PolicyConflictResult> {
  const query: Record<string, number | undefined> = {}
  if (params?.policyId !== undefined) {
    query.policyId = params.policyId
  }
  return request<PolicyConflictResult>({
    url: "/policy-conflicts",
    method: "GET",
    params: query,
  })
}
