"""管理员管理路由（薄壳，10 个端点；权限键取自 core/permissions.py 常量）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db, require_perm
from app.core.permissions import (
    P_DELETE_ADMIN,
    P_GET_ADMINS,
    P_POST_ADMIN_DISABLE,
    P_POST_ADMIN_ENABLE,
    P_POST_ADMIN_RESET_PASSWORD,
    P_POST_ADMIN_RESET_TOTP,
    P_POST_ADMIN_UNLOCK,
    P_POST_ADMINS,
    P_PUT_ADMIN,
    P_PUT_ADMIN_ROLE,
)
from app.core.response import ok
from app.models import AdminUser
from app.modules.system.schemas.admin import (
    AdminItem,
    CreateAdminRequest,
    ResetPasswordRequest,
    RoleBindRequest,
    UpdateAdminRequest,
)
from app.modules.system.services import admin_service

router = APIRouter(tags=["admins"])

_perm_list = require_perm(P_GET_ADMINS)
_perm_create = require_perm(P_POST_ADMINS)
_perm_update = require_perm(P_PUT_ADMIN)
_perm_role = require_perm(P_PUT_ADMIN_ROLE)
_perm_enable = require_perm(P_POST_ADMIN_ENABLE)
_perm_disable = require_perm(P_POST_ADMIN_DISABLE)
_perm_delete = require_perm(P_DELETE_ADMIN)
_perm_reset_password = require_perm(P_POST_ADMIN_RESET_PASSWORD)
_perm_unlock = require_perm(P_POST_ADMIN_UNLOCK)
_perm_reset_totp = require_perm(P_POST_ADMIN_RESET_TOTP)


@router.get("/api/admins", dependencies=[Depends(_perm_list)])
def list_admins(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    keyword: Annotated[str | None, Query(max_length=50)] = None,
) -> dict[str, Any]:
    """AC-23：管理员列表（keyword 模糊 username/displayName；分页；脱敏 item）。"""
    data = admin_service.list_admins(
        db,
        crypto=request.app.state.crypto,
        page=page,
        size=size,
        keyword=keyword.strip() if keyword else None,
    )
    return ok(data)


@router.post("/api/admins")
def create_admin(
    body: CreateAdminRequest,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_create)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-25：新增管理员（密码经 CREATE_ADMIN 信封；未指定角色 → 默认角色）。"""
    item: AdminItem = admin_service.create_admin(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        payload=body,
    )
    return ok(item)


@router.put("/api/admins/{id}")
def update_admin(
    id: int,
    body: UpdateAdminRequest,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_update)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-26：修改显示名。"""
    item = admin_service.update_admin(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
        payload=body,
    )
    return ok(item)


@router.put("/api/admins/{id}/role")
def change_admin_role(
    id: int,
    body: RoleBindRequest,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_role)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-27：改绑角色（不可改自己；即时生效、不吊销 token）。"""
    item = admin_service.change_admin_role(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
        role_id=body.role_id,
    )
    return ok(item)


@router.post("/api/admins/{id}/enable")
def enable_admin(
    id: int,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_enable)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-28：启用管理员（幂等）。"""
    item = admin_service.enable_admin(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
    )
    return ok(item)


@router.post("/api/admins/{id}/disable")
def disable_admin(
    id: int,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_disable)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-29：禁用管理员（不可禁用自己 / 不可禁用最后一个管理员；auth_version+1）。"""
    item = admin_service.disable_admin(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
    )
    return ok(item)


@router.delete("/api/admins/{id}")
def delete_admin(
    id: int,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_delete)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-33：删除管理员（不可删自己 / 不可删最后一个管理员；删除后可重建同名）。"""
    admin_service.delete_admin(
        db,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
    )
    return ok()


@router.post("/api/admins/{id}/reset-password")
def reset_password(
    id: int,
    body: ResetPasswordRequest,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_reset_password)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-30：重置密码（不改 TOTP 绑定；auth_version+1；顺带解锁与清零失败计数）。"""
    item = admin_service.reset_password(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
        payload=body,
    )
    return ok(item)


@router.post("/api/admins/{id}/unlock")
def unlock_admin(
    id: int,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_unlock)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-31：解锁（幂等）。"""
    item = admin_service.unlock_admin(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
    )
    return ok(item)


@router.post("/api/admins/{id}/reset-totp")
def reset_totp(
    id: int,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_reset_totp)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-32：重置 TOTP 绑定（清 secret/bound/step；下次登录重新进入 TOTP_SETUP）。"""
    item = admin_service.reset_totp(
        db,
        crypto=request.app.state.crypto,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
        actor=actor,
        admin_id=id,
    )
    return ok(item)
