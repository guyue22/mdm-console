"""认证服务：登录（密码步骤）、TOTP 验证/绑定、/me 组装、自助改密。

全部业务规则在 service；路由只做参数绑定与响应封装。
安全红线：不打印/不审计密码、信封原文、验证码、TOTP 密钥、token。
"""

from __future__ import annotations

import logging
from datetime import timedelta
from urllib.parse import quote

import pyotp
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.core import clock
from app.core.config import Settings
from app.core.constants import (
    LOCK_DURATION_MINUTES,
    MAX_FAILED_LOGIN_ATTEMPTS,
    TOTP_ALGORITHM,
    TOTP_DIGITS,
    TOTP_DRIFT_STEPS,
    TOTP_ISSUER,
    TOTP_PERIOD_SECONDS,
)
from app.core.crypto import (
    AppCrypto,
    PasswordPurpose,
    TotpCipherError,
    decrypt_credential,
)
from app.core.exceptions import (
    CODE_BUSINESS,
    CODE_UNAUTHENTICATED,
    MSG_ACCOUNT_DISABLED,
    MSG_BAD_CREDENTIALS,
    MSG_CURRENT_PASSWORD_WRONG,
    MSG_MFA_INVALID,
    MSG_TOTP_FAILED,
    AppError,
)
from app.core.permissions import all_keys, ordered_keys
from app.core.security import (
    SCOPE_MFA_SETUP,
    SCOPE_MFA_VERIFY,
    TokenExpired,
    TokenInvalid,
    create_access_token,
    create_mfa_token,
    decode_token,
)
from app.models import AdminUser, Role, RolePermission
from app.models.enums import ActorType, AdminStatus, AuditAction, AuditResult, AuditTargetType
from app.modules.auth.password_policy import validate_password
from app.modules.auth.schemas import MeResponse, RoleBrief, UserItem

logger = logging.getLogger(__name__)

STEP_TOTP_SETUP = "TOTP_SETUP"
STEP_TOTP_REQUIRED = "TOTP_REQUIRED"


# --------------------------------------------------------------------------- #
# 输出组装
# --------------------------------------------------------------------------- #
def role_brief(role: Role) -> RoleBrief:
    return RoleBrief(
        id=role.id,
        name=role.name,
        is_admin=bool(role.is_admin),
        is_default=bool(role.is_default),
    )


def is_totp_bound(crypto: AppCrypto, admin: AdminUser) -> bool:
    """已绑定 = totp_bound_at 非空 且 密钥密文能解开（解不开按「未绑定」处理，见 AC-53）。"""
    if admin.totp_bound_at is None or not admin.totp_secret:
        return False
    try:
        crypto.totp.decrypt(admin.totp_secret)
    except TotpCipherError:
        logger.warning("totp secret unreadable, treat as unbound: admin_id=%s", admin.id)
        return False
    return True


def user_item(crypto: AppCrypto, admin: AdminUser, role: Role) -> UserItem:
    return UserItem(
        id=admin.id,
        username=admin.username,
        display_name=admin.display_name,
        role=role_brief(role),
        totp_bound=is_totp_bound(crypto, admin),
        last_login_at=clock.to_iso(admin.last_login_at),
    )


def otpauth_uri(username: str, secret: str) -> str:
    label = f"{quote(TOTP_ISSUER, safe='')}:{quote(username, safe='')}"
    issuer = quote(TOTP_ISSUER, safe="")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={issuer}"
        f"&algorithm={TOTP_ALGORITHM}&digits={TOTP_DIGITS}&period={TOTP_PERIOD_SECONDS}"
    )


def permissions_of(db: Session, role: Role) -> list[str]:
    """角色拥有的权限键：管理员角色返回全部；否则实时查库并按目录顺序输出。"""
    if role.is_admin:
        return list(all_keys())
    rows = db.scalars(
        select(RolePermission.permission_key).where(RolePermission.role_id == role.id)
    ).all()
    return ordered_keys(set(rows))


def _audit_login_failed(
    session_factory: sessionmaker[Session],
    *,
    ip: str | None,
    username: str,
    admin: AdminUser | None,
    reason: str,
    attempts: int | None = None,
) -> None:
    audit.record(
        session_factory,
        action=AuditAction.AUTH_LOGIN_FAILED,
        actor_type=ActorType.ADMIN if admin is not None else ActorType.ANONYMOUS,
        actor_id=admin.id if admin is not None else None,
        actor_username=admin.username if admin is not None else username,
        target_type=AuditTargetType.ADMIN if admin is not None else None,
        target_id=str(admin.id) if admin is not None else None,
        result=AuditResult.FAIL,
        detail=audit.describe(reason=reason, attempts=attempts),
        ip=ip,
    )


