"""角色管理服务（AC-35~AC-42）：列表/新增/修改/删除 + 内置角色保护 + 唯一默认角色。"""

from __future__ import annotations

import logging

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.core import clock
from app.core.exceptions import (
    CODE_BUSINESS,
    CODE_CONFLICT,
    CODE_NOT_FOUND,
    CODE_VALIDATION,
    MSG_ROLE_ADMIN_IMMUTABLE,
    MSG_ROLE_BUILTIN_UNDELETABLE,
    MSG_ROLE_IN_USE,
    MSG_ROLE_NAME_EXISTS,
    MSG_ROLE_NOT_FOUND,
    MSG_UNKNOWN_PERMISSION,
    MSG_VALIDATION,
    AppError,
)
from app.core.permissions import all_keys, is_known_key, ordered_keys
from app.models import AdminUser, Role, RolePermission
from app.models.enums import ActorType, AuditAction, AuditResult, AuditTargetType
from app.modules.system.schemas.role import RoleCreateRequest, RoleItem, RoleUpdateRequest

logger = logging.getLogger(__name__)


def _role_item(db: Session, role: Role) -> RoleItem:
    if role.is_admin:
        permissions = list(all_keys())
    else:
        rows = db.scalars(
            select(RolePermission.permission_key).where(RolePermission.role_id == role.id)
        ).all()
        permissions = ordered_keys(set(rows))
    member_count = (
        db.scalar(select(func.count()).select_from(AdminUser).where(AdminUser.role_id == role.id))
        or 0
    )
    return RoleItem(
        id=role.id,
        name=role.name,
        description=role.description,
        is_builtin=bool(role.is_builtin),
        is_admin=bool(role.is_admin),
        is_default=bool(role.is_default),
        permissions=permissions,
        member_count=int(member_count),
        created_at=clock.to_iso(role.created_at) or "",
        updated_at=clock.to_iso(role.updated_at) or "",
    )


def _validate_permission_keys(keys: list[str]) -> list[str]:
    unknown = [key for key in keys if not is_known_key(key)]
    if unknown:
        raise AppError(
            CODE_VALIDATION,
            MSG_VALIDATION,
            422,
            {"errors": [{"field": "permissions", "message": MSG_UNKNOWN_PERMISSION}]},
        )
    return list(dict.fromkeys(keys))


def _audit_role(
    session_factory: sessionmaker[Session],
    *,
    action: AuditAction,
    actor: AdminUser,
    role_id: int | None,
    result: AuditResult,
    detail: str | None,
    ip: str | None,
) -> None:
    audit.record(
        session_factory,
        action=action,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.ROLE,
        target_id=str(role_id) if role_id is not None else None,
        result=result,
        detail=detail,
        ip=ip,
    )


def list_roles(db: Session) -> list[RoleItem]:
    roles = db.scalars(select(Role).order_by(Role.id.asc())).all()
    return [_role_item(db, role) for role in roles]


def create_role(
    db: Session,
    *,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    payload: RoleCreateRequest,
) -> RoleItem:
    now = clock.now()
    keys = _validate_permission_keys(payload.permissions or [])

    existing = db.scalar(select(Role).where(Role.name == payload.name))
    if existing is not None:
        _audit_role(
            session_factory,
            action=AuditAction.ROLE_CREATE,
            actor=actor,
            role_id=None,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="NAME_EXISTS", name=payload.name),
            ip=ip,
        )
        raise AppError(CODE_CONFLICT, MSG_ROLE_NAME_EXISTS, 409)

    role = Role(
        name=payload.name,
        description=payload.description or None,
        is_builtin=False,
        is_admin=False,
        is_default=False,
        created_at=now,
        updated_at=now,
    )
    db.add(role)
    db.flush()
    for key in keys:
        db.add(RolePermission(role_id=role.id, permission_key=key))
    db.commit()

    _audit_role(
        session_factory,
        action=AuditAction.ROLE_CREATE,
        actor=actor,
        role_id=role.id,
        result=AuditResult.SUCCESS,
        detail=audit.describe(name=role.name, permissions=len(keys)),
        ip=ip,
    )
    logger.info("role created: id=%s by=%s", role.id, actor.id)
    return _role_item(db, role)


def update_role(
    db: Session,
    *,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    role_id: int,
    payload: RoleUpdateRequest,
) -> RoleItem:
    now = clock.now()
    role = db.get(Role, role_id)
    if role is None:
        raise AppError(CODE_NOT_FOUND, MSG_ROLE_NOT_FOUND, 404)

    if role.is_admin:
        # 内置管理员角色不可修改（AC-38）
        _audit_role(
            session_factory,
            action=AuditAction.ROLE_UPDATE,
            actor=actor,
            role_id=role.id,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="BUILTIN_ADMIN_IMMUTABLE"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_ROLE_ADMIN_IMMUTABLE, 400)

    if payload.name is not None and payload.name != role.name:
        duplicate = db.scalar(select(Role).where(Role.name == payload.name, Role.id != role.id))
        if duplicate is not None:
            _audit_role(
                session_factory,
                action=AuditAction.ROLE_UPDATE,
                actor=actor,
                role_id=role.id,
                result=AuditResult.FAIL,
                detail=audit.describe(reason="NAME_EXISTS", name=payload.name),
                ip=ip,
            )
            raise AppError(CODE_CONFLICT, MSG_ROLE_NAME_EXISTS, 409)
        role.name = payload.name

    if payload.description is not None:
        role.description = payload.description or None

    key_count: int | None = None
    if payload.permissions is not None:
        keys = _validate_permission_keys(payload.permissions)
        db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        for key in keys:
            db.add(RolePermission(role_id=role.id, permission_key=key))
        key_count = len(keys)

    role.updated_at = now
    db.commit()

    _audit_role(
        session_factory,
        action=AuditAction.ROLE_UPDATE,
        actor=actor,
        role_id=role.id,
        result=AuditResult.SUCCESS,
        detail=audit.describe(name=role.name, permissions=key_count),
        ip=ip,
    )
    logger.info("role updated: id=%s by=%s", role.id, actor.id)
    return _role_item(db, role)


def delete_role(
    db: Session,
    *,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    role_id: int,
) -> None:
    role = db.get(Role, role_id)
    if role is None:
        raise AppError(CODE_NOT_FOUND, MSG_ROLE_NOT_FOUND, 404)

    if role.is_builtin:
        # 内置角色不可删除（AC-40）
        _audit_role(
            session_factory,
            action=AuditAction.ROLE_DELETE,
            actor=actor,
            role_id=role.id,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="BUILTIN_ROLE_UNDELETABLE", name=role.name),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_ROLE_BUILTIN_UNDELETABLE, 400)

    member_count = (
        db.scalar(select(func.count()).select_from(AdminUser).where(AdminUser.role_id == role.id))
        or 0
    )
    if member_count > 0:
        _audit_role(
            session_factory,
            action=AuditAction.ROLE_DELETE,
            actor=actor,
            role_id=role.id,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="ROLE_IN_USE", members=int(member_count)),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_ROLE_IN_USE, 400)

    role_name = role.name
    db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    db.delete(role)
    db.commit()

    _audit_role(
        session_factory,
        action=AuditAction.ROLE_DELETE,
        actor=actor,
        role_id=role_id,
        result=AuditResult.SUCCESS,
        detail=audit.describe(name=role_name),
        ip=ip,
    )
    logger.info("role deleted: id=%s by=%s", role_id, actor.id)
