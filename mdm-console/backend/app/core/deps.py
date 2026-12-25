"""FastAPI 依赖：DB 会话、当前登录管理员、接口级权限校验（实时查库）。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.core.exceptions import (
    CODE_FORBIDDEN,
    CODE_UNAUTHENTICATED,
    MSG_FORBIDDEN,
    MSG_SESSION_EXPIRED,
    MSG_UNAUTHENTICATED,
    AppError,
)
from app.core.security import SCOPE_ACCESS, TokenExpired, TokenInvalid, decode_token
from app.models import AdminUser, Role, RolePermission
from app.models.enums import ActorType, AdminStatus, AuditAction, AuditResult, AuditTargetType

bearer_scheme = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def get_db(request: Request) -> Iterator[Session]:
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        yield db
    finally:
        db.close()


def get_current_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUser:
    """解析 Bearer access token，并实时校验账号状态与 auth_version。

    改密/禁用后 auth_version 变化 → 旧 token 立即失效。
    """
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise AppError(CODE_UNAUTHENTICATED, MSG_UNAUTHENTICATED, 401)

    settings = request.app.state.settings
    try:
        payload = decode_token(credentials.credentials, {SCOPE_ACCESS}, settings)
    except TokenExpired:
        raise AppError(CODE_UNAUTHENTICATED, MSG_SESSION_EXPIRED, 401) from None
    except TokenInvalid:
        raise AppError(CODE_UNAUTHENTICATED, MSG_UNAUTHENTICATED, 401) from None

    try:
        admin_id = int(str(payload["sub"]))
    except (TypeError, ValueError):
        raise AppError(CODE_UNAUTHENTICATED, MSG_UNAUTHENTICATED, 401) from None

    admin = db.get(AdminUser, admin_id)
    if admin is None:
        raise AppError(CODE_UNAUTHENTICATED, MSG_SESSION_EXPIRED, 401)
    if admin.auth_version != payload.get("pv"):
        raise AppError(CODE_UNAUTHENTICATED, MSG_SESSION_EXPIRED, 401)
    if admin.status != AdminStatus.ACTIVE:
        raise AppError(CODE_UNAUTHENTICATED, MSG_UNAUTHENTICATED, 401)
    return admin


def require_perm(permission_key: str) -> Callable[[Request, AdminUser, Session], AdminUser]:
    """接口级授权：`role.is_admin` 放行；否则要求权限键 ∈ 角色权限集合（每次实时查库）。

    未登记权限键的受保护路由禁止使用本依赖（键必须取自 `core/permissions.py` 常量）。
    """

    def dependency(
        request: Request,
        admin: Annotated[AdminUser, Depends(get_current_admin)],
        db: Annotated[Session, Depends(get_db)],
    ) -> AdminUser:
        role = db.get(Role, admin.role_id)
        if role is None:
            raise AppError(CODE_UNAUTHENTICATED, MSG_SESSION_EXPIRED, 401)
        if role.is_admin:
            return admin

        granted = set(
            db.scalars(
                select(RolePermission.permission_key).where(RolePermission.role_id == role.id)
            ).all()
        )
        if permission_key in granted:
            return admin

        # AC-33：拒绝留痕（含 actor、角色名、method、path；detail 只写原因码与资源，不写敏感内容）
        audit.record(
            request.app.state.session_factory,
            action=AuditAction.ACCESS_DENIED,
            actor_type=ActorType.ADMIN,
            actor_id=admin.id,
            actor_username=admin.username,
            target_type=AuditTargetType.PERMISSION,
            target_id=permission_key,
            result=AuditResult.FAIL,
            detail=audit.describe(
                reason="MISSING_PERMISSION",
                actor=admin.username,
                role=role.name,
                method=request.method,
                path=request.url.path,
                required=permission_key,
            ),
            ip=client_ip(request),
        )
        raise AppError(CODE_FORBIDDEN, MSG_FORBIDDEN, 403)

    return dependency
