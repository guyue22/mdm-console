"""002 AC-21~AC-28：设备主数据列表/筛选/白名单/归属更新/状态流转/删除/审计。"""

from __future__ import annotations

from sqlalchemy import inspect, select

from app.models import Device, DeviceGroupMember
from tests import support, support_002

DEVICE_TOKEN_MSG = "设备令牌无效或已失效"


def _register_n(client, admin_token, devices: list[tuple[str, dict]]):
    created = []
    for index, (device_id, extra) in enumerate(devices, start=1):
        token = support_002.create_token(
            client, admin_token, name=f"设备种子{index}", max_uses=1
        )
        resp = support_002.register(client, token["token"], device_id, **extra)
        assert resp.status_code == 200, resp.text
        created.append(resp.json()["data"])
    return created


def _pk_by_device_id(client, admin_token, device_id: str) -> int:
    items = client.get(
        "/api/devices", params={"keyword": device_id}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    return next(item["id"] for item in items if item["deviceId"] == device_id)


def test_ac21_list_devices_filters(client, base_data, admin_token):
    _register_n(
        client,
        admin_token,
        [
            ("dev-alpha", {"serial": "SN-ALPHA", "brand": "Pixel", "model": "P8"}),
            ("dev-beta", {"serial": "SN-BETA", "brand": "Xiaomi", "model": "14"}),
            ("dev-gamma", {"serial": "SN-GAMMA"}),
        ],
    )
    h = support_002.h(admin_token)
    base = client.get("/api/devices", headers=h).json()["data"]
    assert set(base.keys()) == {"items", "total", "page", "size"}
    assert base["total"] == 3 and len(base["items"]) == 3

    for keyword, expected in (
        ("dev-alpha", ["dev-alpha"]),
        ("SN-BETA", ["dev-beta"]),
        ("Xiaomi", ["dev-beta"]),
        ("P8", ["dev-alpha"]),
    ):
        resp = client.get("/api/devices", params={"keyword": keyword}, headers=h)
        assert [item["deviceId"] for item in resp.json()["data"]["items"]] == expected

    paged = client.get("/api/devices", params={"page": 2, "size": 2}, headers=h).json()["data"]
    assert len(paged["items"]) == 1 and paged["page"] == 2

    group = support_002.create_group(client, admin_token, name="筛选组")
    pk = _pk_by_device_id(client, admin_token, "dev-beta")
    assert client.post(
        f"/api/device-groups/{group['id']}/members",
        json={"deviceIds": [pk]},
        headers=h,
    ).status_code == 200
    by_group = client.get(
        "/api/devices", params={"groupId": group["id"]}, headers=h
    ).json()["data"]
    assert [item["deviceId"] for item in by_group["items"]] == ["dev-beta"]

    assert client.post(f"/api/devices/{pk}/disable", headers=h).status_code == 200
    by_status = client.get("/api/devices", params={"status": "DISABLED"}, headers=h).json()["data"]
    assert [item["deviceId"] for item in by_status["items"]] == ["dev-beta"]


def test_ac22_device_response_whitelist(client, base_data, admin_token):
    _register_n(client, admin_token, [("dev-white", {})])
    resp = client.get("/api/devices", headers=support_002.h(admin_token))
    item = resp.json()["data"]["items"][0]
    assert set(item.keys()) == {
        "id",
        "deviceId",
        "serial",
        "brand",
        "model",
        "androidVersion",
        "apiLevel",
        "rom",
        "securityPatchLevel",
        "status",
        "department",
        "owner",
        "location",
        "assetNo",
        "registeredAt",
        "lastSeenAt",
        "online",
        "createdAt",
        "updatedAt",
    }
    assert "deviceTokenHash" not in resp.text
    assert "tokenHash" not in resp.text


def test_ac23_patch_device_fields(client, base_data, admin_token):
    _register_n(client, admin_token, [("dev-patch", {})])
    pk = _pk_by_device_id(client, admin_token, "dev-patch")
    payload = {
        "serial": "SN-PATCH",
        "brand": "OPPO",
        "model": "Find X7",
        "department": "研发部",
        "owner": "张三",
        "location": "深圳",
        "assetNo": "AS-1001",
    }
    resp = client.patch(f"/api/devices/{pk}", json=payload, headers=support_002.h(admin_token))
    assert resp.status_code == 200
    item = resp.json()["data"]
    for key, value in payload.items():
        assert item[key] == value

    bad = client.patch(
        f"/api/devices/{pk}",
        json={"deviceTokenHash": "evil", "status": "RETIRED", "owner": "李四"},
        headers=support_002.h(admin_token),
    )
    assert bad.status_code == 422 and bad.json()["code"] == 1001


def test_ac24_status_transitions(client, base_data, admin_token):
    reg = _register_n(client, admin_token, [("dev-status", {})])[0]
    pk = _pk_by_device_id(client, admin_token, "dev-status")
    h = support_002.h(admin_token)
    token = reg["deviceToken"]

    disabled = client.post(f"/api/devices/{pk}/disable", headers=h)
    assert disabled.json()["data"]["status"] == "DISABLED"
    assert client.get("/api/device/v1/me", headers=support_002.h(token)).status_code == 401

    assert client.post(f"/api/devices/{pk}/enable", headers=h).json()["data"]["status"] == "ACTIVE"
    me = client.get("/api/device/v1/me", headers=support_002.h(token))
    assert me.status_code == 401 and me.json()["message"] == DEVICE_TOKEN_MSG

    assert client.post(f"/api/devices/{pk}/retire", headers=h).json()["data"]["status"] == "RETIRED"
    re_enable = client.post(f"/api/devices/{pk}/enable", headers=h)
    assert re_enable.status_code == 400 and re_enable.json()["code"] == 1006


def test_ac25_delete_device_clears_members(client, app, base_data, admin_token):
    group = support_002.create_group(client, admin_token, name="删除除名组")
    _register_n(client, admin_token, [("dev-del", {})])
    pk = _pk_by_device_id(client, admin_token, "dev-del")
    h = support_002.h(admin_token)
    assert client.post(
        f"/api/device-groups/{group['id']}/members", json={"deviceIds": [pk]}, headers=h
    ).status_code == 200
    assert client.get("/api/device-groups", headers=h).json()["data"][0]["memberCount"] == 1

    assert client.delete(f"/api/devices/{pk}", headers=h).status_code == 200
    with app.state.session_factory() as db:
        assert db.get(Device, pk) is None
        assert db.scalars(
            select(DeviceGroupMember).where(DeviceGroupMember.device_id == pk)
        ).all() == []
    assert client.get("/api/device-groups", headers=h).json()["data"][0]["memberCount"] == 0
    deleted = support.load_audits(app, "DEVICE_DELETE")[-1]
    assert "dev-del" in (deleted.detail or "")


def test_ac26_unknown_device_404(client, base_data, admin_token):
    h = support_002.h(admin_token)
    for method, path, body in (
        ("PATCH", "/api/devices/999999", {"owner": "x"}),
        ("POST", "/api/devices/999999/disable", None),
        ("POST", "/api/devices/999999/enable", None),
        ("POST", "/api/devices/999999/retire", None),
        ("DELETE", "/api/devices/999999", None),
    ):
        resp = client.request(method, path, json=body, headers=h)
        assert resp.status_code == 404, (method, path)
        assert resp.json()["code"] == 1004


def test_ac27_device_audit_actions(client, app, base_data, admin_token):
    _register_n(client, admin_token, [("dev-audit-flow", {})])
    pk = _pk_by_device_id(client, admin_token, "dev-audit-flow")
    h = support_002.h(admin_token)
    assert client.patch(f"/api/devices/{pk}", json={"owner": "王五"}, headers=h).status_code == 200
    assert client.post(f"/api/devices/{pk}/disable", headers=h).status_code == 200
    assert client.post(f"/api/devices/{pk}/enable", headers=h).status_code == 200
    assert client.post(f"/api/devices/{pk}/retire", headers=h).status_code == 200
    assert client.delete(f"/api/devices/{pk}", headers=h).status_code == 200

    recorded = {row.action for row in support.load_audits(app)}
    expected = {
        "DEVICE_UPDATE", "DEVICE_DISABLE", "DEVICE_ENABLE", "DEVICE_RETIRE", "DEVICE_DELETE"
    }
    assert expected <= recorded


def test_ac28_asset_columns_and_nullable_spl(client, app, base_data, admin_token):
    columns = {col["name"] for col in inspect(app.state.engine).get_columns("device")}
    assert {"department", "owner", "location", "asset_no", "security_patch_level"} <= columns
    reg = _register_n(client, admin_token, [("dev-nullable", {})])[0]
    assert reg["deviceToken"]
    item = client.get("/api/devices", headers=support_002.h(admin_token)).json()["data"]["items"][0]
    assert item["securityPatchLevel"] is None
    assert item["department"] is None and item["owner"] is None
    assert item["location"] is None and item["assetNo"] is None
    assert item["lastSeenAt"] is None
