"""种子幂等、Alembic 迁移、审计事件覆盖与敏感值不落审计、健康检查与 OpenAPI。"""

from __future__ import annotations

import base64

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from alembic import command
from app.core.config import Settings
from app.db.migrate import make_alembic_config
from app.db.seed import DEMO_ADMIN_PASSWORD
from app.db.session import build_engine, build_session_factory
from app.main import create_app
from app.models import AdminUser, AuditLog, Role
from app.models.enums import AuditAction
from tests import support
from tests.conftest import ADMIN_PASSWORD, TEST_PASSWORD

TEST_TOTP_KEY = base64.b64encode(b"unit-test-totp-enc-key-32-bytes!").decode("ascii")


def _bootstrap_settings(db_path: str, *, seed_demo: bool, rsa_pems: tuple[str, str]) -> Settings:
    return Settings(
        _env_file=None,
        DATABASE_URL=f"sqlite:///{db_path}",
        JWT_SECRET="unit-test-jwt-secret-with-enough-length-32",
        SEED_DEMO_ACCOUNTS=seed_demo,
        ARGON2_MEMORY_COST=8192,
        ARGON2_TIME_COST=1,
        ARGON2_PARALLELISM=1,
        TOTP_ENC_KEY=TEST_TOTP_KEY,
        RSA_PRIVATE_KEY_PEM=rsa_pems[0],
    )


# --------------------------------------------------------------------------- #
# 种子：空库启动迁移 + 幂等
# --------------------------------------------------------------------------- #
def test_seed_idempotent_with_lifespan(tmp_path, rsa_pems):
    settings = _bootstrap_settings(
        (tmp_path / "seed.db").as_posix(), seed_demo=True, rsa_pems=rsa_pems
    )
    for _ in range(2):  # 第二次启动不得重复建
        application = create_app(settings, run_lifespan=True)
        with TestClient(application) as client:
            assert client.get("/api/health").status_code == 200

    engine = build_engine(settings.DATABASE_URL)
    session_factory = build_session_factory(engine)
    with session_factory() as db:
        roles = db.scalars(select(Role)).all()
        assert len(roles) == 2
        assert sum(1 for role in roles if role.is_admin) == 1
        assert sum(1 for role in roles if role.is_default) == 1
        assert all(role.is_builtin for role in roles)
        admins = db.scalars(select(AdminUser)).all()
        assert len(admins) == 1
        assert admins[0].username == "admin"
        assert admins[0].password_hash.startswith("$argon2id$")
        assert admins[0].auth_version == 0
        assert admins[0].totp_secret is None
        assert admins[0].status == "ACTIVE"


def test_seed_demo_accounts_can_be_disabled(tmp_path, rsa_pems):
    settings = _bootstrap_settings(
        (tmp_path / "no-demo.db").as_posix(), seed_demo=False, rsa_pems=rsa_pems
    )
    application = create_app(settings, run_lifespan=True)
    with TestClient(application) as client:
        assert client.get("/api/health").status_code == 200
        resp = client.post(
            "/api/auth/login",
            json={"username": "admin", "credential": "AAAAAAAAAAAAAAAA"},
        )
        assert resp.status_code in (400, 401)

    engine = build_engine(settings.DATABASE_URL)
    session_factory = build_session_factory(engine)
    with session_factory() as db:
        assert len(db.scalars(select(Role)).all()) == 2
        assert db.scalars(select(AdminUser)).all() == []


# --------------------------------------------------------------------------- #
# Alembic：upgrade head / downgrade base
# --------------------------------------------------------------------------- #
def test_alembic_upgrade_and_downgrade(tmp_path):
    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    cfg = make_alembic_config(url)
    command.upgrade(cfg, "head")
    engine = build_engine(url)
    tables = set(inspect(engine).get_table_names())
    assert {"role", "role_permission", "admin_user", "audit_log", "alembic_version"} <= tables

    indexes = {index["name"] for index in inspect(engine).get_indexes("audit_log")}
    assert (
        {"ix_audit_log_created_at", "ix_audit_log_actor_username", "ix_audit_log_action"} <= indexes
    )
    assert inspect(engine).get_unique_constraints("admin_user")[0]["column_names"] == ["username"]

    command.downgrade(cfg, "base")
    tables_after = set(inspect(engine).get_table_names())
    assert not ({"role", "role_permission", "admin_user", "audit_log"} & tables_after)


