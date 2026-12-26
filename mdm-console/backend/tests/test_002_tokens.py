"""002 AC-01~AC-10：注册令牌管理、派生状态、审计与权限。"""

from __future__ import annotations

import hashlib

from sqlalchemy import select

from app.models import EnrollmentToken, EnrollmentTokenGroup
from app.modules.device.device_auth import hash_token
from tests import support, support_002
from tests.conftest import TEST_PASSWORD

NEW_TOKEN_MSG = "注册令牌无效或已过期"


def test_ac01_create_enrollment_token_one_time_plaintext(
    client, app, base_data, admin_token, frozen_clock
):
    group = support_002.create_group(client, admin_token, name="预绑组")
    token = support_002.create_token(
        client, admin_token, name="一次性令牌", expires_in_minutes=30, max_uses=1,
        group_ids=[group["id"]],
    )
    plaintext = token["token"]
    assert len(plaintext) >= 40
    assert token["status"] == "ACTIVE"
    assert token["usedCount"] == 0
    assert token["maxUses"] == 1
    assert token["groupIds"] == [group["id"]]
    assert token["expiresAt"].endswith("Z")

    with app.state.session_factory() as db:
        row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.name == "一次性令牌"))
        assert row is not None
        assert row.token_hash == hash_token(plaintext)
        assert len(row.token_hash) == 64
        assert row.token_hash == hashlib.sha256(plaintext.encode()).hexdigest()
        assert db.scalars(
            select(EnrollmentTokenGroup.group_id).where(EnrollmentTokenGroup.token_id == row.id)
        ).all() == [group["id"]]


def test_ac02_db_and_list_hide_plaintext_and_hash(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="脱敏令牌")
    plaintext = token["token"]
    assert plaintext not in support_002.db_bytes(app).decode("utf-8", errors="ignore")

    resp = client.get("/api/enrollment-tokens", headers=support_002.h(admin_token))
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) == 1
    item = items[0]
    assert "token" not in item and "tokenHash" not in item
    assert plaintext not in resp.text
    assert item["status"] == "ACTIVE" and item["usedCount"] == 0


def test_ac03_token_list_derived_status(client, app, base_data, admin_token, frozen_clock):
    g1 = support_002.create_group(client, admin_token, name="状态组A")
    g2 = support_002.create_group(client, admin_token, name="状态组B")
    active = support_002.create_token(
        client,
        admin_token,
        name="状态-ACTIVE",
        expires_in_minutes=120,
        group_ids=[g1["id"], g2["id"]],
    )
    exhausted = support_002.create_token(client, admin_token, name="状态-EXHAUSTED", max_uses=1)
    assert support_002.register(client, exhausted["token"], "st-exh").status_code == 200
    expired = support_002.create_token(
        client, admin_token, name="状态-EXPIRED", expires_in_minutes=1
    )
    frozen_clock["ms"] += 61 * 60 * 1000
    revoked = support_002.create_token(client, admin_token, name="状态-REVOKED")
    assert client.post(
        f"/api/enrollment-tokens/{revoked['id']}/revoke", headers=support_002.h(admin_token)
    ).status_code == 200

    items = {
        item["name"]: item
        for item in client.get(
            "/api/enrollment-tokens", headers=support_002.h(admin_token)
        ).json()["data"]
    }
    assert items["状态-ACTIVE"]["status"] == "ACTIVE"
    assert items["状态-ACTIVE"]["groupIds"] == [g1["id"], g2["id"]]
    assert items["状态-EXHAUSTED"]["status"] == "EXHAUSTED"
    assert items["状态-EXHAUSTED"]["usedCount"] == 1
    assert items["状态-EXPIRED"]["status"] == "EXPIRED"
    assert items["状态-REVOKED"]["status"] == "REVOKED"
    assert items["状态-REVOKED"]["revokedAt"] is not None
    assert active["token"] and expired["token"]


def test_ac04_revoke_token_idempotent(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="可吊销令牌", max_uses=3)
    url = f"/api/enrollment-tokens/{token['id']}/revoke"
    first = client.post(url, headers=support_002.h(admin_token))
    second = client.post(url, headers=support_002.h(admin_token))
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["data"]["status"] == "REVOKED"
    assert second.json()["data"]["status"] == "REVOKED"
    assert len(support.load_audits(app, "ENROLLMENT_TOKEN_REVOKE")) == 1

    resp = support_002.register(client, token["token"], "revoked-dev")
    assert resp.status_code == 400
    assert resp.json()["code"] == 1006
    assert resp.json()["message"] == NEW_TOKEN_MSG


