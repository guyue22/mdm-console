"""管理员管理请求/响应模型（见 spec §8 / AC-23~AC-34）。"""

from __future__ import annotations

from pydantic import Field

from app.core.api_model import ApiModel
from app.modules.auth.schemas import RoleBrief

USERNAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_.-]{2,31}$"


class AdminListQuery(ApiModel):
    page: int = Field(default=1, ge=1)
    size: int = Field(default=20, ge=1, le=100)
    keyword: str | None = Field(default=None, max_length=50)


class CreateAdminRequest(ApiModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    display_name: str = Field(min_length=1, max_length=50)
    password_cipher: str = Field(min_length=1, max_length=2048)
    role_id: int | None = Field(default=None, ge=1)


class UpdateAdminRequest(ApiModel):
    display_name: str = Field(min_length=1, max_length=50)


class RoleBindRequest(ApiModel):
    role_id: int = Field(ge=1)


class ResetPasswordRequest(ApiModel):
    new_password_cipher: str = Field(min_length=1, max_length=2048)


class AdminItem(ApiModel):
    id: int
    username: str
    display_name: str
    role: RoleBrief
    status: str
    is_locked: bool
    locked_until: str | None
    totp_bound: bool
    last_login_at: str | None
    created_at: str
