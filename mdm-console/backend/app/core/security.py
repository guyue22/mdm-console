"""JWT：HS256；access（8h 默认）与 mfa（5 分钟默认，一次性）。

payload：`{sub, pv, scope, exp, iat, jti}`；**不携带角色与权限**（每次请求实时查库）。
scope：`access` / `mfa_setup` / `mfa_verify`。
"""

from __future__ import annotations

import time
import uuid

import jwt

from app.core.config import Settings

SCOPE_ACCESS = "access"
SCOPE_MFA_SETUP = "mfa_setup"
SCOPE_MFA_VERIFY = "mfa_verify"
ALGORITHM = "HS256"


class TokenError(Exception):
    """token 校验失败的基类。"""


class TokenExpired(TokenError):
    """签名有效但已过期。"""


class TokenInvalid(TokenError):
    """签名无效 / 结构异常 / scope 不匹配 / 缺少声明。"""


def _now_s(now_s: int | None) -> int:
    return int(time.time()) if now_s is None else int(now_s)


def _encode(payload: dict[str, object], settings: Settings) -> str:
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


def create_access_token(
    admin_id: int,
    auth_version: int,
    settings: Settings,
    *,
    now_s: int | None = None,
    expires_in: int | None = None,
) -> str:
    issued_at = _now_s(now_s)
    ttl = settings.access_token_expire_seconds if expires_in is None else int(expires_in)
    payload: dict[str, object] = {
        "sub": str(admin_id),
        "pv": int(auth_version),
        "scope": SCOPE_ACCESS,
        "iat": issued_at,
        "exp": issued_at + ttl,
        "jti": uuid.uuid4().hex,
    }
    return _encode(payload, settings)


def create_mfa_token(
    admin_id: int,
    auth_version: int,
    scope: str,
    settings: Settings,
    *,
    now_s: int | None = None,
    expires_in: int | None = None,
) -> str:
    if scope not in (SCOPE_MFA_SETUP, SCOPE_MFA_VERIFY):
        raise ValueError("scope 必须是 mfa_setup 或 mfa_verify")
    issued_at = _now_s(now_s)
    ttl = settings.MFA_TOKEN_EXPIRE_SECONDS if expires_in is None else int(expires_in)
    payload: dict[str, object] = {
        "sub": str(admin_id),
        "pv": int(auth_version),
        "scope": scope,
        "iat": issued_at,
        "exp": issued_at + ttl,
        "jti": uuid.uuid4().hex,
    }
    return _encode(payload, settings)


def decode_token(token: str, expected_scopes: set[str], settings: Settings) -> dict[str, object]:
    """校验签名 / 过期 / 必需声明 / scope；失败抛 TokenExpired 或 TokenInvalid。"""
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[ALGORITHM],
            options={
                "require": ["exp", "iat", "sub", "scope", "pv", "jti"],
                "verify_signature": True,
                "verify_exp": True,
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpired("token expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenInvalid("token invalid") from exc
    if payload.get("scope") not in expected_scopes:
        raise TokenInvalid("scope mismatch")
    if not isinstance(payload.get("pv"), int) or not isinstance(payload.get("sub"), str):
        raise TokenInvalid("payload malformed")
    return payload