# --------------------------------------------------------------------------- #
# 审计事件覆盖 spec §10 全表
# --------------------------------------------------------------------------- #
def test_audit_events_cover_spec_table(
    client, app, public_pem, base_data, admin_token, frozen_clock
):
    def headers(token: str) -> dict[str, str]:
        return support.auth_header(token)

    # TOTP 失败 + 首次绑定 + 登录成功（operator）
    start = support.post_login(client, public_pem, "operator", TEST_PASSWORD).json()["data"]
    secret = start["secret"]
    good_code = support.totp_code(secret)
    wrong_code = "000000" if good_code != "000000" else "111111"
    support.post_mfa(client, start["mfaToken"], wrong_code)
    verified = support.post_mfa(client, start["mfaToken"], good_code)
    assert verified.status_code == 200
    operator_token = verified.json()["data"]["accessToken"]

    # 越权 → ACCESS_DENIED
    assert client.get("/api/admins", headers=headers(operator_token)).status_code == 403

    # 连续 5 次错密码 → AUTH_LOGIN_FAILED + AUTH_LOGIN_LOCKED
    for _ in range(5):
        support.post_login(client, public_pem, "operator", "WrongPass1!")
    assert len(support.load_audits(app, "AUTH_LOGIN_LOCKED")) == 1

    operator_id = int(base_data["operator_id"])
    assert (
        client.post(f"/api/admins/{operator_id}/unlock", headers=headers(admin_token)).status_code
        == 200
    )

    # 角色：增 / 改 / 删
    role = client.post(
        "/api/roles", json={"name": "审计用角色", "permissions": []}, headers=headers(admin_token)
    ).json()["data"]
    assert (
        client.put(
            f"/api/roles/{role['id']}", json={"description": "改描述"}, headers=headers(admin_token)
        ).status_code
        == 200
    )
    assert (
        client.delete(f"/api/roles/{role['id']}", headers=headers(admin_token)).status_code == 200
    )

    # 管理员：增 / 改显示名 / 改绑角色 / 禁用 / 启用 / 重置密码 / 重置 TOTP / 删除
    created = client.post(
        "/api/admins",
        json={
            "username": "audit-target",
            "displayName": "审计对象",
            "passwordCipher": support.make_envelope(public_pem, "CREATE_ADMIN", "Str0ngPass2!"),
        },
        headers=headers(admin_token),
    )
    assert created.status_code == 200
    target_id = created.json()["data"]["id"]
    assert (
        client.put(
            f"/api/admins/{target_id}",
            json={"displayName": "审计对象改"},
            headers=headers(admin_token),
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/admins/{target_id}/role",
            json={"roleId": int(base_data["default_role_id"])},
            headers=headers(admin_token),
        ).status_code
        == 200
    )
    assert (
        client.post(f"/api/admins/{target_id}/disable", headers=headers(admin_token)).status_code
        == 200
    )
    assert (
        client.post(f"/api/admins/{target_id}/enable", headers=headers(admin_token)).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/admins/{target_id}/reset-password",
            json={
                "newPasswordCipher": support.make_envelope(
                    public_pem, "RESET_PASSWORD", "Str0ngPass3!"
                )
            },
            headers=headers(admin_token),
        ).status_code
        == 200
    )
    assert (
        client.post(f"/api/admins/{target_id}/reset-totp", headers=headers(admin_token)).status_code
        == 200
    )
    assert (
        client.delete(f"/api/admins/{target_id}", headers=headers(admin_token)).status_code == 200
    )

    # 自助改密（最后做：会使 admin_token 失效）
    changed = client.put(
        "/api/auth/me/password",
        json={
            "currentPasswordCipher": support.make_envelope(
                public_pem, "CHANGE_PASSWORD", ADMIN_PASSWORD
            ),
            "newPasswordCipher": support.make_envelope(
                public_pem, "CHANGE_PASSWORD", "BrandNewPass1"
            ),
        },
        headers=headers(admin_token),
    )
    assert changed.status_code == 200

    recorded = {row.action for row in support.load_audits(app)}
    # 001 覆盖的 19 个 action；002 新增的 13 个 action 由 test_002_* 覆盖
    expected = {
        "AUTH_LOGIN_FAILED",
        "AUTH_LOGIN_LOCKED",
        "AUTH_TOTP_FAILED",
        "AUTH_TOTP_ENROLLED",
        "AUTH_LOGIN_SUCCESS",
        "AUTH_PASSWORD_CHANGE",
        "ADMIN_CREATE",
        "ADMIN_UPDATE",
        "ADMIN_ROLE_CHANGE",
        "ADMIN_ENABLE",
        "ADMIN_DISABLE",
        "ADMIN_DELETE",
        "ADMIN_RESET_PASSWORD",
        "ADMIN_UNLOCK",
        "ADMIN_RESET_TOTP",
        "ROLE_CREATE",
        "ROLE_UPDATE",
        "ROLE_DELETE",
        "ACCESS_DENIED",
    }
    assert len(list(AuditAction)) == 40  # 004：33 → 40（新增策略 7 项）
    assert expected <= recorded, expected - recorded