def test_ac05_exhausted_token_rejected(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="用尽令牌", max_uses=1)
    assert support_002.register(client, token["token"], "take-one").status_code == 200
    again = support_002.register(client, token["token"], "take-two")
    assert again.status_code == 400 and again.json()["code"] == 1006
    assert again.json()["message"] == NEW_TOKEN_MSG
    with app.state.session_factory() as db:
        row = db.get(EnrollmentToken, token["id"])
        assert row is not None and row.used_count == 1


def test_ac06_expired_token_rejected(client, app, base_data, admin_token, frozen_clock):
    token = support_002.create_token(
        client, admin_token, name="过期令牌", expires_in_minutes=1, max_uses=5
    )
    frozen_clock["ms"] += 61 * 60 * 1000
    resp = support_002.register(client, token["token"], "late-dev")
    assert resp.status_code == 400 and resp.json()["code"] == 1006
    assert resp.json()["message"] == NEW_TOKEN_MSG


def test_ac07_token_name_unique(client, base_data, admin_token):
    support_002.create_token(client, admin_token, name="同名令牌")
    dup = client.post(
        "/api/enrollment-tokens",
        json={"name": "同名令牌", "expiresInMinutes": 30, "maxUses": 1},
        headers=support_002.h(admin_token),
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == 1005


def test_ac08_invalid_token_params(client, base_data, admin_token):
    bad_bodies = [
        {"name": "x", "expiresInMinutes": 0, "maxUses": 1},
        {"name": "x", "expiresInMinutes": 10081, "maxUses": 1},
        {"name": "x", "expiresInMinutes": "60", "maxUses": 1},
        {"name": "x", "expiresInMinutes": 60, "maxUses": 0},
        {"name": "x", "expiresInMinutes": 60, "maxUses": 101},
        {"name": "x", "expiresInMinutes": 60, "maxUses": 1, "groupIds": [999999]},
        {"name": "x", "maxUses": 1},
        {"expiresInMinutes": 60, "maxUses": 1},
        {"name": "x", "expiresInMinutes": 60, "maxUses": 1, "tokenHash": "manual"},
    ]
    for body in bad_bodies:
        resp = client.post("/api/enrollment-tokens", json=body, headers=support_002.h(admin_token))
        assert resp.status_code == 422, body
        assert resp.json()["code"] == 1001
        assert resp.json()["data"]["errors"]


def test_ac09_token_audit_actions_no_secrets(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="审计令牌")
    client.post(
        f"/api/enrollment-tokens/{token['id']}/revoke", headers=support_002.h(admin_token)
    )
    audits = support.load_audits(app)
    created = [row for row in audits if row.action == "ENROLLMENT_TOKEN_CREATE"]
    revoked = [row for row in audits if row.action == "ENROLLMENT_TOKEN_REVOKE"]
    assert len(created) == 1 and len(revoked) == 1
    assert created[0].result == "SUCCESS" and revoked[0].result == "SUCCESS"
    blob = "".join((row.detail or "") for row in audits)
    assert token["token"] not in blob
    assert hash_token(token["token"]) not in blob
    assert "$argon2" not in blob


def test_ac10_enrollment_token_requires_permission(client, app, public_pem, base_data):
    op_data, _ = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    op_token = op_data["accessToken"]
    cases = [
        ("GET", "/api/enrollment-tokens", None),
        ("POST", "/api/enrollment-tokens", {"name": "x", "expiresInMinutes": 10, "maxUses": 1}),
        ("POST", "/api/enrollment-tokens/1/revoke", None),
        ("POST", "/api/enrollment-tokens/1/simulate-register", {}),
    ]
    for method, path, body in cases:
        resp = client.request(method, path, json=body, headers=support_002.h(op_token))
        assert resp.status_code == 403, (method, path)
        assert resp.json()["code"] == 1003
    denied = support.load_audits(app, "ACCESS_DENIED")
    assert len(denied) >= 4