# --------------------------------------------------------------------------- #
# 登录（密码步骤）
# --------------------------------------------------------------------------- #
def login(
    db: Session,
    *,
    crypto: AppCrypto,
    settings: Settings,
    session_factory: sessionmaker[Session],
    ip: str | None,
    username: str,
    credential: str,
) -> dict[str, object]:
    """AC-01~AC-07、AC-09、AC-10：密码步骤；成功返回下一步（TOTP_SETUP / TOTP_REQUIRED）。"""
    now_ms = clock.now_ms()
    now = clock.now()

    try:
        password = decrypt_credential(crypto, credential, PasswordPurpose.LOGIN, now_ms)
    except AppError:
        # AC-45：信封非法 → 1007，不计失败次数，写审计 reason=INVALID_CREDENTIAL
        _audit_login_failed(
            session_factory, ip=ip, username=username, admin=None, reason="INVALID_CREDENTIAL"
        )
        raise

    admin = db.scalar(select(AdminUser).where(AdminUser.username == username))
    if admin is None:
        # 用户名不存在：dummy Argon2id，响应与密码错一致（防枚举 / 计时侧信道）
        crypto.hasher.dummy_verify(password)
        _audit_login_failed(
            session_factory, ip=ip, username=username, admin=None, reason="BAD_CREDENTIALS"
        )
        raise AppError(CODE_UNAUTHENTICATED, MSG_BAD_CREDENTIALS, 401)

    # AC-05：锁定期内一律拒绝（口令正确也同文案），不累加计数、不延长锁定
    if admin.locked_until is not None and admin.locked_until > now:
        crypto.hasher.verify(admin.password_hash, password)
        _audit_login_failed(
            session_factory, ip=ip, username=admin.username, admin=admin, reason="ACCOUNT_LOCKED"
        )
        raise AppError(CODE_UNAUTHENTICATED, MSG_BAD_CREDENTIALS, 401)

    # AC-06：锁定期已到期 → 自动解除，计数清零后按正常流程处理
    if admin.locked_until is not None and admin.locked_until <= now:
        admin.locked_until = None
        admin.failed_login_count = 0

    if not crypto.hasher.verify(admin.password_hash, password):
        admin.failed_login_count = (admin.failed_login_count or 0) + 1
        locked_now = admin.failed_login_count >= MAX_FAILED_LOGIN_ATTEMPTS
        if locked_now:
            admin.locked_until = now + timedelta(minutes=LOCK_DURATION_MINUTES)
        admin.updated_at = now
        db.commit()
        _audit_login_failed(
            session_factory,
            ip=ip,
            username=admin.username,
            admin=admin,
            reason="BAD_CREDENTIALS",
            attempts=admin.failed_login_count,
        )
        if locked_now:
            audit.record(
                session_factory,
                action=AuditAction.AUTH_LOGIN_LOCKED,
                actor_type=ActorType.ADMIN,
                actor_id=admin.id,
                actor_username=admin.username,
                target_type=AuditTargetType.ADMIN,
                target_id=str(admin.id),
                result=AuditResult.FAIL,
                detail=audit.describe(
                    reason="BAD_CREDENTIALS",
                    attempts=admin.failed_login_count,
                    lockedMinutes=LOCK_DURATION_MINUTES,
                ),
                ip=ip,
            )
        raise AppError(CODE_UNAUTHENTICATED, MSG_BAD_CREDENTIALS, 401)

    # 密码正确但账号被禁用 → 明确文案（AC-07）
    if admin.status == AdminStatus.DISABLED:
        admin.updated_at = now
        db.commit()
        _audit_login_failed(
            session_factory,
            ip=ip,
            username=admin.username,
            admin=admin,
            reason="ACCOUNT_DISABLED",
        )
        raise AppError(CODE_UNAUTHENTICATED, MSG_ACCOUNT_DISABLED, 401)

    # 密码步骤成功：失败计数清零
    admin.failed_login_count = 0
    admin.locked_until = None
    admin.updated_at = now

    if is_totp_bound(crypto, admin):
        mfa_token = create_mfa_token(admin.id, admin.auth_version, SCOPE_MFA_VERIFY, settings)
        db.commit()
        logger.info("login password ok, totp required: admin_id=%s", admin.id)
        return {
            "step": STEP_TOTP_REQUIRED,
            "mfaToken": mfa_token,
            "expiresIn": settings.MFA_TOKEN_EXPIRE_SECONDS,
        }

    # AC-09 / AC-10：未绑定（或密钥解不开）→ 生成新密钥，AES-GCM 密文落库，bound_at 保持 NULL
    secret = pyotp.random_base32()
    admin.totp_secret = crypto.totp.encrypt(secret)
    admin.totp_bound_at = None
    admin.last_totp_step = None
    mfa_token = create_mfa_token(admin.id, admin.auth_version, SCOPE_MFA_SETUP, settings)
    db.commit()
    logger.info("login password ok, totp setup required: admin_id=%s", admin.id)
    return {
        "step": STEP_TOTP_SETUP,
        "mfaToken": mfa_token,
        "expiresIn": settings.MFA_TOKEN_EXPIRE_SECONDS,
        "otpauthUri": otpauth_uri(admin.username, secret),
        "secret": secret,
    }


