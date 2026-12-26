"""认证路由（薄壳）：public-key / login / mfa-verify / me / me-password。

公开端点：`GET /api/auth/public-key`、`POST /api/auth/login`、`POST /api/auth/mfa/verify`
（以上不进权限目录）。
基础端点：`GET /api/auth/me`、`PUT /api/auth/me/password`（登录即可，不绑定权限）。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.crypto import ENVELOPE_ALGORITHM, AppCrypto
from app.core.deps import client_ip, get_current_admin, get_db
from app.core.response import ok
from app.models import AdminUser
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import ChangePasswordRequest, LoginRequest, MfaVerifyRequest

router = APIRouter(tags=["auth"])


@router.get("/api/auth/public-key")
def get_public_key(request: Request, response: Response) -> dict[str, Any]:
    """AC-43：返回当前 RSA 公钥（SPKI PEM）与 keyId；`Cache-Control: no-store`。"""
    crypto: AppCrypto = request.app.state.crypto
    response.headers["Cache-Control"] = "no-store"
    return ok(
        {
            "keyId": crypto.rsa.key_id,
            "algorithm": ENVELOPE_ALGORITHM,
            "publicKey": crypto.rsa.public_pem,
        }
    )


@router.post("/api/auth/login")
def login(
    body: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-01~AC-07、AC-09、AC-10：密码步骤；返回 TOTP_SETUP 或 TOTP_REQUIRED。"""
    state = request.app.state
    data = auth_service.login(
        db,
        crypto=state.crypto,
        settings=state.settings,
        session_factory=state.session_factory,
        ip=client_ip(request),
        username=body.username,
        credential=body.credential,
    )
    return ok(data)


@router.post("/api/auth/mfa/verify")
def mfa_verify(
    body: MfaVerifyRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-08、AC-11~AC-17：校验 TOTP 验证码，成功返回 accessToken 与用户信息。"""
    state = request.app.state
    data = auth_service.mfa_verify(
        db,
        crypto=state.crypto,
        settings=state.settings,
        session_factory=state.session_factory,
        ip=client_ip(request),
        mfa_token=body.mfa_token,
        code=body.code,
    )
    return ok(data)


@router.get("/api/auth/me")
def me(
    request: Request,
    admin: Annotated[AdminUser, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-21：当前登录用户 + 角色 + 权限键（无任何敏感字段）。"""
    state = request.app.state
    return ok(auth_service.build_me(db, crypto=state.crypto, admin=admin))


@router.put("/api/auth/me/password")
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    admin: Annotated[AdminUser, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-18~AC-20：自助改密（两个信封各自独立 nonce）；成功后 auth_version+1（旧 token 失效）。"""
    state = request.app.state
    data = auth_service.change_password(
        db,
        crypto=state.crypto,
        session_factory=state.session_factory,
        ip=client_ip(request),
        admin=admin,
        current_password_cipher=body.current_password_cipher,
        new_password_cipher=body.new_password_cipher,
    )
    return ok(data)
