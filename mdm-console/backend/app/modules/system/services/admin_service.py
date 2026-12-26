"""管理员管理服务（AC-23~AC-34）：列表/新增/改显示名/改绑角色/启停/删除/重置密码/解锁/重置 TOTP。

保护规则（spec §6）：不可操作自己；不可使系统失去最后一个 ACTIVE 的「管理员」角色账号；
禁用/删除/重置密码/改密才 `auth_version+1`（改绑角色即时生效、不吊销 token）。
"""

from __future__ import annotations

import logging

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.core import clock
from app.core.crypto import AppCrypto, PasswordPurpose, decrypt_credential
from app.core.exceptions import (
    CODE_BUSINESS,
    CODE_CONFLICT,
    CODE_NOT_FOUND,
    MSG_ADMIN_NOT_FOUND,
    MSG_CANNOT_CHANGE_OWN_ROLE,
    MSG_CANNOT_OPERATE_SELF,
    MSG_LAST_ADMIN_PROTECTED,
    MSG_ROLE_NOT_FOUND,
    MSG_USERNAME_EXISTS,
    AppError,
)
from app.models import AdminUser, Role
from app.models.enums import ActorType, AdminStatus, AuditAction, AuditResult, AuditTargetType
from app.modules.auth.password_policy import validate_password
from app.modules.auth.service import is_totp_bound, role_brief
from app.modules.system.schemas.admin import (
    AdminItem,
    CreateAdminRequest,
    ResetPasswordRequest,
    UpdateAdminRequest,
)

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# 组装与查询工具
# --------------------------------------------------------------------------- #
def admin_item(crypto: AppCrypto, admin: AdminUser, role: Role) -> AdminItem:
    now = clock.now()
    is_locked = bool(admin.locked_until is not None and admin.locked_until > now)
    return AdminItem(
        id=admin.id,
        username=admin.username,
        display_name=admin.display_name,
        role=role_brief(role),
        status=str(admin.status),
        is_locked=is_locked,
        locked_until=clock.to_iso(admin.locked_until) if is_locked else None,
        totp_bound=is_totp_bound(crypto, admin),
        last_login_at=clock.to_iso(admin.last_login_at),
        created_at=clock.to_iso(admin.created_at) or "",
    )


def _role_of(db: Session, admin: AdminUser) -> Role:
    role = db.get(Role, admin.role_id)
    if role is None:
        raise AppError(CODE_NOT_FOUND, MSG_ROLE_NOT_FOUND, 404)
    return role


def _active_admin_role_count(db: Session) -> int:
    """系统内 ACTIVE 且角色为「管理员」的账号数（实时统计，不缓存）。"""
    count = db.scalar(
        select(func.count())
        .select_from(AdminUser)
        .join(Role, Role.id == AdminUser.role_id)
        .where(AdminUser.status == AdminStatus.ACTIVE, Role.is_admin.is_(True))
    )
    return int(count or 0)


def _audit_admin(
    session_factory: sessionmaker[Session],
    *,
    action: AuditAction,
    actor: AdminUser,
    target: AdminUser | None,
    result: AuditResult,
    detail: str | None,
    ip: str | None,
    target_id: int | None = None,
) -> None:
    resolved_id = target.id if target is not None else target_id
    audit.record(
        session_factory,
        action=action,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.ADMIN if resolved_id is not None else None,
        target_id=str(resolved_id) if resolved_id is not None else None,
        result=result,
        detail=detail,
        ip=ip,
    )


def _is_last_admin_target(db: Session, target: AdminUser, target_role: Role) -> bool:
    """目标是否为「系统里最后一个 ACTIVE 管理员角色账号」。"""
    if target.status != AdminStatus.ACTIVE or not target_role.is_admin:
        return False
    return _active_admin_role_count(db) <= 1


# --------------------------------------------------------------------------- #
# 列表（AC-23）
# --------------------------------------------------------------------------- #
def list_admins(
    db: Session,
    *,
    crypto: AppCrypto,
    page: int,
    size: int,
    keyword: str | None,
) -> dict[str, object]:
    conditions = []
    if keyword:
        pattern = keyword
        conditions.append(
            or_(
                AdminUser.username.icontains(pattern, autoescape=True),
                AdminUser.display_name.icontains(pattern, autoescape=True),
            )
        )
    count_stmt = select(func.count()).select_from(AdminUser)
    list_stmt = select(AdminUser).order_by(AdminUser.id.asc())
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        list_stmt = list_stmt.where(condition)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(list_stmt.offset((page - 1) * size).limit(size)).all()
    roles = {role.id: role for role in db.scalars(select(Role)).all()}
    items = [
        admin_item(crypto, admin, roles[admin.role_id])
        for admin in rows
        if admin.role_id in roles
    ]
    return {"items": items, "total": total, "page": page, "size": size}


