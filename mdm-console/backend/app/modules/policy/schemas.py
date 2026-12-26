"""004 策略域 Pydantic v2 请求/响应模型（统一继承 ApiModel：camelCase、extra=forbid）。

响应白名单：`PolicyDetail` / `PolicyListItem` / `PolicyVersionItem` 不含任何密钥或内部列；
`body` 原样输出为 JSON 对象（白名单字段见 `policy_fields.POLICY_FIELDS`）。
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, StrictInt

from app.core.api_model import ApiModel
from app.models.enums import PolicyStatus, PolicyTargetType


# --------------------------------------------------------------------------- #
# 字段目录
# --------------------------------------------------------------------------- #
class PolicyFieldItem(ApiModel):
    key: str
    label: str
    type: str
    min_api_level: int
    strictness: str
    constraints: dict[str, Any]


class PolicyFieldList(ApiModel):
    items: list[PolicyFieldItem]


# --------------------------------------------------------------------------- #
# 策略请求
# --------------------------------------------------------------------------- #
class PolicyCreateRequest(ApiModel):
    """POST /api/policies：`body` 由 `policy_fields.validate_policy_body()` 严格校验。"""

    name: str = Field(min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=200)
    priority: StrictInt = Field(default=50, ge=1, le=100)
    body: Any


class PolicyUpdateRequest(ApiModel):
    """PUT /api/policies/{policy_id}：部分更新（`{}` 也合法，仍升版本写快照）。"""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=200)
    priority: StrictInt | None = Field(default=None, ge=1, le=100)
    body: Any = None


class PolicyAssignmentsAddRequest(ApiModel):
    """POST /api/policies/{policy_id}/assignments：批量幂等分配。"""

    target_type: str = Field(min_length=1, max_length=8)
    target_ids: list[StrictInt] = Field(min_length=1)


# --------------------------------------------------------------------------- #
# 策略响应
# --------------------------------------------------------------------------- #
class PolicyAssignmentItem(ApiModel):
    id: int
    target_type: PolicyTargetType
    target_id: int
    target_name: str


class PolicyFieldWarningItem(ApiModel):
    """低版本设备兼容提示（B4）：不阻断保存/启用/分配。"""

    field: str
    min_api_level: int
    affected_device_count: int
    sample_devices: list[str]


class PolicyListItem(ApiModel):
    id: int
    name: str
    description: str | None = None
    priority: int
    status: PolicyStatus
    version: int
    field_count: int
    assignment_count: int
    updated_at: str


class PolicyDetail(ApiModel):
    id: int
    name: str
    description: str | None = None
    priority: int
    status: PolicyStatus
    version: int
    body: dict[str, Any]
    assignments: list[PolicyAssignmentItem]
    field_warnings: list[PolicyFieldWarningItem]
    conflict_count: int
    created_by_username: str | None = None
    created_at: str
    updated_at: str


class PolicyVersionItem(ApiModel):
    version: int
    name: str
    description: str | None = None
    priority: int
    body: dict[str, Any]
    created_by_username: str | None = None
    created_at: str


class PolicyVersionList(ApiModel):
    items: list[PolicyVersionItem]


# --------------------------------------------------------------------------- #
# 冲突清单（读时实时计算）
# --------------------------------------------------------------------------- #
class ConflictValue(ApiModel):
    policy_id: int
    policy_name: str
    priority: int
    value: bool | int


class ConflictItem(ApiModel):
    field: str
    values: list[ConflictValue]
    preferred_policy_id: int
    affected_device_count: int
    affected_devices: list[str]
    devices_truncated: bool


class ConflictList(ApiModel):
    items: list[ConflictItem]
    total: int
