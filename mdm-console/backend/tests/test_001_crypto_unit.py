"""AC-43~AC-45、AC-47、AC-51、AC-53、AC-54：安全原语与密钥配置。"""

from __future__ import annotations

import base64
import hashlib
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select

from app.core.config import Settings
from app.core.crypto import (
    AppCrypto,
    NonceStore,
    PasswordPurpose,
    TotpCipher,
    TotpCipherError,
    build_app_crypto,
    decrypt_credential,
)
from app.core.exceptions import CODE_CREDENTIAL_INVALID, MSG_CREDENTIAL_INVALID, AppError
from app.main import create_app
from app.models import AdminUser
from tests import support
from tests.conftest import TEST_PASSWORD


# --------------------------------------------------------------------------- #
# AC-43 公开端点返回可用公钥
# --------------------------------------------------------------------------- #
def test_ac43_public_key_endpoint(client):
    resp = client.get("/api/auth/public-key")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["algorithm"] == "RSA-OAEP-256"
    assert data["publicKey"].startswith("-----BEGIN PUBLIC KEY-----")
    assert resp.headers["cache-control"] == "no-store"
    assert "BEGIN PRIVATE KEY" not in resp.text

    pub = serialization.load_pem_public_key(data["publicKey"].encode("ascii"))
    der = pub.public_bytes(encoding=Encoding.DER, format=PublicFormat.SubjectPublicKeyInfo)
    assert data["keyId"] == hashlib.sha256(der).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# AC-45 信封校验链（单元级：逐条非法输入 → 1007）
# --------------------------------------------------------------------------- #
def test_ac45_envelope_invalid_branches_raise_1007(app, public_pem, frozen_clock):
    crypto: AppCrypto = app.state.crypto
    now_ms = frozen_clock["ms"]

    def encrypt(plaintext: bytes) -> str:
        return support.rsa_encrypt(public_pem, plaintext)

    bad_ciphers = [
        "not-base64!!",  # 非 Base64
        base64.b64encode(b"not-an-rsa-ciphertext").decode(),  # 解密失败
        encrypt(b"[1,2,3]"),  # 非对象
        encrypt(b"{not-json}"),  # 非 JSON
        encrypt(
            json.dumps({"purpose": "LOGIN", "password": "x", "ts": now_ms}).encode()
        ),  # 缺 nonce
        encrypt(
            json.dumps(
                {"purpose": "LOGIN", "password": "x", "ts": now_ms, "nonce": "short"}
            ).encode()
        ),
        encrypt(
            json.dumps(
                {
                    "purpose": "LOGIN",
                    "password": "x",
                    "ts": now_ms - 121_000,
                    "nonce": "n" * 16,
                }
            ).encode()
        ),  # ts 超出 ±120s
        encrypt(
            json.dumps(
                {"purpose": "LOGIN", "password": "", "ts": now_ms, "nonce": "n" * 16}
            ).encode()
        ),  # password 为空
        encrypt(
            json.dumps(
                {"purpose": "LOGIN", "password": "x", "ts": str(now_ms), "nonce": "n" * 16}
            ).encode()
        ),  # ts 类型错误
        encrypt(
            json.dumps(
                {
                    "purpose": "LOGIN",
                    "password": "x",
                    "ts": now_ms,
                    "nonce": "n" * 65,
                }
            ).encode()
        ),  # nonce 过长
    ]
    for cipher in bad_ciphers:
        with pytest.raises(AppError) as exc_info:
            decrypt_credential(crypto, cipher, PasswordPurpose.LOGIN, now_ms)
        assert exc_info.value.code == CODE_CREDENTIAL_INVALID
        assert exc_info.value.message == MSG_CREDENTIAL_INVALID
        assert exc_info.value.http_status == 400


def test_ac44_valid_envelope_roundtrip(app, public_pem, frozen_clock):
    crypto: AppCrypto = app.state.crypto
    cipher = support.make_envelope(public_pem, "LOGIN", "GoodPass1!")
    plain = decrypt_credential(crypto, cipher, PasswordPurpose.LOGIN, frozen_clock["ms"])
    assert plain == "GoodPass1!"


# --------------------------------------------------------------------------- #
# AC-45 超长密文被拒（信封长度上限）
# --------------------------------------------------------------------------- #
def test_ac45_oversized_cipher_rejected(client, app, public_pem, frozen_clock):
    oversized = base64.b64encode(b"\x00" * 600).decode("ascii")
    assert len(oversized) > 512
    resp = client.post("/api/auth/login", json={"username": "admin", "credential": oversized})
    assert resp.status_code == 400
    assert resp.json()["code"] == CODE_CREDENTIAL_INVALID

    crypto: AppCrypto = app.state.crypto
    with pytest.raises(AppError) as exc_info:
        decrypt_credential(crypto, oversized, PasswordPurpose.LOGIN, frozen_clock["ms"])
    assert exc_info.value.code == CODE_CREDENTIAL_INVALID