# --------------------------------------------------------------------------- #
# 新增（AC-25、AC-42）
# --------------------------------------------------------------------------- #
def create_admin(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    payload: CreateAdminRequest,
) -> AdminItem:
    now = clock.now()
    now_ms = clock.now_ms()

    password = decrypt_credential(
        crypto, payload.password_cipher, PasswordPurpose.CREATE_ADMIN, now_ms
    )
    validate_password(password, username=payload.username, field="password")

    if db.scalar(select(AdminUser).where(AdminUser.username == payload.username)) is not None:
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_CREATE,
            actor=actor,
            target=None,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="USERNAME_EXISTS", username=payload.username),
            ip=ip,
        )
        raise AppError(CODE_CONFLICT, MSG_USERNAME_EXISTS, 409)

    if payload.role_id is not None:
        role = db.get(Role, payload.role_id)
    else:
        # AC-42：未指定角色 → 绑定唯一默认角色
        role = db.scalar(select(Role).where(Role.is_default.is_(True)))
    if role is None:
        raise AppError(CODE_NOT_FOUND, MSG_ROLE_NOT_FOUND, 404)

    admin = AdminUser(
        username=payload.username,
        display_name=payload.display_name,
        password_hash=crypto.hasher.hash(password),
        role_id=role.id,
        status=AdminStatus.ACTIVE,
        totp_secret=None,
        totp_bound_at=None,
        last_totp_step=None,
        failed_login_count=0,
        locked_until=None,
        auth_version=0,
        last_login_at=None,
        created_at=now,
        updated_at=now,
    )
    db.add(admin)
    db.commit()

    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_CREATE,
        actor=actor,
        target=admin,
        result=AuditResult.SUCCESS,
        detail=audit.describe(username=admin.username, roleId=role.id),
        ip=ip,
    )
    logger.info("admin created: id=%s by=%s", admin.id, actor.id)
    return admin_item(crypto, admin, role)


# --------------------------------------------------------------------------- #
# 改显示名（AC-26）
# --------------------------------------------------------------------------- #
def update_admin(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
    payload: UpdateAdminRequest,
) -> AdminItem:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)
    target.display_name = payload.display_name
    target.updated_at = clock.now()
    db.commit()
    role = _role_of(db, target)
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_UPDATE,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(displayName=payload.display_name),
        ip=ip,
    )
    return admin_item(crypto, target, role)


# --------------------------------------------------------------------------- #
# 改绑角色（AC-27）
# --------------------------------------------------------------------------- #
def change_admin_role(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
    role_id: int,
) -> AdminItem:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)

    if target.id == actor.id:
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_ROLE_CHANGE,
            actor=actor,
            target=target,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="SELF_ROLE_CHANGE_FORBIDDEN"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_CANNOT_CHANGE_OWN_ROLE, 400)

    new_role = db.get(Role, role_id)
    if new_role is None:
        raise AppError(CODE_NOT_FOUND, MSG_ROLE_NOT_FOUND, 404)

    old_role = _role_of(db, target)
    if not new_role.is_admin and _is_last_admin_target(db, target, old_role):
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_ROLE_CHANGE,
            actor=actor,
            target=target,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="LAST_ADMIN_PROTECTED"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_LAST_ADMIN_PROTECTED, 400)

    target.role_id = new_role.id
    target.updated_at = clock.now()
    db.commit()
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_ROLE_CHANGE,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(fromRole=old_role.id, toRole=new_role.id),
        ip=ip,
    )
    logger.info("admin role changed: id=%s by=%s", target.id, actor.id)
    return admin_item(crypto, target, new_role)


# --------------------------------------------------------------------------- #
# 启用 / 禁用（AC-28、AC-29）
# --------------------------------------------------------------------------- #
def enable_admin(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
) -> AdminItem:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)
    role = _role_of(db, target)
    changed = target.status != AdminStatus.ACTIVE
    if changed:
        target.status = AdminStatus.ACTIVE
        target.updated_at = clock.now()
        db.commit()
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_ENABLE,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(changed=changed),
        ip=ip,
    )
    return admin_item(crypto, target, role)


