"""角色与接口权限目录的请求/响应模型（见 spec §8 / AC-35~AC-42）。"""

from __future__ import annotations

from pydantic import Field

from app.core.api_model import ApiModel

ROLE_NAME_MIN = 1
ROLE_NAME_MAX = 30
ROLE_DESCRIPTION_MAX = 200


class RoleCreateRequest(ApiModel):
    name: str = Field(min_length=ROLE_NAME_MIN, max_length=ROLE_NAME_MAX)
    description: str | None = Field(default=None, max_length=ROLE_DESCRIPTION_MAX)
    permissions: list[str] | None = None


class RoleUpdateRequest(ApiModel):
    name: str | None = Field(default=None, min_length=ROLE_NAME_MIN, max_length=ROLE_NAME_MAX)
    description: str | None = Field(default=None, max_length=ROLE_DESCRIPTION_MAX)
    permissions: list[str] | None = None


class RoleItem(ApiModel):
    id: int
    name: str
    description: str | None
    is_builtin: bool
    is_admin: bool
    is_default: bool
    permissions: list[str]
    member_count: int
    created_at: str
    updated_at: str


class PermissionInterface(ApiModel):
    key: str
    method: str
    path: str
    description: str


class PermissionGroup(ApiModel):
    module: str
    interfaces: list[PermissionInterface]