# --------------------------------------------------------------------------- #
# AC-51 Argon2id 默认参数格式
# --------------------------------------------------------------------------- #
def test_ac51_argon2id_default_params_format():
    from app.core.crypto import PasswordHasher

    defaults = Settings(_env_file=None)
    assert (
        defaults.ARGON2_MEMORY_COST,
        defaults.ARGON2_TIME_COST,
        defaults.ARGON2_PARALLELISM,
    ) == (65536, 3, 4)

    hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
    encoded = hasher.hash("AnyPassw0rd!")
    assert encoded.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert hasher.verify(encoded, "AnyPassw0rd!") is True
    assert hasher.verify(encoded, "WrongPassw0rd!") is False


# --------------------------------------------------------------------------- #
# AC-53 TOTP 密钥只以 AES-256-GCM 密文落库
# --------------------------------------------------------------------------- #
def test_ac53_totp_secret_encrypted_not_plaintext(client, app, base_data, public_pem):
    data, secret = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    assert data["user"]["totpBound"] is True

    admin = support.get_admin(app, int(base_data["operator_id"]))
    assert admin.totp_secret is not None
    assert admin.totp_secret.startswith("v1:")
    assert secret not in admin.totp_secret

    with app.state.session_factory() as db:
        for row in db.scalars(select(AdminUser)).all():
            assert secret not in f"{row.password_hash}|{row.totp_secret}"

    cipher: TotpCipher = app.state.crypto.totp
    token = cipher.encrypt("JBSWY3DPEHPK3PXP")
    assert token.startswith("v1:")
    assert cipher.decrypt(token) == "JBSWY3DPEHPK3PXP"
    raw = base64.b64decode(token[3:])
    assert len(raw) == 12 + len(b"JBSWY3DPEHPK3PXP") + 16

    tampered = "v1:" + base64.b64encode(raw[:-1] + bytes([raw[-1] ^ 0xFF])).decode("ascii")
    with pytest.raises(TotpCipherError):
        cipher.decrypt(tampered)
    with pytest.raises(TotpCipherError):
        cipher.decrypt("v2:" + token[3:])


# --------------------------------------------------------------------------- #
# AC-53 密钥解不开 → 视为未绑定（重新走 TOTP_SETUP）
# --------------------------------------------------------------------------- #
def test_ac53_unreadable_totp_secret_treated_as_unbound(client, app, base_data, public_pem):
    secret = "JBSWY3DPEHPK3PXP"
    support.bind_totp(app, admin_id=int(base_data["operator_id"]), secret=secret)

    rotated = TotpCipher(base64.b64encode(b"r" * 32).decode("ascii"))
    with app.state.session_factory() as db:
        row = db.get(AdminUser, int(base_data["operator_id"]))
        assert row is not None
        row.totp_secret = rotated.encrypt(secret)
        db.commit()

    resp = support.post_login(client, public_pem, "operator", TEST_PASSWORD)
    assert resp.status_code == 200
    assert resp.json()["data"]["step"] == "TOTP_SETUP"


# --------------------------------------------------------------------------- #
# AC-54 密钥来自环境变量；非法配置启动失败
# --------------------------------------------------------------------------- #
def test_ac54_keys_from_env(monkeypatch, tmp_path, rsa_pems):
    private_pem, public_pem = rsa_pems
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'env.db').as_posix()}")
    monkeypatch.setenv("JWT_SECRET", "env-provided-secret")
    monkeypatch.setenv("RSA_PRIVATE_KEY_PEM", private_pem)
    monkeypatch.setenv("TOTP_ENC_KEY", base64.b64encode(b"e" * 32).decode("ascii"))

    from_env = Settings(_env_file=None)
    assert from_env.JWT_SECRET == "env-provided-secret"
    assert private_pem == from_env.RSA_PRIVATE_KEY_PEM

    crypto = build_app_crypto(from_env)
    assert crypto.rsa.public_pem == public_pem

    with pytest.raises(ValueError):
        build_app_crypto(
            Settings(_env_file=None, RSA_PRIVATE_KEY_PEM="-----BEGIN PRIVATE KEY-----\nx")
        )
    with pytest.raises(ValueError):
        build_app_crypto(Settings(_env_file=None, TOTP_ENC_KEY=base64.b64encode(b"short").decode()))
    with pytest.raises(ValueError):
        build_app_crypto(Settings(_env_file=None, TOTP_ENC_KEY="not-base64!!"))
    with pytest.raises(ValueError):
        create_app(Settings(_env_file=None, RSA_PRIVATE_KEY_PEM="broken-pem"), run_lifespan=False)

    # 未配置私钥 → 启动生成（仅内存），keyId 随机制不同
    generated = build_app_crypto(
        Settings(_env_file=None, RSA_PRIVATE_KEY_PEM="", TOTP_ENC_KEY="")
    )
    assert generated.rsa.public_pem.startswith("-----BEGIN PUBLIC KEY-----")
    assert generated.rsa.key_id != crypto.rsa.key_id


# --------------------------------------------------------------------------- #
# AC-47 nonce 存储 TTL（10 分钟）与容量淘汰
# --------------------------------------------------------------------------- #
def test_ac47_nonce_store_ttl_and_capacity():
    store = NonceStore(ttl_seconds=10, max_items=2)
    assert store.consume("a" * 16, 0) is True
    assert store.consume("a" * 16, 1_000) is False  # 重放
    assert store.consume("b" * 16, 1_000) is True
    assert store.consume("c" * 16, 1_000) is True  # 容量满 → 淘汰最早到期项
    assert store.consume("a" * 16, 11_000) is True  # a 已过期被清理
