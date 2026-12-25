"""测试辅助（非 fixture 的纯函数）：RSA 密钥、密码信封、TOTP 验证码、造数、审计查询。"""

from __future__ import annotations

import base64
import json
import secrets
from datetime import datetime

import pyotp
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from sqlalchemy import select

from app.core import clock
from app.models import AdminUser, AuditLog, Role, RolePermission


# --------------------------------------------------------------------------- #
# RSA 与密码信封
# --------------------------------------------------------------------------- #
def generate_rsa_pem(bits: int = 2048) -> tuple[str, str]:
    """生成 (PKCS#8 私钥 PEM, SPKI 公钥 PEM)。"""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return private_pem, public_pem


def rsa_encrypt(public_pem: str, plaintext: bytes) -> str:
    key = serialization.load_pem_public_key(public_pem.encode("ascii"))
    ciphertext = key.encrypt(
        plaintext,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None
        ),
    )
    return base64.b64encode(ciphertext).decode("ascii")


def envelope_json(purpose: str, password: str, ts_ms: int, nonce: str) -> bytes:
    return json.dumps(
        {"purpose": purpose, "password": password, "ts": ts_ms, "nonce": nonce},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def make_envelope(
    public_pem: str,
    purpose: str,
    password: str,
    *,
    ts_ms: int | None = None,
    nonce: str | None = None,
) -> str:
    """标准信封：`{purpose, password, ts, nonce}` → RSA-OAEP-SHA256 → Base64。"""
    resolved_ts = clock.now_ms() if ts_ms is None else ts_ms
    resolved_nonce = nonce if nonce is not None else secrets.token_urlsafe(16)
    return rsa_encrypt(
        public_pem, envelope_json(purpose, password, resolved_ts, resolved_nonce)
    )


# --------------------------------------------------------------------------- #
# TOTP
# --------------------------------------------------------------------------- #
def totp_step(now_ms: int | None = None) -> int:
    current = clock.now_ms() if now_ms is None else now_ms
    return (current // 1000) // 30


def totp_code(secret: str, offset: int = 0, now_ms: int | None = None) -> str:
    step = totp_step(now_ms) + offset
    return pyotp.TOTP(secret).at(step * 30)


def new_totp_secret() -> str:
    return pyotp.random_base32()


# --------------------------------------------------------------------------- #
# 造数
# --------------------------------------------------------------------------- #
def create_role(
    app,
    *,
    name: str,
    is_admin: bool = False,
    is_default: bool = False,
    is_builtin: bool = False,
    permissions: tuple[str, ...] | list[str] = (),
    description: str | None = None,
) -> int:
    now = clock.now()
    with app.state.session_factory() as db:
        role = Role(
            name=name,
            description=description,
            is_builtin=is_builtin,
            is_admin=is_admin,
            is_default=is_default,
            created_at=now,
            updated_at=now,
        )
        db.add(role)
        db.flush()
        for key in permissions:
            db.add(RolePermission(role_id=role.id, permission_key=key))
        db.commit()
        return int(role.id)


def create_admin(
    app,
    *,
    username: str,
    password: str,
    role_id: int,
    display_name: str | None = None,
    status: str = "ACTIVE",
    totp_secret: str | None = None,
    totp_bound: bool = False,
) -> int:
    now = clock.now()
    crypto = app.state.crypto
    encrypted_secret = crypto.totp.encrypt(totp_secret) if totp_secret else None
    with app.state.session_factory() as db:
        admin = AdminUser(
            username=username,
            display_name=display_name or username,
            password_hash=crypto.hasher.hash(password),
            role_id=role_id,
            status=status,
            totp_secret=encrypted_secret,
            totp_bound_at=now if (totp_bound and encrypted_secret) else None,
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
        return int(admin.id)


def bind_totp(app, *, admin_id: int, secret: str) -> None:
    """把账号设为「已绑定 TOTP」（直接写库，用于不经过登录流程的用例）。"""
    with app.state.session_factory() as db:
        admin = db.get(AdminUser, admin_id)
        assert admin is not None
        admin.totp_secret = app.state.crypto.totp.encrypt(secret)
        admin.totp_bound_at = clock.now()
        admin.last_totp_step = None
        db.commit()


def get_admin(app, admin_id: int) -> AdminUser:
    with app.state.session_factory() as db:
        admin = db.get(AdminUser, admin_id)
        assert admin is not None
        return admin


def get_role(app, role_id: int) -> Role:
    with app.state.session_factory() as db:
        role = db.get(Role, role_id)
        assert role is not None
        return role


def load_audits(app, action: str | None = None) -> list[AuditLog]:
    with app.state.session_factory() as db:
        stmt = select(AuditLog).order_by(AuditLog.id.asc())
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        return list(db.scalars(stmt).all())


# --------------------------------------------------------------------------- #
# 登录辅助
# --------------------------------------------------------------------------- #
def post_login(client, public_pem: str, username: str, password: str, **kwargs):
    envelope = make_envelope(public_pem, "LOGIN", password, **kwargs)
    return client.post("/api/auth/login", json={"username": username, "credential": envelope})


def post_mfa(client, mfa_token: str, code: str):
    return client.post("/api/auth/mfa/verify", json={"mfaToken": mfa_token, "code": code})


def full_login(
    client,
    public_pem: str,
    username: str,
    password: str,
    *,
    secret: str | None = None,
    offset: int = 0,
) -> tuple[dict, str]:
    """完整两步登录；返回 (最终响应 data, totp secret)。

    - 未绑定账号：登录返回 TOTP_SETUP，用返回的 secret 生成验证码。
    - 已绑定账号：传入 secret，用 offset 指定验证码步长（相对当前步）。
    """
    login_resp = post_login(client, public_pem, username, password)
    assert login_resp.status_code == 200, login_resp.text
    step_data = login_resp.json()["data"]
    resolved_secret = step_data.get("secret") or secret
    assert resolved_secret, "已绑定账号需传入 secret"
    code = totp_code(resolved_secret, offset=offset)
    verify_resp = post_mfa(client, step_data["mfaToken"], code)
    assert verify_resp.status_code == 200, verify_resp.text
    return verify_resp.json()["data"], resolved_secret


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def freeze_ms() -> int:
    """当前真实毫秒时间戳（供冻结时钟 fixture 起始值）。"""
    return int(datetime.now().timestamp() * 1000)
