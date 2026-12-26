"""设备端路由（/api/device/v1/*，独立鉴权，不挂管理台 require_perm）。

端点：注册 / me / 心跳（见 002 spec §3.1、003 spec §3.1）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.response import ok
from app.models import Device
from app.modules.device import service
from app.modules.device.device_auth import get_current_device
from app.modules.device.schemas import (
    DeviceMetadata,
    DevicePortalMeResponse,
    DeviceRegistrationResult,
    HeartbeatRequest,
    HeartbeatResult,
    RegisterDeviceRequest,
)

router = APIRouter(tags=["device-portal"])


@router.post("/api/device/v1/register")
def register(
    request: Request,
    payload: RegisterDeviceRequest,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """AC-11~AC-17/AC-20：凭注册令牌注册设备，返回一次性 deviceToken。"""
    metadata = DeviceMetadata(**payload.model_dump(exclude={"enrollment_token"}))
    result: DeviceRegistrationResult = service.register_device(
        db,
        metadata,
        enrollment_token=payload.enrollment_token,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(result)


@router.get("/api/device/v1/me")
def me(
    db: Annotated[Session, Depends(get_db)],
    device: Annotated[Device, Depends(get_current_device)],
) -> dict:
    """AC-18/AC-19：设备令牌换取本设备主数据与 groupIds，不含哈希。"""
    result: DevicePortalMeResponse = service.portal_me(db, device)
    return ok(result)


@router.post("/api/device/v1/heartbeat")
def heartbeat(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    device: Annotated[Device, Depends(get_current_device)],
    payload: HeartbeatRequest | None = None,
) -> dict:
    """AC-01~AC-10/AC-17~AC-24：心跳写 last_seen_at；元数据变更即更新并审计（不逐条审计心跳）。"""
    result: HeartbeatResult = service.heartbeat(
        db,
        device,
        payload,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(result)
