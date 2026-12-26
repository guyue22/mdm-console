"""002/003 设备域 Pydantic v2 请求/响应模型（统一继承 ApiModel：camelCase、extra=forbid）。

响应白名单禁止出现 `token_hash` / `device_token_hash` / 明文令牌以外的任何密钥字段。
"""

from __future__ import annotations

import json

from pydantic import Field, StrictInt, field_validator

from app.core.api_model import ApiModel
from app.core.exceptions import MSG_INVALID_RULE_JSON
from app.models.enums import DeviceStatus, EnrollmentTokenStatus

DEVICE_ID_PATTERN = r"^[A-Za-z0-9._:-]+$"
SPL_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])-(01|05)$"
RULE_JSON_MAX_BYTES = 4096


def _validate_rule_json(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value.encode("utf-8")) > RULE_JSON_MAX_BYTES:
        raise ValueError(MSG_INVALID_RULE_JSON)
    try:
        json.loads(value)
    except (ValueError, TypeError):
        raise ValueError(MSG_INVALID_RULE_JSON) from None
    return value


# --------------------------------------------------------------------------- #
# 设备元数据（注册 / 模拟注册共用字段约束）
# --------------------------------------------------------------------------- #
class DeviceMetadata(ApiModel):
    """设备自报元数据（AC-16）。"""

    device_id: str = Field(min_length=3, max_length=128, pattern=DEVICE_ID_PATTERN)
    serial: str | None = Field(default=None, max_length=128)
    brand: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    android_version: str | None = Field(default=None, max_length=32)
    api_level: int | None = Field(default=None, ge=20, le=40)
    rom: str | None = Field(default=None, max_length=64)
    security_patch_level: str | None = Field(default=None, pattern=SPL_PATTERN)


class RegisterDeviceRequest(DeviceMetadata):
    """POST /api/device/v1/register（请求体携带注册令牌）。"""

    enrollment_token: str = Field(min_length=1, max_length=256)


class SimulateRegisterRequest(ApiModel):
    """POST /api/enrollment-tokens/{id}/simulate-register（deviceId 可省略）。"""

    device_id: str | None = Field(
        default=None, min_length=3, max_length=128, pattern=DEVICE_ID_PATTERN
    )
    brand: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    android_version: str | None = Field(default=None, max_length=32)
    api_level: int | None = Field(default=None, ge=20, le=40)
    rom: str | None = Field(default=None, max_length=64)
    security_patch_level: str | None = Field(default=None, pattern=SPL_PATTERN)


class DeviceRegistrationResult(ApiModel):
    """注册 / 模拟注册响应：deviceToken 仅此一次。"""

    device_id: str
    device_token: str
    group_ids: list[int]
    status: DeviceStatus
    registered_at: str


# --------------------------------------------------------------------------- #
# 003 心跳（设备端 / 管理端模拟共用请求体；字段全部可选）
# --------------------------------------------------------------------------- #
class HeartbeatRequest(ApiModel):
    """心跳请求体：未知字段（如 batteryLevel）→ 422/1001；显式 null 等同未传。"""

    android_version: str | None = Field(default=None, max_length=32)
    api_level: int | None = Field(default=None, ge=20, le=40)
    rom: str | None = Field(default=None, max_length=64)
    security_patch_level: str | None = Field(default=None, pattern=SPL_PATTERN)


class HeartbeatResult(ApiModel):
    """心跳响应：不含任何令牌或哈希。"""

    server_time: str
    next_heartbeat_seconds: int
    last_seen_at: str
    metadata_changed: bool


# --------------------------------------------------------------------------- #
# 设备端 GET /api/device/v1/me
# --------------------------------------------------------------------------- #
class DevicePortalMeResponse(ApiModel):
    device_id: str
    serial: str | None = None
    brand: str | None = None
    model: str | None = None
    android_version: str | None = None
    api_level: int | None = None
    rom: str | None = None
    security_patch_level: str | None = None
    status: DeviceStatus
    department: str | None = None
    owner: str | None = None
    location: str | None = None
    asset_no: str | None = None
    registered_at: str
    last_seen_at: str | None = None
    online: bool
    created_at: str
    updated_at: str
    group_ids: list[int]


# --------------------------------------------------------------------------- #
# 管理端设备
# --------------------------------------------------------------------------- #
class DeviceItem(ApiModel):
    """设备主数据白名单（不含 device_token_hash 等敏感列）。"""

    id: int
    device_id: str
    serial: str | None = None
    brand: str | None = None
    model: str | None = None
    android_version: str | None = None
    api_level: int | None = None
    rom: str | None = None
    security_patch_level: str | None = None
    status: DeviceStatus
    department: str | None = None
    owner: str | None = None
    location: str | None = None
    asset_no: str | None = None
    registered_at: str
    last_seen_at: str | None = None
    online: bool
    created_at: str
    updated_at: str


class UpdateDeviceRequest(ApiModel):
    """PATCH /api/devices/{id}（AC-23）。"""

    serial: str | None = Field(default=None, max_length=128)
    brand: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    department: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=64)
    location: str | None = Field(default=None, max_length=128)
    asset_no: str | None = Field(default=None, max_length=64)


# --------------------------------------------------------------------------- #
# 管理端分组与成员
# --------------------------------------------------------------------------- #
class DeviceGroupCreateRequest(ApiModel):
    name: str = Field(min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=200)
    rule_json: str | None = None

    @field_validator("rule_json")
    @classmethod
    def _check_rule_json(cls, value: str | None) -> str | None:
        return _validate_rule_json(value)


class DeviceGroupUpdateRequest(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=200)
    rule_json: str | None = None

    @field_validator("rule_json")
    @classmethod
    def _check_rule_json(cls, value: str | None) -> str | None:
        return _validate_rule_json(value)


class DeviceGroupItem(ApiModel):
    id: int
    name: str
    description: str | None = None
    rule_json: str | None = None
    member_count: int
    created_by: int
    created_at: str
    updated_at: str


class GroupMembersAddRequest(ApiModel):
    """批量加入设备（成员以设备主键 id 标识，见 002 spec §3.2 / 前端契约）。"""

    device_ids: list[int] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 管理端注册令牌
# --------------------------------------------------------------------------- #
class EnrollmentTokenCreateRequest(ApiModel):
    name: str = Field(min_length=1, max_length=64)
    expires_in_minutes: StrictInt = Field(ge=1, le=10080)
    max_uses: StrictInt = Field(default=1, ge=1, le=100)
    group_ids: list[int] | None = None


class EnrollmentTokenItem(ApiModel):
    """注册令牌列表/详情白名单（不含明文与哈希）。"""

    id: int
    name: str
    status: EnrollmentTokenStatus
    expires_at: str
    max_uses: int
    used_count: int
    revoked_at: str | None = None
    group_ids: list[int]
    created_by: int
    created_at: str


class EnrollmentTokenCreateResult(EnrollmentTokenItem):
    """仅在创建响应中一次性返回明文 token。"""

    token: str
