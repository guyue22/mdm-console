"""003 AC-31~AC-35 + 契约：模拟心跳入口、权限边界、OpenAPI 33/41、权限 25、审计 33。"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from app.core import clock
from app.core.permissions import all_keys
from app.models import Device
from app.models.enums import AuditAction
from tests import support, support_002
from tests.conftest import TEST_PASSWORD

AUDIT_ACTION = "DEVICE_METADATA_CHANGED"
NOT_HEARTBEATABLE_MSG = "设备已禁用或退役，无法模拟心跳"
BACKEND_DIR = Path(__file__).resolve().parents[1]


def _new_device(client, admin_token, device_id: str, *, name: str = "模拟心跳令牌", **metadata):
    token = support_002.create_token(client, admin_token, name=name, max_uses=1)
    resp = support_002.register(client, token["token"], device_id, **metadata)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _snapshot(app, device_id: str) -> dict:
    fields = (
        "id",
        "device_id",
        "android_version",
        "api_level",
        "rom",
        "security_patch_level",
        "last_seen_at",
        "updated_at",
    )
    with app.state.session_factory() as db:
        row = db.scalar(select(Device).where(Device.device_id == device_id))
        assert row is not None, device_id
        return {field: getattr(row, field) for field in fields}


def _device_pk(client, admin_token, device_id: str) -> int:
    items = client.get(
        "/api/devices", params={"keyword": device_id}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    return next(item["id"] for item in items if item["deviceId"] == device_id)


def _simulate(client, admin_token, pk: int, body: dict | None = None):
    headers = support_002.h(admin_token)
    if body is None:
        return client.post(f"/api/devices/{pk}/simulate-heartbeat", headers=headers)
    return client.post(f"/api/devices/{pk}/simulate-heartbeat", json=body, headers=headers)


# --------------------------------------------------------------------------- #
# AC-31 模拟心跳复用同一服务：更新 last_seen_at + 返回 §3.1 结构
# --------------------------------------------------------------------------- #
def test_ac31_simulate_heartbeat_updates_last_seen(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-31
    _new_device(client, admin_token, "sim-hb-31", name="模拟心跳-31")
    pk = _device_pk(client, admin_token, "sim-hb-31")
    assert _snapshot(app, "sim-hb-31")["last_seen_at"] is None

    resp = _simulate(client, admin_token, pk)
    assert resp.status_code == 200, resp.text
    result = resp.json()["data"]
    assert set(result.keys()) == {
        "serverTime",
        "nextHeartbeatSeconds",
        "lastSeenAt",
        "metadataChanged",
    }
    assert result["metadataChanged"] is False
    assert _snapshot(app, "sim-hb-31")["last_seen_at"] == clock.now()
    assert result["lastSeenAt"] == clock.to_iso(clock.now())

    items = client.get(
        "/api/devices", params={"keyword": "sim-hb-31"}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    assert items[0]["online"] is True
    assert items[0]["lastSeenAt"] == result["lastSeenAt"]


# --------------------------------------------------------------------------- #
# AC-32 模拟心跳 body 可省略或 {}：仅刷新 last_seen_at，不写审计、不改元数据
# --------------------------------------------------------------------------- #
def test_ac32_simulate_heartbeat_empty_body_no_audit(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-32
    _new_device(
        client,
        admin_token,
        "sim-hb-32",
        name="模拟心跳-32",
        android_version="14",
        api_level=33,
        rom="ROM-1",
        security_patch_level="2026-01-01",
    )
    pk = _device_pk(client, admin_token, "sim-hb-32")
    before_audits = len(support.load_audits(app))
    before = _snapshot(app, "sim-hb-32")

    no_body = _simulate(client, admin_token, pk)
    assert no_body.status_code == 200, no_body.text
    assert no_body.json()["data"]["metadataChanged"] is False

    frozen_clock["ms"] += 1_000
    empty_object = _simulate(client, admin_token, pk, {})
    assert empty_object.status_code == 200, empty_object.text
    assert empty_object.json()["data"]["metadataChanged"] is False

    assert len(support.load_audits(app)) == before_audits
    after = _snapshot(app, "sim-hb-32")
    for field in ("android_version", "api_level", "rom", "security_patch_level", "updated_at"):
        assert after[field] == before[field], field
    assert after["last_seen_at"] is not None
    assert after["last_seen_at"] != before["last_seen_at"]


# --------------------------------------------------------------------------- #
# AC-33 模拟心跳携带不同元数据 → 更新列 + 写审计（actor=DEVICE、simulated=true）
# --------------------------------------------------------------------------- #
def test_ac33_simulate_heartbeat_metadata_audit(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-33
    _new_device(client, admin_token, "sim-hb-33", name="模拟心跳-33", rom="ROM-A")
    pk = _device_pk(client, admin_token, "sim-hb-33")
    device_pk = _snapshot(app, "sim-hb-33")["id"]

    resp = _simulate(client, admin_token, pk, {"rom": "ROM-B"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["metadataChanged"] is True

    audits = support.load_audits(app, AUDIT_ACTION)
    assert len(audits) == 1
    row = audits[0]
    assert row.actor_type == "DEVICE"
    assert row.actor_id == device_pk
    assert row.target_type == "DEVICE"
    assert row.target_id == "sim-hb-33"
    assert row.result == "SUCCESS"

    detail = json.loads(row.detail or "{}")
    assert detail["deviceId"] == "sim-hb-33"
    assert detail["simulated"] is True
    assert detail["changes"] == {"rom": {"from": "ROM-A", "to": "ROM-B"}}
    assert _snapshot(app, "sim-hb-33")["rom"] == "ROM-B"


# --------------------------------------------------------------------------- #
# AC-34 模拟心跳错误分支：404/1004、400/1006、422/1001
# --------------------------------------------------------------------------- #
def test_ac34_simulate_heartbeat_error_branches(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-34
    admin_headers = support_002.h(admin_token)

    unknown = _simulate(client, admin_token, 987654321)
    assert unknown.status_code == 404
    assert unknown.json()["code"] == 1004
    assert unknown.json()["message"] == "设备不存在"

    _new_device(client, admin_token, "sim-hb-34-off", name="模拟心跳-34禁用")
    _new_device(client, admin_token, "sim-hb-34-ret", name="模拟心跳-34退役")
    pk_disabled = _device_pk(client, admin_token, "sim-hb-34-off")
    pk_retired = _device_pk(client, admin_token, "sim-hb-34-ret")
    disabled = client.post(f"/api/devices/{pk_disabled}/disable", headers=admin_headers)
    retired = client.post(f"/api/devices/{pk_retired}/retire", headers=admin_headers)
    assert disabled.status_code == 200
    assert retired.status_code == 200

    for pk in (pk_disabled, pk_retired):
        resp = _simulate(client, admin_token, pk)
        assert resp.status_code == 400, pk
        assert resp.json()["code"] == 1006
        assert resp.json()["message"] == NOT_HEARTBEATABLE_MSG
    assert _snapshot(app, "sim-hb-34-off")["last_seen_at"] is None
    assert _snapshot(app, "sim-hb-34-ret")["last_seen_at"] is None

    _new_device(client, admin_token, "sim-hb-34-ok", name="模拟心跳-34正常")
    pk_active = _device_pk(client, admin_token, "sim-hb-34-ok")
    for body in ({"batteryLevel": 55}, {"apiLevel": 19}, {"securityPatchLevel": "2026-13-01"}):
        resp = _simulate(client, admin_token, pk_active, body)
        assert resp.status_code == 422, body
        assert resp.json()["code"] == 1001, body
    assert _snapshot(app, "sim-hb-34-ok")["last_seen_at"] is None
    assert support.load_audits(app, AUDIT_ACTION) == []


# --------------------------------------------------------------------------- #
# AC-35 无 PUT /api/devices 权限 → 403/1003 + ACCESS_DENIED
# --------------------------------------------------------------------------- #
def test_ac35_simulate_requires_put_permission(
    client, app, public_pem, base_data, admin_token, frozen_clock
):
    # AC-35
    _new_device(client, admin_token, "sim-hb-35", name="模拟心跳-35")
    pk = _device_pk(client, admin_token, "sim-hb-35")

    read_only_role = support.create_role(
        app, name="只读设备角色", permissions=("GET /api/devices",)
    )
    support.create_admin(
        app, username="sim-readonly", password=TEST_PASSWORD, role_id=read_only_role
    )
    read_login, _ = support.full_login(client, public_pem, "sim-readonly", TEST_PASSWORD)
    read_headers = support_002.h(read_login["accessToken"])
    assert client.get(
        "/api/devices", params={"online": "true"}, headers=read_headers
    ).status_code == 200
    read_only_denied = _simulate_with_headers(client, read_headers, pk)
    assert read_only_denied.status_code == 403
    assert read_only_denied.json()["code"] == 1003

    support.create_admin(
        app,
        username="sim-default",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
    )
    default_login, _ = support.full_login(client, public_pem, "sim-default", TEST_PASSWORD)
    default_denied = _simulate_with_headers(
        client, support_002.h(default_login["accessToken"]), pk
    )
    assert default_denied.status_code == 403
    assert default_denied.json()["code"] == 1003
    assert len(support.load_audits(app, "ACCESS_DENIED")) >= 2
    assert _snapshot(app, "sim-hb-35")["last_seen_at"] is None

    allowed = _simulate(client, admin_token, pk)
    assert allowed.status_code == 200


def _simulate_with_headers(client, headers: dict[str, str], pk: int):
    return client.post(f"/api/devices/{pk}/simulate-heartbeat", headers=headers)


# --------------------------------------------------------------------------- #
# 契约：OpenAPI 33 路径 / 41 操作、权限 25、AuditAction 33、迁移仍 0001/0002
# --------------------------------------------------------------------------- #
def test_contract_003_openapi_and_catalog(client, app, base_data, admin_token):
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    operations = {
        (method.upper(), path)
        for path, item in paths.items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    }
    assert len(paths) == 42
    assert len(operations) == 53
    assert ("POST", "/api/device/v1/heartbeat") in operations
    assert ("POST", "/api/devices/{device_id}/simulate-heartbeat") in operations

    assert len(all_keys()) == 37  # 004：25 → 37（策略管理 12 项）
    assert len(list(AuditAction)) == 40  # 004：33 → 40（新增策略 7 项）

    migrations = sorted(
        path.name
        for path in (BACKEND_DIR / "alembic" / "versions").glob("*.py")
        if path.name[:1].isdigit()
    )
    assert [name[:4] for name in migrations] == ["0001", "0002", "0003"]
