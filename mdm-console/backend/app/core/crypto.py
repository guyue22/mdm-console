"""安全原语（唯一入口）：Argon2id 密码哈希、RSA-OAEP 密码信封、AES-256-GCM TOTP 密钥、Nonce 防重放。

红线（见 docs/development-standards.md §3.5）：
- 密码只经 PasswordHasher；信封只经 decrypt_credential；TOTP 密钥只经 TotpCipher。
- 任何失败一律 `AppError(1007)`，不泄露失败细节；不回显明文、密文、密钥。
- 日志中禁止出现密码、信封原文、TOTP 密钥、RSA 私钥。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import secrets
import threading
from dataclasses import dataclass
from enum import StrEnum

from argon2 import PasswordHasher as _Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core import config as config_module
from app.core.exceptions import CODE_CREDENTIAL_INVALID, MSG_CREDENTIAL_INVALID, AppError

logger = logging.getLogger(__name__)

# ---- 信封约束（spec §8.3） ----
ENVELOPE_ALGORITHM = "RSA-OAEP-256"  # 公开端点的算法标识（RSA-OAEP + MGF1-SHA256 + SHA-256）
CIPHERTEXT_MAX_CHARS = 512
PLAINTEXT_MAX_BYTES = 1024
NONCE_MIN_LEN = 16
NONCE_MAX_LEN = 64

# ---- TOTP 密文格式 ----
TOTP_CIPHER_PREFIX = "v1:"
TOTP_CIPHER_NONCE_BYTES = 12
TOTP_CIPHER_KEY_BYTES = 32

# ---- Nonce 存储容量 ----
NONCE_STORE_MAX_ITEMS = 100_000

# 开发默认 TOTP 加密密钥（仅本地演示；未配置 TOTP_ENC_KEY 时使用并在启动日志告警）
_DEV_TOTP_ENC_KEY_BYTES = hashlib.sha256(b"mdm-console-dev-totp-enc-key-v1").digest()


class PasswordPurpose(StrEnum):
    """密码信封用途（与接口一一对应，防跨接口重放）。"""

    LOGIN = "LOGIN"
    CREATE_ADMIN = "CREATE_ADMIN"
    RESET_PASSWORD = "RESET_PASSWORD"
    CHANGE_PASSWORD = "CHANGE_PASSWORD"


class CredentialInvalidError(Exception):
    """内部：信封某一环校验失败；对外统一转 1007。"""


class TotpCipherError(Exception):
    """TOTP 密文解密失败（调用方按「未绑定」处理）。"""


# --------------------------------------------------------------------------- #
# 密码哈希
# --------------------------------------------------------------------------- #
class PasswordHasher:
    """Argon2id 封装：hash / verify / dummy_verify（防用户名枚举的计时侧信道）。"""

    def __init__(
        self,
        *,
        time_cost: int = 3,
        memory_cost: int = 65536,
        parallelism: int = 4,
        hash_len: int = 32,
        salt_len: int = 16,
    ) -> None:
        self._hasher = _Argon2Hasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=hash_len,
            salt_len=salt_len,
        )
        # 启动时生成固定 dummy hash：用户名不存在时也做一次等价校验
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(24))

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return bool(self._hasher.verify(password_hash, password))
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
        except Exception:  # 防御：任何异常都视为校验不通过（不向上抛）
            logger.exception("password verify unexpected error")
            return False

    def dummy_verify(self, password: str) -> None:
        """做一次与真实校验等价开销的校验，返回值丢弃。"""
        self.verify(self._dummy_hash, password)


# --------------------------------------------------------------------------- #
# RSA 密钥环（密码信封）
# --------------------------------------------------------------------------- #
class RsaKeyring:
    """RSA 密钥环：`RSA_PRIVATE_KEY_PEM` 优先；未配置则启动生成（仅内存，重启轮换）。"""

    def __init__(
        self,
        private_pem: str | None = None,
        public_pem: str | None = None,
        bits: int = 2048,
    ) -> None:
        if private_pem:
            try:
                loaded = serialization.load_pem_private_key(
                    private_pem.encode(), password=None
                )
            except Exception as exc:
                raise ValueError("RSA_PRIVATE_KEY_PEM 不是合法的 PKCS#8 PEM 私钥") from exc
            if not isinstance(loaded, rsa.RSAPrivateKey):
                raise ValueError("RSA_PRIVATE_KEY_PEM 必须是 RSA 私钥")
            self._private_key = loaded
            public_key = loaded.public_key()
        else:
            self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
            public_key = self._private_key.public_key()

        if public_pem:
            try:
                loaded_pub = serialization.load_pem_public_key(public_pem.encode())
            except Exception as exc:
                raise ValueError("RSA_PUBLIC_KEY_PEM 不是合法的 SPKI PEM 公钥") from exc
            if not isinstance(loaded_pub, rsa.RSAPublicKey):
                raise ValueError("RSA_PUBLIC_KEY_PEM 必须是 RSA 公钥")
            public_key = loaded_pub

        self.public_key = public_key
        spki_der = public_key.public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        self.key_id = hashlib.sha256(spki_der).hexdigest()[:16]
        self.public_pem = public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")

    def decrypt(self, ciphertext: bytes) -> bytes:
        return self._private_key.decrypt(
            ciphertext,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )


# --------------------------------------------------------------------------- #
# Nonce 存储（一次性，TTL）
# --------------------------------------------------------------------------- #
class NonceStore:
    """内存一次性 nonce 存储：TTL 内不可复用；容量满时淘汰最早到期的条目。"""

    def __init__(self, ttl_seconds: int = 600, max_items: int = NONCE_STORE_MAX_ITEMS) -> None:
        self._ttl_ms = max(0, ttl_seconds) * 1000
        self._max_items = max_items
        self._lock = threading.Lock()
        self._expires: dict[str, int] = {}

    def _purge_locked(self, now_ms: int) -> None:
        expired = [key for key, exp in self._expires.items() if exp <= now_ms]
        for key in expired:
            del self._expires[key]

    def consume(self, nonce: str, now_ms: int) -> bool:
        """消费成功返回 True；已用过（重放）返回 False。"""
        with self._lock:
            self._purge_locked(now_ms)
            if nonce in self._expires:
                return False
            if len(self._expires) >= self._max_items:
                oldest_key = min(self._expires, key=self._expires.__getitem__)
                del self._expires[oldest_key]
            self._expires[nonce] = now_ms + self._ttl_ms
            return True


# --------------------------------------------------------------------------- #
# TOTP 密钥加密（AES-256-GCM）
# --------------------------------------------------------------------------- #
class TotpCipher:
    """TOTP 密钥加解密：密文格式 `v1:<base64(nonce(12) || ciphertext || tag(16))>`。"""

    def __init__(self, key_b64: str, *, allow_dev_default: bool = True) -> None:
        if not key_b64:
            if not allow_dev_default:
                raise ValueError("TOTP_ENC_KEY 未配置")
            logger.warning("TOTP_ENC_KEY 未配置，使用开发默认密钥（仅限本地演示，生产必须配置）")
            key_bytes = _DEV_TOTP_ENC_KEY_BYTES
        else:
            try:
                key_bytes = base64.b64decode(key_b64.encode("ascii"), validate=True)
            except (binascii.Error, ValueError, UnicodeEncodeError) as exc:
                raise ValueError("TOTP_ENC_KEY 必须是标准 Base64 文本") from exc
            if len(key_bytes) != TOTP_CIPHER_KEY_BYTES:
                raise ValueError("TOTP_ENC_KEY 解码后必须为 32 字节（AES-256）")
        self._aead = AESGCM(key_bytes)

    def encrypt(self, plaintext: str) -> str:
        nonce = secrets.token_bytes(TOTP_CIPHER_NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, plaintext.encode("utf-8"), None)
        return TOTP_CIPHER_PREFIX + base64.b64encode(nonce + sealed).decode("ascii")

    def decrypt(self, token: str) -> str:
        if not isinstance(token, str) or not token.startswith(TOTP_CIPHER_PREFIX):
            raise TotpCipherError("unsupported cipher format")
        body = token[len(TOTP_CIPHER_PREFIX) :]
        try:
            raw = base64.b64decode(body.encode("ascii"), validate=True)
        except (binascii.Error, ValueError, UnicodeEncodeError) as exc:
            raise TotpCipherError("invalid base64 payload") from exc
        if len(raw) <= TOTP_CIPHER_NONCE_BYTES:
            raise TotpCipherError("payload too short")
        nonce, sealed = raw[:TOTP_CIPHER_NONCE_BYTES], raw[TOTP_CIPHER_NONCE_BYTES:]
        try:
            plaintext = self._aead.decrypt(nonce, sealed, None)
        except Exception as exc:
            raise TotpCipherError("aead decrypt failed") from exc
        try:
            return plaintext.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TotpCipherError("plaintext not utf-8") from exc


# --------------------------------------------------------------------------- #
# mfaToken 一次性 jti + 尝试计数（内存；与 AppCrypto 同生命周期）
# --------------------------------------------------------------------------- #
class MfaTokenStore:
    """mfaToken 的 jti 一次性标记与失败计数（5 次错即作废）。"""

    def __init__(self, max_failures: int = 5) -> None:
        self._max_failures = max_failures
        self._lock = threading.Lock()
        self._used: dict[str, int] = {}
        self._failures: dict[str, int] = {}

    def is_used(self, jti: str, now_ms: int) -> bool:
        with self._lock:
            self._purge_locked(now_ms)
            return jti in self._used

    def mark_used(self, jti: str, expires_at_ms: int, now_ms: int) -> None:
        with self._lock:
            self._purge_locked(now_ms)
            self._used[jti] = expires_at_ms
            self._failures.pop(jti, None)

    def record_failure(self, jti: str, expires_at_ms: int, now_ms: int) -> int:
        """记一次验证码错误；达到上限时顺带作废该 jti。返回累计失败次数。"""
        with self._lock:
            self._purge_locked(now_ms)
            count = self._failures.get(jti, 0) + 1
            if count >= self._max_failures:
                self._used[jti] = expires_at_ms
                self._failures.pop(jti, None)
            else:
                self._failures[jti] = count
            return count

    def clear_failures(self, jti: str) -> None:
        with self._lock:
            self._failures.pop(jti, None)

    def _purge_locked(self, now_ms: int) -> None:
        expired = [key for key, exp in self._used.items() if exp <= now_ms]
        for key in expired:
            del self._used[key]


# --------------------------------------------------------------------------- #
# 容器
# --------------------------------------------------------------------------- #
@dataclass
class AppCrypto:
    rsa: RsaKeyring
    nonces: NonceStore
    totp: TotpCipher
    hasher: PasswordHasher
    mfa: MfaTokenStore
    skew_ms: int = 120_000


def build_app_crypto(settings: config_module.Settings | None = None) -> AppCrypto:
    """按 Settings 构建全部安全原语；非法配置抛 ValueError（启动失败）。"""
    settings = settings or config_module.get_settings()
    return AppCrypto(
        rsa=RsaKeyring(
            private_pem=settings.RSA_PRIVATE_KEY_PEM or None,
            public_pem=settings.RSA_PUBLIC_KEY_PEM or None,
            bits=settings.RSA_KEY_BITS,
        ),
        nonces=NonceStore(ttl_seconds=settings.CREDENTIAL_NONCE_TTL_SECONDS),
        totp=TotpCipher(settings.TOTP_ENC_KEY),
        hasher=PasswordHasher(
            time_cost=settings.ARGON2_TIME_COST,
            memory_cost=settings.ARGON2_MEMORY_COST,
            parallelism=settings.ARGON2_PARALLELISM,
        ),
        mfa=MfaTokenStore(),
        skew_ms=max(0, settings.CREDENTIAL_TS_SKEW_SECONDS) * 1000,
    )


# --------------------------------------------------------------------------- #
# 密码信封解密（唯一入口）
# --------------------------------------------------------------------------- #
def _fail() -> AppError:
    """信封类失败一律 400/1007；不泄露具体失败环节。"""
    return AppError(CODE_CREDENTIAL_INVALID, MSG_CREDENTIAL_INVALID, 400)


def decrypt_credential(
    crypto: AppCrypto,
    cipher: str,
    purpose: PasswordPurpose,
    now_ms: int,
) -> str:
    """校验并解开密码信封，返回明文密码。

    校验链（顺序即判定顺序，任一失败 → 1007）：
    长度上限 → 严格 Base64 → RSA-OAEP 解密 → 明文 ≤1024 字节 → JSON object →
    字段类型（purpose 匹配 / password 非空 / ts 数值 / nonce 长度）→ ts 在 ±skew 内 →
    nonce 一次性消费。
    """
    if not isinstance(cipher, str) or not cipher or len(cipher) > CIPHERTEXT_MAX_CHARS:
        raise _fail()
    try:
        ciphertext = base64.b64decode(cipher.encode("ascii"), validate=True)
    except (binascii.Error, ValueError, UnicodeEncodeError) as exc:
        raise _fail() from exc
    try:
        plaintext = crypto.rsa.decrypt(ciphertext)
    except Exception as exc:  # 解密失败（填充/长度/密钥不匹配）统一 1007
        raise _fail() from exc
    if len(plaintext) > PLAINTEXT_MAX_BYTES:
        raise _fail()
    try:
        payload = json.loads(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _fail() from exc
    if not isinstance(payload, dict):
        raise _fail()

    env_purpose = payload.get("purpose")
    password = payload.get("password")
    ts = payload.get("ts")
    nonce = payload.get("nonce")
    if not isinstance(env_purpose, str) or env_purpose != purpose.value:
        raise _fail()
    if not isinstance(password, str) or not password:
        raise _fail()
    if isinstance(ts, bool) or not isinstance(ts, int | float):
        raise _fail()
    if isinstance(nonce, str):
        if not (NONCE_MIN_LEN <= len(nonce) <= NONCE_MAX_LEN):
            raise _fail()
    else:
        raise _fail()

    skew_ms = crypto.skew_ms
    if abs(int(ts) - now_ms) > skew_ms:
        raise _fail()
    if not crypto.nonces.consume(nonce, now_ms):
        raise _fail()
    return password
