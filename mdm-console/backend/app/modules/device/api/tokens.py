"""管理端注册令牌路由（4 个端点，权限键取自 core/permissions.py 常量）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db, require_perm
from app.core.permissions import (
    P_GET_ENROLLMENT_TOKENS,
    P_POST_ENROLLMENT_TOKENS,
    P_PUT_ENROLLMENT_TOKENS,
)
from app.core.response import ok
from app.models import AdminUser
from app.modules.device import service
from app.modules.device.schemas import (
    EnrollmentTokenCreateRequest,
    EnrollmentTokenCreateResult,
    EnrollmentTokenItem,
    SimulateRegisterRequest,
)

router = APIRouter(tags=["enrollment-tokens"])

_perm_get = require_perm(P_GET_ENROLLMENT_TOKENS)
_perm_post = require_perm(P_POST_ENROLLMENT_TOKENS)
_perm_put = require_perm(P_PUT_ENROLLMENT_TOKENS)


@router.get("/api/enrollment-tokens", dependencies=[Depends(_perm_get)])
def list_tokens(db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    """AC-02/AC-03：注册令牌列表（派生状态与预绑分组，不含明文/哈希）。"""
    return ok(service.list_enrollment_tokens(db))


@router.post("/api/enrollment-tokens")
def create_token(
    request: Request,
    payload: EnrollmentTokenCreateRequest,
    admin: Annotated[AdminUser, Depends(_perm_post)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-01/AC-02/AC-07~AC-09：创建注册令牌，明文仅此一次返回。"""
    item: EnrollmentTokenCreateResult = service.create_enrollment_token(
        db,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.post("/api/enrollment-tokens/{token_id}/revoke")
def revoke_token(
    request: Request,
    token_id: int,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-04/AC-09：吊销注册令牌（幂等，不可撤销）。"""
    item: EnrollmentTokenItem = service.revoke_enrollment_token(
        db,
        token_id,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(item)


@router.post("/api/enrollment-tokens/{token_id}/simulate-register")
def simulate_register(
    request: Request,
    token_id: int,
    payload: SimulateRegisterRequest,
    admin: Annotated[AdminUser, Depends(_perm_post)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-37~AC-39：模拟注册，与真实注册共用 register_device() 服务与事务。"""
    return ok(
        service.simulate_register(
            db,
            token_id,
            payload,
            actor=admin,
            session_factory=request.app.state.session_factory,
            ip=client_ip(request),
        )
    )
