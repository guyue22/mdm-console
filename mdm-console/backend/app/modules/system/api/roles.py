"""角色管理路由（薄壳；权限键取自 core/permissions.py 常量）。

注意：`require_perm(key)` 每次调用会产生新的闭包，FastAPI 按依赖对象缓存，
因此每个模块级权限依赖只构建一次并复用（避免同一请求重复执行权限校验/重复写审计）。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db, require_perm
from app.core.permissions import P_DELETE_ROLE, P_GET_ROLES, P_POST_ROLES, P_PUT_ROLE
from app.core.response import ok
from app.models import AdminUser
from app.modules.system.schemas.role import RoleCreateRequest, RoleUpdateRequest
from app.modules.system.services import role_service

router = APIRouter(tags=["roles"])

_perm_get_roles = require_perm(P_GET_ROLES)
_perm_create_role = require_perm(P_POST_ROLES)
_perm_update_role = require_perm(P_PUT_ROLE)
_perm_delete_role = require_perm(P_DELETE_ROLE)


@router.get("/api/roles", dependencies=[Depends(_perm_get_roles)])
def list_roles(db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    """AC-37：角色列表（含 permissions 与 memberCount）。"""
    return ok(role_service.list_roles(db))


@router.post("/api/roles")
def create_role(
    body: RoleCreateRequest,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_create_role)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-36：新增角色（重名 409、未知权限键 422）。"""
    state = request.app.state
    item = role_service.create_role(
        db,
        session_factory=state.session_factory,
        ip=client_ip(request),
        actor=actor,
        payload=body,
    )
    return ok(item)


@router.put("/api/roles/{id}")
def update_role(
    id: int,
    body: RoleUpdateRequest,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_update_role)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-38~AC-41：修改角色（内置管理员角色 1006；权限整体替换；默认角色可改）。"""
    state = request.app.state
    item = role_service.update_role(
        db,
        session_factory=state.session_factory,
        ip=client_ip(request),
        actor=actor,
        role_id=id,
        payload=body,
    )
    return ok(item)


@router.delete("/api/roles/{id}")
def delete_role(
    id: int,
    request: Request,
    actor: Annotated[AdminUser, Depends(_perm_delete_role)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-40：删除角色（内置 1006；有成员 1006）。"""
    state = request.app.state
    role_service.delete_role(
        db,
        session_factory=state.session_factory,
        ip=client_ip(request),
        actor=actor,
        role_id=id,
    )
    return ok()
