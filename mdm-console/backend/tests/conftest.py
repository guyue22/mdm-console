"""pytest fixtures：临时 SQLite、独立 app 实例、固定 RSA 密钥对、冻结时钟、基础造数。"""

from __future__ import annotations

import base64
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.core import clock
from app.core.config import Settings
from app.core.permissions import P_GET_ROLES
from app.main import create_app
from app.models import Base
from tests import support

TEST_PASSWORD = "Passw0rd!23"
ADMIN_PASSWORD = "RootPass!23"


@pytest.fixture(scope="session")
def rsa_pems() -> tuple[str, str]:
    """整轮测试共用一套 2048 位 RSA 密钥对（避免每个用例重新生成）。"""
    return support.generate_rsa_pem()


@pytest.fixture
def settings(tmp_path, rsa_pems) -> Settings:
    return Settings(
        _env_file=None,
        DATABASE_URL=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        JWT_SECRET="unit-test-jwt-secret-with-enough-length-32",
        ACCESS_TOKEN_EXPIRE_MINUTES=480,
        MFA_TOKEN_EXPIRE_SECONDS=300,
        SEED_DEMO_ACCOUNTS=False,
        ARGON2_MEMORY_COST=8192,
        ARGON2_TIME_COST=1,
        ARGON2_PARALLELISM=1,
        TOTP_ENC_KEY=base64.b64encode(b"unit-test-totp-enc-key-32-bytes!").decode(),
        RSA_PRIVATE_KEY_PEM=rsa_pems[0],
        RSA_PUBLIC_KEY_PEM="",
        CREDENTIAL_TS_SKEW_SECONDS=120,
        CREDENTIAL_NONCE_TTL_SECONDS=600,
    )


@pytest.fixture
def app(settings: Settings, tmp_path):
    application = create_app(settings, run_lifespan=False)
    Base.metadata.create_all(application.state.engine)
    return application


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def public_pem(app) -> str:
    return app.state.crypto.rsa.public_pem


@pytest.fixture
def frozen_clock(monkeypatch) -> dict[str, int]:
    """冻结时间（毫秒）；用例可改 `state["ms"]` 做时间旅行（不改真实系统时间、不 sleep）。"""
    state = {"ms": int(time.time() * 1000)}

    def fake_now_ms() -> int:
        return state["ms"]

    def fake_now() -> datetime:
        return datetime.fromtimestamp(state["ms"] / 1000, UTC).replace(tzinfo=None)

    monkeypatch.setattr(clock, "now_ms", fake_now_ms)
    monkeypatch.setattr(clock, "now", fake_now)
    return state


@pytest.fixture
def base_data(app, frozen_clock) -> dict[str, object]:
    """标准基础数据：内置「管理员」+「默认角色」+ 普通「操作员」（含 GET /api/roles）+ 两个账号。"""
    admin_role_id = support.create_role(
        app, name="管理员", is_admin=True, is_builtin=True
    )
    default_role_id = support.create_role(
        app, name="默认角色", is_default=True, is_builtin=True
    )
    operator_role_id = support.create_role(
        app, name="操作员", permissions=(P_GET_ROLES,)
    )
    secret = support.new_totp_secret()
    admin_id = support.create_admin(
        app,
        username="admin",
        password=ADMIN_PASSWORD,
        role_id=admin_role_id,
        totp_secret=secret,
        totp_bound=True,
    )
    operator_id = support.create_admin(
        app, username="operator", password=TEST_PASSWORD, role_id=operator_role_id
    )
    return {
        "admin_role_id": admin_role_id,
        "default_role_id": default_role_id,
        "operator_role_id": operator_role_id,
        "admin_id": admin_id,
        "operator_id": operator_id,
        "admin_username": "admin",
        "admin_password": ADMIN_PASSWORD,
        "admin_totp_secret": secret,
        "operator_username": "operator",
        "operator_password": TEST_PASSWORD,
    }


@pytest.fixture
def admin_token(client, public_pem, base_data) -> str:
    """管理员（已绑定 TOTP）完整登录后的 access token。"""
    data, _ = support.full_login(
        client,
        public_pem,
        str(base_data["admin_username"]),
        str(base_data["admin_password"]),
        secret=str(base_data["admin_totp_secret"]),
    )
    return str(data["accessToken"])
