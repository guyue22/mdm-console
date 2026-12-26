"""管理端设备分组与成员路由（6 个端点，权限键取自 core/permissions.py 常量）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db, require_perm
from app.core.permissions import (
    P_DELETE_DEVICE_GROUPS,
    P_GET_DEVICE_GROUPS,
    P_POST_DEVICE_GROUPS,
    P_PUT_DEVICE_GROUPS,
)
from app.core.response import ok
from app.models import AdminUser
from app.modules.device import service
from app.modules.device.schemas import (
    DeviceGroupCreateRequest,
    DeviceGroupItem,
    DeviceGroupUpdateRequest,
    GroupMembersAddRequest,
)

router = APIRouter(tags=["device-groups"])

_perm_get = require_perm(P_GET_DEVICE_GROUPS)
_perm_post = require_perm(P_POST_DEVICE_GROUPS)
_perm_put = require_perm(P_PUT_DEVICE_GROUPS)
_perm_delete = require_perm(P_DELETE_DEVICE_GROUPS)


@router.get("/api/device-groups", dependencies=[Depends(_perm_get)])
def list_groups(
    db: Annotated[Session, Depends(get_db)],
    keyword: Annotated[str | None, Query(max_length=50)] = None,
) -> dict[str, Any]:
    """AC-29：分组列表（含成员数，可带 keyword）。"""
    return ok(service.list_device_groups(db, keyword=keyword))


@router.post("/api/device-groups")
def create_group(
    request: Request,
    payload: DeviceGroupCreateRequest,
    admin: Annotated[AdminUser, Depends(_perm_post)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-29/AC-30/AC-34/AC-36：新建分组（ruleJson 仅保存）。"""
    item: DeviceGroupItem = service.create_device_group(
        db,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.put("/api/device-groups/{group_id}")
def update_group(
    request: Request,
    group_id: int,
    payload: DeviceGroupUpdateRequest,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-29/AC-34/AC-36：改名/说明/ruleJson。"""
    item: DeviceGroupItem = service.update_device_group(
        db,
        group_id,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.delete("/api/device-groups/{group_id}")
def delete_group(
    request: Request,
    group_id: int,
    admin: Annotated[AdminUser, Depends(_perm_delete)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-29/AC-30/AC-36：仅允许删除空分组。"""
    service.delete_device_group(
        db,
        group_id,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(None)


@router.post("/api/device-groups/{group_id}/members")
def add_members(
    request: Request,
    group_id: int,
    payload: GroupMembersAddRequest,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-31/AC-32/AC-36：批量加入设备（幂等）。"""
    return ok(
        service.add_group_members(
            db,
            group_id,
            payload.device_ids,
            actor=admin,
            session_factory=request.app.state.session_factory,
            ip=client_ip(request),
        )
    )


@router.delete("/api/device-groups/{group_id}/members/{device_id}")
def remove_member(
    request: Request,
    group_id: int,
    device_id: int,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-33/AC-36：移出成员；不存在成员 404/1004。"""
    return ok(
        service.remove_group_member(
            db,
            group_id,
            device_id,
            actor=admin,
            session_factory=request.app.state.session_factory,
            ip=client_ip(request),
        )
    )
