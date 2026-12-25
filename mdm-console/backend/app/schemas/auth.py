"""认证相关请求/响应模型（字段白名单：绝不含 password_hash / totp_secret / auth_version 等）。"""

from __future__ import annotations

from pydantic import Field

from app.schemas.common import ApiModel

# 信封字段长度上限：应用层还要校验 512 字符上限（超限按 1007 处理），
# 模型层放宽到 2048 只为让 1007 判定发生在业务层（不被 422 提前拦截）。
CIPHER_FIELD_MAX = 2048


class LoginRequest(ApiModel):
    username: str = Field(min_length=1, max_length=32)
    credential: str = Field(min_length=1, max_length=CIPHER_FIELD_MAX)


class MfaVerifyRequest(ApiModel):
    mfa_token: str = Field(min_length=1, max_length=2048)
    code: str = Field(pattern=r"^\d{6}$")


class ChangePasswordRequest(ApiModel):
    current_password_cipher: str = Field(min_length=1, max_length=CIPHER_FIELD_MAX)
    new_password_cipher: str = Field(min_length=1, max_length=CIPHER_FIELD_MAX)


class RoleBrief(ApiModel):
    id: int
    name: str
    is_admin: bool
    is_default: bool


class UserItem(ApiModel):
    id: int
    username: str
    display_name: str
    role: RoleBrief
    totp_bound: bool
    last_login_at: str | None


class MeResponse(ApiModel):
    user: UserItem
    permissions: list[str]
