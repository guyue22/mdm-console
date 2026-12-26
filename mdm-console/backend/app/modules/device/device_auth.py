"""设备端鉴权与令牌哈希原语（见 002 spec §2/§3.1，AC-17~AC-19）。

- 明文注册令牌与设备令牌仅由 `secrets.token_urlsafe(32)` 生成，只存 sha256 hex。
- `get_current_device` 独立于管理台 RBAC：Bearer 设备令牌 → sha256 查库 → 仅 ACTIVE 放行。
"""

from __future__ import annotations

import hashlib
import secrets
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import bearer_scheme, get_db
from app.core.exceptions import CODE_UNAUTHENTICATED, MSG_DEVICE_TOKEN_INVALID, AppError
from app.models import Device
from app.models.enums import DeviceStatus


def hash_token(plaintext: str) -> str:
    """明文令牌 → sha256 小写 hex（64 字符）。"""
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def generate_token() -> str:
    """生成一次性明文令牌（43 字符 urlsafe base64，256 bit 随机）。"""
    return secrets.token_urlsafe(32)


def get_current_device(
    _request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> Device:
    """设备端 Bearer 鉴权；禁用/退役/伪造/管理台 token 一律 401/1002。"""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise AppError(CODE_UNAUTHENTICATED, MSG_DEVICE_TOKEN_INVALID, 401)

    token_hash = hash_token(credentials.credentials)
    device = db.scalar(select(Device).where(Device.device_token_hash == token_hash))
    if device is None or device.status != DeviceStatus.ACTIVE:
        raise AppError(CODE_UNAUTHENTICATED, MSG_DEVICE_TOKEN_INVALID, 401)
    return device