# --------------------------------------------------------------------------- #
# TOTP 验证（两步登录第二步）
# --------------------------------------------------------------------------- #
def _match_totp_step(secret: str, code: str, step_now: int, last_step: int | None) -> int | None:
    """在 ±1 步内匹配验证码；要求匹配步严格大于 last_step（防同码重放）。"""
    totp = pyotp.TOTP(secret)
    for candidate in range(step_now - TOTP_DRIFT_STEPS, step_now + TOTP_DRIFT_STEPS + 1):
        if last_step is not None and candidate <= last_step:
            continue
        if totp.at(candidate * TOTP_PERIOD_SECONDS) == code:
            return candidate
    return None


def mfa_verify(
    db: Session,
    *,
    crypto: AppCrypto,
    settings: Settings,
    session_factory: sessionmaker[Session],
    ip: str | None,
    mfa_token: str,
    code: str,
) -> dict[str, object]:
    """AC-08、AC-11~AC-17：mfaToken 一次性 + TOTP 校验 + 绑定/登录审计。"""
    now_ms = clock.now_ms()
    now = clock.now()

    try:
        payload = decode_token(mfa_token, {SCOPE_MFA_SETUP, SCOPE_MFA_VERIFY}, settings)
    except (TokenExpired, TokenInvalid):
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401) from None

    jti = str(payload["jti"])
    scope = str(payload["scope"])
    expires_at_ms = int(payload["exp"]) * 1000

    if crypto.mfa.is_used(jti, now_ms):
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)

    admin = db.get(AdminUser, int(str(payload["sub"])))
    if admin is None or admin.auth_version != payload.get("pv"):
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)
    if admin.status != AdminStatus.ACTIVE:
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)

    secret: str | None = None
    if admin.totp_secret:
        try:
            secret = crypto.totp.decrypt(admin.totp_secret)
        except TotpCipherError:
            secret = None
    if secret is None:
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)
    if scope == SCOPE_MFA_VERIFY and admin.totp_bound_at is None:
        # VERIFY 态要求已绑定
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)

    step_now = (now_ms // 1000) // TOTP_PERIOD_SECONDS
    matched_step = _match_totp_step(secret, code, step_now, admin.last_totp_step)

    actor_type = ActorType.ADMIN if scope == SCOPE_MFA_VERIFY else ActorType.ANONYMOUS

    if matched_step is None:
        # AC-15：同一 mfaToken 连续 5 次错 → 该 token 作废（第 6 次起文案变为「验证已失效」）
        attempts = crypto.mfa.record_failure(jti, expires_at_ms, now_ms)
        audit.record(
            session_factory,
            action=AuditAction.AUTH_TOTP_FAILED,
            actor_type=actor_type,
            actor_id=admin.id if actor_type == ActorType.ADMIN else None,
            actor_username=admin.username,
            target_type=AuditTargetType.ADMIN,
            target_id=str(admin.id),
            result=AuditResult.FAIL,
            detail=audit.describe(reason="INVALID_CODE", attempts=attempts),
            ip=ip,
        )
        raise AppError(CODE_UNAUTHENTICATED, MSG_TOTP_FAILED, 401)

    # 成功：mfaToken 一次性作废（AC-14）+ 记录步长（防同码重放，AC-16）
    crypto.mfa.mark_used(jti, expires_at_ms, now_ms)
    admin.last_totp_step = matched_step
    admin.last_login_at = now
    admin.updated_at = now

    if scope == SCOPE_MFA_SETUP:
        # AC-11：首次绑定成功才写 totp_bound_at
        admin.totp_bound_at = now
        db.commit()
        audit.record(
            session_factory,
            action=AuditAction.AUTH_TOTP_ENROLLED,
            actor_type=ActorType.ADMIN,
            actor_id=admin.id,
            actor_username=admin.username,
            target_type=AuditTargetType.ADMIN,
            target_id=str(admin.id),
            result=AuditResult.SUCCESS,
            detail=audit.describe(step=matched_step),
            ip=ip,
        )
    else:
        db.commit()

    audit.record(
        session_factory,
        action=AuditAction.AUTH_LOGIN_SUCCESS,
        actor_type=ActorType.ADMIN,
        actor_id=admin.id,
        actor_username=admin.username,
        target_type=AuditTargetType.ADMIN,
        target_id=str(admin.id),
        result=AuditResult.SUCCESS,
        detail=audit.describe(scope=scope),
        ip=ip,
    )

    role = db.get(Role, admin.role_id)
    if role is None:  # 数据完整性兜底：角色外键受保护，正常不会发生
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)

    access_token = create_access_token(admin.id, admin.auth_version, settings)
    logger.info("login success: admin_id=%s scope=%s", admin.id, scope)
    return {
        "accessToken": access_token,
        "tokenType": "Bearer",
        "expiresIn": settings.access_token_expire_seconds,
        "user": user_item(crypto, admin, role),
    }


