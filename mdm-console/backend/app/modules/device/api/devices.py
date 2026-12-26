"""管理端设备路由（7 个端点，权限键取自 core/permissions.py 常量；003 不新增权限键）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db, require_perm
from app.core.permissions import P_DELETE_DEVICES, P_GET_DEVICES, P_PUT_DEVICES
from app.core.response import ok
from app.models import AdminUser
from app.models.enums import DeviceStatus
from app.modules.device import service
from app.modules.device.schemas import (
    DeviceItem,
    HeartbeatRequest,
    HeartbeatResult,
    UpdateDeviceRequest,
)

router = APIRouter(tags=["devices"])

_perm_get = require_perm(P_GET_DEVICES)
_perm_put = require_perm(P_PUT_DEVICES)
_perm_delete = require_perm(P_DELETE_DEVICES)


@router.get("/api/devices", dependencies=[Depends(_perm_get)])
def list_devices(
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    keyword: Annotated[str | None, Query(max_length=50)] = None,
    group_id: Annotated[int | None, Query(ge=1, alias="groupId")] = None,
    status: DeviceStatus | None = None,
    online: Annotated[bool | None, Query()] = None,
) -> dict[str, Any]:
    """AC-21/AC-22/AC-35：分页、keyword/分组/状态/在线筛选，响应白名单不含哈希。"""
    return ok(
        service.list_devices(
            db,
            page=page,
            size=size,
            keyword=keyword,
            group_id=group_id,
            status=status,
            online=online,
        )
    )


@router.patch("/api/devices/{device_id}")
def update_device(
    request: Request,
    device_id: int,
    payload: UpdateDeviceRequest,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-23/AC-27：修改归属/资产与基础字段并写 DEVICE_UPDATE 审计。"""
    item: DeviceItem = service.update_device(
        db,
        device_id,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.post("/api/devices/{device_id}/disable")
def disable_device(
    request: Request,
    device_id: int,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-24/AC-27：禁用并即时吊销设备令牌。"""
    item: DeviceItem = service.set_device_status(
        db,
        device_id,
        DeviceStatus.DISABLED,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.post("/api/devices/{device_id}/enable")
def enable_device(
    request: Request,
    device_id: int,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-24/AC-27：启用（不恢复旧设备令牌）；已退役不可启用。"""
    item: DeviceItem = service.set_device_status(
        db,
        device_id,
        DeviceStatus.ACTIVE,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.post("/api/devices/{device_id}/retire")
def retire_device(
    request: Request,
    device_id: int,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-24/AC-27：退役并即时吊销设备令牌。"""
    item: DeviceItem = service.set_device_status(
        db,
        device_id,
        DeviceStatus.RETIRED,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.post("/api/devices/{device_id}/simulate-heartbeat")
def simulate_heartbeat(
    request: Request,
    device_id: int,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
    payload: HeartbeatRequest | None = None,
) -> dict[str, Any]:
    """AC-31~AC-34：管理端模拟心跳（复用真实心跳服务）；非 ACTIVE 设备 400/1006。"""
    result: HeartbeatResult = service.simulate_heartbeat(
        db,
        device_id,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(result)


@router.delete("/api/devices/{device_id}")
def delete_device(
    request: Request,
    device_id: int,
    admin: Annotated[AdminUser, Depends(_perm_delete)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-25/AC-27：删除设备与全部分组成员关联，审计保留 deviceId。"""
    service.delete_device(
        db,
        device_id,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(None)
