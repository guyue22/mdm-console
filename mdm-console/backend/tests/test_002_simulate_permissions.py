"""002 AC-37~AC-42、AC-51~AC-52：模拟注册、权限目录/即时生效、Alembic 升降级与全审计覆盖。"""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import inspect, select

from alembic import command
from app.core.permissions import (
    MODULE_ADMIN,
    MODULE_DEVICE,
    MODULE_POLICY,
    MODULE_ROLE,
    all_keys,
)
from app.db.migrate import make_alembic_config
from app.db.session import build_engine
from app.models import Device, EnrollmentToken
from app.models.enums import AuditAction
from app.modules.device.device_auth import hash_token
from tests import support, support_002
from tests.conftest import TEST_PASSWORD

NEW_PERMISSION_KEYS = {
    "GET /api/devices",
    "PUT /api/devices",
    "DELETE /api/devices",
    "GET /api/device-groups",
    "POST /api/device-groups",
    "PUT /api/device-groups",
    "DELETE /api/device-groups",
    "GET /api/enrollment-tokens",
    "POST /api/enrollment-tokens",
    "PUT /api/enrollment-tokens",
}


def test_ac37_simulate_shares_register_service(client, app, base_data, admin_token):
    group = support_002.create_group(client, admin_token, name="模拟预绑组")
    token = support_002.create_token(
        client, admin_token, name="模拟令牌", max_uses=2, group_ids=[group["id"]]
    )
    resp = support_002.simulate_register(
        client, admin_token, token["id"], device_id="sim-shared-01", brand="Realme"
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert set(data.keys()) == {"deviceId", "deviceToken", "groupIds", "status", "registeredAt"}
    assert data["deviceId"] == "sim-shared-01"
    assert data["groupIds"] == [group["id"]]
    assert data["status"] == "ACTIVE"
    assert len(data["deviceToken"]) >= 40

    with app.state.session_factory() as db:
        row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.id == token["id"]))
        assert row is not None and row.used_count == 1
        device = db.scalar(select(Device).where(Device.device_id == "sim-shared-01"))
        assert device is not None and device.brand == "Realme"
        assert device.device_token_hash == hash_token(data["deviceToken"])

    audits = support.load_audits(app, "DEVICE_REGISTER")
    assert len(audits) == 1
    assert audits[0].actor_type == "ADMIN"
    assert "sim-shared-01" in (audits[0].detail or "")
    assert "simulated=True" in (audits[0].detail or "")
    assert data["deviceToken"] not in (audits[0].detail or "")