# --------------------------------------------------------------------------- #
# 审计 detail 不含任何敏感值
# --------------------------------------------------------------------------- #
def test_audit_details_have_no_sensitive_values(
    client, app, public_pem, base_data, admin_token, frozen_clock
):
    start = support.post_login(client, public_pem, "operator", TEST_PASSWORD).json()["data"]
    secret = start["secret"]
    wrong_code = "000000" if support.totp_code(secret) != "000000" else "111111"
    support.post_mfa(client, start["mfaToken"], wrong_code)
    support.post_login(client, public_pem, "admin", "WrongPass1!")
    support.post_login(client, public_pem, "operator", TEST_PASSWORD)

    sensitive = {TEST_PASSWORD, ADMIN_PASSWORD, secret}
    with app.state.session_factory() as db:
        for row in db.scalars(select(AuditLog)).all():
            blob = f"{row.detail or ''}|{row.actor_username or ''}"
            for value in sensitive:
                assert value not in blob
            assert "v1:" not in blob
            assert "$argon2" not in blob
            assert "BEGIN RSA" not in blob and "BEGIN PRIVATE" not in blob


# --------------------------------------------------------------------------- #
# 健康检查与 OpenAPI 可用
# --------------------------------------------------------------------------- #
def test_health_and_openapi_available(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"code": 0, "message": "success", "data": {"status": "ok"}}

    spec_resp = client.get("/openapi.json")
    assert spec_resp.status_code == 200
    paths = spec_resp.json()["paths"]
    for path in (
        "/api/auth/public-key",
        "/api/auth/login",
        "/api/auth/mfa/verify",
        "/api/auth/me",
        "/api/auth/me/password",
        "/api/admins",
        "/api/admins/{id}",
        "/api/admins/{id}/role",
        "/api/admins/{id}/enable",
        "/api/admins/{id}/disable",
        "/api/admins/{id}/reset-password",
        "/api/admins/{id}/unlock",
        "/api/admins/{id}/reset-totp",
        "/api/roles",
        "/api/roles/{id}",
        "/api/permissions",
        "/api/health",
    ):
        assert path in paths, path
    assert client.get("/docs").status_code == 200


# --------------------------------------------------------------------------- #
# 种子账号可完成完整登录（端到端冒烟）
# --------------------------------------------------------------------------- #
def test_seeded_admin_can_complete_login_flow(tmp_path, rsa_pems):
    settings = _bootstrap_settings(
        (tmp_path / "flow.db").as_posix(), seed_demo=True, rsa_pems=rsa_pems
    )
    application = create_app(settings, run_lifespan=True)
    with TestClient(application) as client:
        login_resp = support.post_login(
            client, application.state.crypto.rsa.public_pem, "admin", DEMO_ADMIN_PASSWORD
        )
        assert login_resp.status_code == 200
        step = login_resp.json()["data"]
        assert step["step"] == "TOTP_SETUP"
        code = support.totp_code(step["secret"])
        verified = support.post_mfa(client, step["mfaToken"], code)
        assert verified.status_code == 200
        token = verified.json()["data"]["accessToken"]
        me = client.get("/api/auth/me", headers=support.auth_header(token)).json()["data"]
        assert me["user"]["role"]["isAdmin"] is True
        assert len(me["permissions"]) == 37  # 004：25 → 37（策略管理 12 项）
        assert me["user"]["totpBound"] is True