def disable_admin(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
) -> AdminItem:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)
    if target.id == actor.id:
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_DISABLE,
            actor=actor,
            target=target,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="SELF_DISABLE_FORBIDDEN"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_CANNOT_OPERATE_SELF, 400)

    role = _role_of(db, target)
    if _is_last_admin_target(db, target, role):
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_DISABLE,
            actor=actor,
            target=target,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="LAST_ADMIN_PROTECTED"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_LAST_ADMIN_PROTECTED, 400)

    changed = target.status != AdminStatus.DISABLED
    if changed:
        target.status = AdminStatus.DISABLED
        target.auth_version = (target.auth_version or 0) + 1  # 已签发 token 立即失效
        target.updated_at = clock.now()
        db.commit()
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_DISABLE,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(changed=changed, authVersion=target.auth_version),
        ip=ip,
    )
    logger.info("admin disabled: id=%s by=%s", target.id, actor.id)
    return admin_item(crypto, target, role)


# --------------------------------------------------------------------------- #
# 删除（AC-33）
# --------------------------------------------------------------------------- #
def delete_admin(
    db: Session,
    *,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
) -> None:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)
    if target.id == actor.id:
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_DELETE,
            actor=actor,
            target=target,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="SELF_DELETE_FORBIDDEN"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_CANNOT_OPERATE_SELF, 400)

    role = _role_of(db, target)
    if _is_last_admin_target(db, target, role):
        _audit_admin(
            session_factory,
            action=AuditAction.ADMIN_DELETE,
            actor=actor,
            target=target,
            result=AuditResult.FAIL,
            detail=audit.describe(reason="LAST_ADMIN_PROTECTED"),
            ip=ip,
        )
        raise AppError(CODE_BUSINESS, MSG_LAST_ADMIN_PROTECTED, 400)

    target_id = target.id
    target_username = target.username
    db.delete(target)
    db.commit()
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_DELETE,
        actor=actor,
        target=None,
        target_id=target_id,
        result=AuditResult.SUCCESS,
        detail=audit.describe(username=target_username),
        ip=ip,
    )
    logger.info("admin deleted: id=%s by=%s", target_id, actor.id)


# --------------------------------------------------------------------------- #
# 重置密码（AC-30）
# --------------------------------------------------------------------------- #
def reset_password(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
    payload: ResetPasswordRequest,
) -> AdminItem:
    now_ms = clock.now_ms()
    new_password = decrypt_credential(
        crypto, payload.new_password_cipher, PasswordPurpose.RESET_PASSWORD, now_ms
    )
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)

    validate_password(new_password, username=target.username, field="newPassword")

    target.password_hash = crypto.hasher.hash(new_password)
    target.auth_version = (target.auth_version or 0) + 1
    # 重置密码附带解锁 + 清失败计数；TOTP 绑定不变（AC-30）
    target.failed_login_count = 0
    target.locked_until = None
    target.updated_at = clock.now()
    db.commit()

    role = _role_of(db, target)
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_RESET_PASSWORD,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(authVersion=target.auth_version),
        ip=ip,
    )
    logger.info("admin password reset: id=%s by=%s", target.id, actor.id)
    return admin_item(crypto, target, role)


# --------------------------------------------------------------------------- #
# 解锁（AC-31）
# --------------------------------------------------------------------------- #
def unlock_admin(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
) -> AdminItem:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)
    changed = target.locked_until is not None or (target.failed_login_count or 0) > 0
    target.failed_login_count = 0
    target.locked_until = None
    if changed:
        target.updated_at = clock.now()
    db.commit()

    role = _role_of(db, target)
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_UNLOCK,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(changed=changed),
        ip=ip,
    )
    return admin_item(crypto, target, role)


# --------------------------------------------------------------------------- #
# 重置 TOTP（AC-32）
# --------------------------------------------------------------------------- #
def reset_totp(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser,
    admin_id: int,
) -> AdminItem:
    target = db.get(AdminUser, admin_id)
    if target is None:
        raise AppError(CODE_NOT_FOUND, MSG_ADMIN_NOT_FOUND, 404)
    target.totp_secret = None
    target.totp_bound_at = None
    target.last_totp_step = None
    target.updated_at = clock.now()
    db.commit()

    role = _role_of(db, target)
    _audit_admin(
        session_factory,
        action=AuditAction.ADMIN_RESET_TOTP,
        actor=actor,
        target=target,
        result=AuditResult.SUCCESS,
        detail=audit.describe(totpBound=False),
        ip=ip,
    )
    logger.info("admin totp reset: id=%s by=%s", target.id, actor.id)
    return admin_item(crypto, target, role)