def test_ac38_generated_sim_device_id(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="生成ID", max_uses=5)
    first = support_002.simulate_register(client, admin_token, token["id"])
    second = support_002.simulate_register(client, admin_token, token["id"])
    assert first.status_code == 200 and second.status_code == 200
    ids = [first.json()["data"]["deviceId"], second.json()["data"]["deviceId"]]
    for device_id in ids:
        assert re.fullmatch(r"SIM-[0-9A-F]{12}", device_id)
    assert len(set(ids)) == 2

    invalid_id = support_002.simulate_register(
        client, admin_token, token["id"], device_id="bad id!"
    )
    assert invalid_id.status_code == 422 and invalid_id.json()["code"] == 1001
    # 禁用后 deviceId 仍占用，模拟注册重放同一 deviceId 按 AC-15 拒绝 409/1005
    items = client.get(
        "/api/devices", params={"keyword": ids[0]}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    pk = next(item["id"] for item in items if item["deviceId"] == ids[0])
    assert client.post(
        f"/api/devices/{pk}/disable", headers=support_002.h(admin_token)
    ).status_code == 200
    dup = support_002.simulate_register(client, admin_token, token["id"], device_id=ids[0])
    assert dup.status_code == 409 and dup.json()["code"] == 1005


def test_ac39_sim_device_token_only_hash(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="模拟令牌脱敏", max_uses=2)
    data = support_002.simulate_register(client, admin_token, token["id"]).json()["data"]
    device_token = data["deviceToken"]
    assert device_token not in support_002.db_bytes(app).decode("utf-8", errors="ignore")
    me = client.get("/api/device/v1/me", headers=support_002.h(device_token))
    assert me.status_code == 200
    assert me.json()["data"]["deviceId"] == data["deviceId"]
    assert "deviceTokenHash" not in me.text
    audits = "".join((row.detail or "") for row in support.load_audits(app))
    assert device_token not in audits and hash_token(device_token) not in audits


def test_ac40_permission_catalog_25(client, base_data, admin_token):
    keys = all_keys()
    assert len(keys) == 37  # 004：25 → 37（策略管理 12 项）
    assert set(keys) >= NEW_PERMISSION_KEYS
    resp = client.get("/api/permissions", headers=support_002.h(admin_token))
    assert resp.status_code == 200
    groups = resp.json()["data"]
    assert [group["module"] for group in groups] == [
        MODULE_ROLE,
        MODULE_ADMIN,
        MODULE_DEVICE,
        MODULE_POLICY,
    ]
    assert [len(group["interfaces"]) for group in groups] == [5, 10, 10, 12]
    assert {item["key"] for item in groups[2]["interfaces"]} == NEW_PERMISSION_KEYS


def test_ac41_admin_all_default_zero(client, app, public_pem, base_data, admin_token):
    admin_me = client.get("/api/auth/me", headers=support_002.h(admin_token))
    assert admin_me.status_code == 200
    assert admin_me.json()["data"]["permissions"] == list(all_keys())

    # 默认角色账号（0 权限）访问任一 002 新端点一律 403/1003 + ACCESS_DENIED
    uid = support.create_admin(
        app,
        username="default-role-user",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
    )
    assert uid > 0
    data, _ = support.full_login(client, public_pem, "default-role-user", TEST_PASSWORD)
    token = data["accessToken"]
    me = client.get("/api/auth/me", headers=support_002.h(token))
    assert me.json()["data"]["permissions"] == []
    endpoints = [
        ("GET", "/api/devices", None),
        ("POST", "/api/device-groups", {"name": "denied"}),
        ("GET", "/api/enrollment-tokens", None),
        ("POST", "/api/enrollment-tokens", {"name": "d", "expiresInMinutes": 5, "maxUses": 1}),
        ("POST", "/api/enrollment-tokens/1/revoke", None),
        ("POST", "/api/enrollment-tokens/1/simulate-register", {}),
    ]
    for method, path, body in endpoints:
        resp = client.request(method, path, json=body, headers=support_002.h(token))
        assert resp.status_code == 403 and resp.json()["code"] == 1003, (method, path)
    assert len(support.load_audits(app, "ACCESS_DENIED")) >= len(endpoints)


def test_ac42_role_permission_immediate_effect(client, app, public_pem, base_data, admin_token):
    op_data, _ = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    op_token = op_data["accessToken"]
    op_role_id = int(base_data["operator_role_id"])
    assert client.get("/api/devices", headers=support_002.h(op_token)).status_code == 403

    granted = client.put(
        f"/api/roles/{op_role_id}",
        json={"permissions": ["GET /api/roles", "GET /api/devices", "GET /api/device-groups"]},
        headers=support_002.h(admin_token),
    )
    assert granted.status_code == 200
    assert client.get("/api/devices", headers=support_002.h(op_token)).status_code == 200
    assert client.get("/api/device-groups", headers=support_002.h(op_token)).status_code == 200
    assert client.get("/api/enrollment-tokens", headers=support_002.h(op_token)).status_code == 403

    revoked = client.put(
        f"/api/roles/{op_role_id}",
        json={"permissions": ["GET /api/roles"]},
        headers=support_002.h(admin_token),
    )
    assert revoked.status_code == 200
    assert client.get("/api/devices", headers=support_002.h(op_token)).status_code == 403


def test_ac51_alembic_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_002.db"
    url = f"sqlite:///{db_file.as_posix()}"
    cfg = make_alembic_config(url)
    command.upgrade(cfg, "head")
    engine = build_engine(url)
    tables = set(inspect(engine).get_table_names())
    assert {
        "role", "role_permission", "admin_user", "audit_log", "alembic_version",
        "enrollment_token", "device_group", "device", "enrollment_token_group",
        "device_group_member",
    } <= tables
    device_cols = {col["name"] for col in inspect(engine).get_columns("device")}
    assert {
        "device_id", "device_token_hash", "security_patch_level", "department",
        "owner", "location", "asset_no", "last_seen_at",
    } <= device_cols
    assert Path(db_file).exists()

    command.downgrade(cfg, "base")
    tables_after = set(inspect(engine).get_table_names())
    new_tables = {
        "enrollment_token", "device_group", "device",
        "enrollment_token_group", "device_group_member",
    }
    assert not (new_tables & tables_after)


def test_ac52_all_32_audit_actions_covered(client, app, base_data, admin_token):
    """13 个新 action 全部由真实操作触发；全量 33 个 action 定义完整（003 新增 1 项）。"""
    assert len(list(AuditAction)) == 40  # 004：33 → 40（新增策略 7 项）
    h = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="全审计分组")
    token = support_002.create_token(
        client, admin_token, name="全审计令牌", max_uses=3, group_ids=[group["id"]]
    )
    reg = support_002.register(client, token["token"], "full-audit-dev")
    assert reg.status_code == 200
    items = client.get(
        "/api/devices", params={"keyword": "full-audit-dev"}, headers=h
    ).json()["data"]["items"]
    pk = items[0]["id"]
    client.patch(f"/api/devices/{pk}", json={"owner": "赵六"}, headers=h)
    client.post(f"/api/devices/{pk}/disable", headers=h)
    client.post(f"/api/devices/{pk}/enable", headers=h)
    client.post(f"/api/device-groups/{group['id']}/members", json={"deviceIds": [pk]}, headers=h)
    client.delete(f"/api/device-groups/{group['id']}/members/{pk}", headers=h)
    client.put(f"/api/device-groups/{group['id']}", json={"description": "改说明"}, headers=h)
    client.delete(f"/api/device-groups/{group['id']}", headers=h)
    client.post(f"/api/devices/{pk}/retire", headers=h)
    client.delete(f"/api/devices/{pk}", headers=h)
    client.post(f"/api/enrollment-tokens/{token['id']}/revoke", headers=h)

    recorded = {row.action for row in support.load_audits(app)}
    new_actions = {
        "ENROLLMENT_TOKEN_CREATE", "ENROLLMENT_TOKEN_REVOKE", "DEVICE_REGISTER",
        "DEVICE_UPDATE", "DEVICE_DISABLE", "DEVICE_ENABLE", "DEVICE_RETIRE",
        "DEVICE_DELETE", "DEVICE_GROUP_CREATE", "DEVICE_GROUP_UPDATE",
        "DEVICE_GROUP_DELETE", "DEVICE_GROUP_MEMBER_ADD", "DEVICE_GROUP_MEMBER_REMOVE",
    }
    assert new_actions <= recorded, new_actions - recorded
    blob = "".join((row.detail or "") for row in support.load_audits(app))
    assert reg.json()["data"]["deviceToken"] not in blob
    assert token["token"] not in blob
    assert hash_token(reg.json()["data"]["deviceToken"]) not in blob