# --------------------------------------------------------------------------- #
# /api/auth/me
# --------------------------------------------------------------------------- #
def build_me(db: Session, *, crypto: AppCrypto, admin: AdminUser) -> MeResponse:
    role = db.get(Role, admin.role_id)
    if role is None:
        raise AppError(CODE_UNAUTHENTICATED, MSG_MFA_INVALID, 401)
    return MeResponse(user=user_item(crypto, admin, role), permissions=permissions_of(db, role))


# --------------------------------------------------------------------------- #
# 自助改密（AC-18~AC-20）
# --------------------------------------------------------------------------- #
def change_password(
    db: Session,
    *,
    crypto: AppCrypto,
    session_factory: sessionmaker[Session],
    ip: str | None,
    admin: AdminUser,
    current_password_cipher: str,
    new_password_cipher: str,
) -> dict[str, object]:
    """先校验当前密码信封 → 再校验新密码信封（各自独立 nonce）→ 旧密码比对 → 规则 → 更新。"""
    now_ms = clock.now_ms()
    now = clock.now()

    current = decrypt_credential(
        crypto, current_password_cipher, PasswordPurpose.CHANGE_PASSWORD, now_ms
    )
    new_password = decrypt_credential(
        crypto, new_password_cipher, PasswordPurpose.CHANGE_PASSWORD, now_ms
    )

    if not crypto.hasher.verify(admin.password_hash, current):
        raise AppError(CODE_BUSINESS, MSG_CURRENT_PASSWORD_WRONG, 400)

    validate_password(
        new_password,
        username=admin.username,
        field="newPassword",
        old_password=current,
    )

    admin.password_hash = crypto.hasher.hash(new_password)
    admin.auth_version = (admin.auth_version or 0) + 1
    admin.updated_at = now
    db.commit()
    audit.record(
        session_factory,
        action=AuditAction.AUTH_PASSWORD_CHANGE,
        actor_type=ActorType.ADMIN,
        actor_id=admin.id,
        actor_username=admin.username,
        target_type=AuditTargetType.ADMIN,
        target_id=str(admin.id),
        result=AuditResult.SUCCESS,
        detail=audit.describe(authVersion=admin.auth_version),
        ip=ip,
    )
    return {"changed": True}


__all__ = [
    "STEP_TOTP_REQUIRED",
    "STEP_TOTP_SETUP",
    "build_me",
    "change_password",
    "is_totp_bound",
    "login",
    "mfa_verify",
    "otpauth_uri",
    "permissions_of",
    "role_brief",
    "user_item",
]
