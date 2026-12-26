"""002 AC-11~AC-20：设备端注册、预绑分组、事务原子性、设备令牌鉴权与审计。"""

from __future__ import annotations

from sqlalchemy import select

from app.models import Device, DeviceGroupMember, EnrollmentToken
from app.modules.device.device_auth import hash_token
from tests import support, support_002

INVALID_TOKEN_MSG = "注册令牌无效或已过期"
DEVICE_TOKEN_MSG = "设备令牌无效或已失效"


def test_ac11_register_device_success(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="注册用")
    resp = support_002.register(
        client,
        token["token"],
        "dev-android-001",
        serial="SN0001",
        brand="Pixel",
        model="Pixel 8",
        android_version="14",
        api_level=34,
        rom="AOSP",
        security_patch_level="2025-05-01",
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert set(data.keys()) == {"deviceId", "deviceToken", "groupIds", "status", "registeredAt"}
    assert data["deviceId"] == "dev-android-001"
    assert len(data["deviceToken"]) >= 40
    assert data["groupIds"] == []
    assert data["status"] == "ACTIVE"
    assert data["registeredAt"].endswith("Z")


def test_ac12_prebound_groups_written(client, app, base_data, admin_token):
    g1 = support_002.create_group(client, admin_token, name="预绑1")
    g2 = support_002.create_group(client, admin_token, name="预绑2")
    token = support_002.create_token(
        client, admin_token, name="带预绑组", group_ids=[g1["id"], g2["id"]]
    )
    data = support_002.register(client, token["token"], "dev-grouped").json()["data"]
    assert data["groupIds"] == [g1["id"], g2["id"]]

    with app.state.session_factory() as db:
        device = db.scalar(select(Device).where(Device.device_id == "dev-grouped"))
        assert device is not None
        rows = db.scalars(
            select(DeviceGroupMember).where(DeviceGroupMember.device_id == device.id)
        ).all()
        assert {row.group_id for row in rows} == {g1["id"], g2["id"]}


def test_ac13_register_transaction_atomic(client, app, base_data, admin_token):
    token_a = support_002.create_token(client, admin_token, name="事务A", max_uses=1)
    assert support_002.register(client, token_a["token"], "dev-tx").status_code == 200
    token_b = support_002.create_token(client, admin_token, name="事务B", max_uses=2)
    items = client.get(
        "/api/devices", params={"keyword": "dev-tx"}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    pk = items[0]["id"]
    assert client.post(
        f"/api/devices/{pk}/disable", headers=support_002.h(admin_token)
    ).status_code == 200

    dup = support_002.register(client, token_b["token"], "dev-tx")
    assert dup.status_code == 409 and dup.json()["code"] == 1005
    with app.state.session_factory() as db:
        row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.name == "事务B"))
        assert row is not None and row.used_count == 0
        assert db.scalar(select(Device).where(Device.device_id == "dev-tx")) is not None


def test_ac14_invalid_revoked_exhausted_expired_token(
    client, app, base_data, admin_token, frozen_clock
):
    invalid = support_002.register(client, "not-a-real-enrollment-token", "dev-invalid")
    assert invalid.status_code == 400 and invalid.json()["code"] == 1006
    assert invalid.json()["message"] == INVALID_TOKEN_MSG

    revoked = support_002.create_token(client, admin_token, name="失效-吊销", max_uses=3)
    client.post(
        f"/api/enrollment-tokens/{revoked['id']}/revoke", headers=support_002.h(admin_token)
    )
    resp_rev = support_002.register(client, revoked["token"], "dev-rev")
    assert resp_rev.json()["message"] == INVALID_TOKEN_MSG

    exhausted = support_002.create_token(client, admin_token, name="失效-用尽", max_uses=1)
    support_002.register(client, exhausted["token"], "dev-exh")
    resp_exh = support_002.register(client, exhausted["token"], "dev-exh-2")
    assert resp_exh.json()["message"] == INVALID_TOKEN_MSG

    expired = support_002.create_token(
        client, admin_token, name="失效-过期", expires_in_minutes=1, max_uses=3
    )
    frozen_clock["ms"] += 61 * 60 * 1000
    resp_exp = support_002.register(client, expired["token"], "dev-exp")
    assert resp_exp.json()["message"] == INVALID_TOKEN_MSG


def test_ac15_duplicate_device_id_rejected(client, app, base_data, admin_token):
    t1 = support_002.create_token(client, admin_token, name="重复A")
    t2 = support_002.create_token(client, admin_token, name="重复B", max_uses=5)
    assert support_002.register(client, t1["token"], "dev-dup").status_code == 200
    items = client.get(
        "/api/devices", params={"keyword": "dev-dup"}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    assert client.post(
        f"/api/devices/{items[0]['id']}/disable", headers=support_002.h(admin_token)
    ).status_code == 200
    dup = support_002.register(client, t2["token"], "dev-dup")
    assert dup.status_code == 409
    assert dup.json()["code"] == 1005
    assert dup.json()["message"] == "设备标识已存在"
    with app.state.session_factory() as db:
        row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.name == "重复B"))
        assert row is not None and row.used_count == 0


def test_ac16_invalid_device_metadata(client, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="参数校验", max_uses=20)
    invalid_ids = ["ab", "x" * 129, "bad device!", "中文设备"]
    for device_id in invalid_ids:
        resp = support_002.register(client, token["token"], device_id)
        assert resp.status_code == 422 and resp.json()["code"] == 1001, device_id
    for spl in ("2025-01-02", "2025-13-01", "20250101", "not-spl"):
        resp = support_002.register(client, token["token"], "dev-spl", security_patch_level=spl)
        assert resp.status_code == 422 and resp.json()["code"] == 1001, spl
    for api_level in (19, 41):
        resp = support_002.register(client, token["token"], "dev-api", api_level=api_level)
        assert resp.status_code == 422 and resp.json()["code"] == 1001, api_level
    extra = client.post(
        "/api/device/v1/register",
        json={"enrollmentToken": token["token"], "deviceId": "dev-extra", "deviceTokenHash": "x"},
    )
    assert extra.status_code == 422 and extra.json()["code"] == 1001


def test_ac17_device_token_only_hash_stored(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="设备令牌脱敏")
    data = support_002.register(client, token["token"], "dev-secret").json()["data"]
    device_token = data["deviceToken"]
    assert device_token not in support_002.db_bytes(app).decode("utf-8", errors="ignore")
    with app.state.session_factory() as db:
        row = db.scalar(select(Device).where(Device.device_id == "dev-secret"))
        assert row is not None and row.device_token_hash == hash_token(device_token)
    audits = "".join((row.detail or "") for row in support.load_audits(app))
    assert device_token not in audits and hash_token(device_token) not in audits


def test_ac18_device_me_endpoint(client, app, base_data, admin_token):
    g = support_002.create_group(client, admin_token, name="me分组")
    token = support_002.create_token(
        client, admin_token, name="me令牌", group_ids=[g["id"]], max_uses=3
    )
    data = support_002.register(client, token["token"], "dev-me", brand="Samsung").json()["data"]
    me = client.get("/api/device/v1/me", headers=support_002.h(data["deviceToken"]))
    assert me.status_code == 200
    item = me.json()["data"]
    assert item["deviceId"] == "dev-me"
    assert item["brand"] == "Samsung"
    assert item["groupIds"] == [g["id"]]
    assert "deviceTokenHash" not in item and "tokenHash" not in item
    assert data["deviceToken"] not in me.text

    for headers in ({}, support_002.h("fake-device-token"), support_002.h(admin_token)):
        resp = client.get("/api/device/v1/me", headers=headers)
        assert resp.status_code == 401 and resp.json()["code"] == 1002
        assert resp.json()["message"] == DEVICE_TOKEN_MSG


def test_ac19_disable_retire_revokes_device_token(client, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="吊销设备令牌", max_uses=3)
    reg = support_002.register(client, token["token"], "dev-revoke-me").json()["data"]
    items = client.get("/api/devices", headers=support_002.h(admin_token)).json()["data"]["items"]
    device_pk = items[0]["id"]
    device_token = reg["deviceToken"]
    assert client.get("/api/device/v1/me", headers=support_002.h(device_token)).status_code == 200

    assert client.post(
        f"/api/devices/{device_pk}/disable", headers=support_002.h(admin_token)
    ).status_code == 200
    me = client.get("/api/device/v1/me", headers=support_002.h(device_token))
    assert me.status_code == 401 and me.json()["code"] == 1002
    assert me.json()["message"] == DEVICE_TOKEN_MSG

    assert client.post(
        f"/api/devices/{device_pk}/enable", headers=support_002.h(admin_token)
    ).status_code == 200
    me2 = client.get("/api/device/v1/me", headers=support_002.h(device_token))
    assert me2.status_code == 401 and me2.json()["code"] == 1002  # 启用不恢复旧令牌

    assert client.post(
        f"/api/devices/{device_pk}/retire", headers=support_002.h(admin_token)
    ).status_code == 200
    assert client.get("/api/device/v1/me", headers=support_002.h(device_token)).status_code == 401


def test_ac20_device_register_audit(client, app, base_data, admin_token):
    token = support_002.create_token(client, admin_token, name="注册审计")
    reg = support_002.register(client, token["token"], "dev-audit").json()["data"]
    audits = support.load_audits(app, "DEVICE_REGISTER")
    assert len(audits) == 1
    row = audits[0]
    assert row.actor_type == "DEVICE"
    assert isinstance(row.actor_id, int)
    assert row.result == "SUCCESS"
    assert "dev-audit" in (row.detail or "")
    assert reg["deviceToken"] not in (row.detail or "")
    assert token["token"] not in (row.detail or "")
    assert hash_token(reg["deviceToken"]) not in (row.detail or "")


def test_ac24_active_device_reregister_rotates_device_token(
    client, app, base_data, admin_token, frozen_clock
):
    """002 v1.1：ACTIVE 设备凭有效注册令牌重新注册换发新设备令牌（启用后恢复入网闭环）。"""
    h = support_002.h(admin_token)
    g1 = support_002.create_group(client, admin_token, name="重入网原组")
    t1 = support_002.create_token(
        client, admin_token, name="重入网令牌1", max_uses=1, group_ids=[g1["id"]]
    )
    first = support_002.register(
        client, t1["token"], "dev-re-enroll", serial="SN-OLD", brand="OldBrand"
    ).json()["data"]
    old_token = first["deviceToken"]
    items = client.get(
        "/api/devices", params={"keyword": "dev-re-enroll"}, headers=h
    ).json()["data"]["items"]
    pk = items[0]["id"]

    # 禁用→启用不恢复旧令牌；随后重新注册换发新令牌
    assert client.post(f"/api/devices/{pk}/disable", headers=h).status_code == 200
    assert client.post(f"/api/devices/{pk}/enable", headers=h).status_code == 200
    assert client.get("/api/device/v1/me", headers=support_002.h(old_token)).status_code == 401

    frozen_clock["ms"] += 60 * 1000
    g2 = support_002.create_group(client, admin_token, name="重入网新组")
    t2 = support_002.create_token(
        client, admin_token, name="重入网令牌2", max_uses=3, group_ids=[g1["id"], g2["id"]]
    )
    second = support_002.register(client, t2["token"], "dev-re-enroll", brand="NewBrand")
    assert second.status_code == 200, second.text
    data = second.json()["data"]
    new_token = data["deviceToken"]
    assert new_token != old_token
    assert data["deviceId"] == "dev-re-enroll"
    assert data["status"] == "ACTIVE"
    assert data["groupIds"] == [g1["id"], g2["id"]]
    assert data["registeredAt"] > first["registeredAt"]

    old_me = client.get("/api/device/v1/me", headers=support_002.h(old_token))
    assert old_me.status_code == 401 and old_me.json()["code"] == 1002
    assert old_me.json()["message"] == DEVICE_TOKEN_MSG
    new_me = client.get("/api/device/v1/me", headers=support_002.h(new_token))
    assert new_me.status_code == 200
    item = new_me.json()["data"]
    assert item["brand"] == "NewBrand" and item["serial"] == "SN-OLD"
    assert item["groupIds"] == [g1["id"], g2["id"]]
    assert new_token not in new_me.text

    with app.state.session_factory() as db:
        token_row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.name == "重入网令牌2"))
        assert token_row is not None and token_row.used_count == 1
        devices = db.scalars(select(Device).where(Device.device_id == "dev-re-enroll")).all()
        assert len(devices) == 1
        assert devices[0].device_token_hash == hash_token(new_token)
        members = db.scalars(
            select(DeviceGroupMember).where(DeviceGroupMember.device_id == devices[0].id)
        ).all()
        assert {row.group_id for row in members} == {g1["id"], g2["id"]}

    audits = support.load_audits(app, "DEVICE_REGISTER")
    assert len(audits) == 2
    assert "reEnrolled=True" in (audits[-1].detail or "")
    assert new_token not in (audits[-1].detail or "")
    assert old_token not in (audits[-1].detail or "")


def test_ac24_disabled_device_reregister_rejected(client, app, base_data, admin_token):
    """002 v1.1：禁用/退役设备仍占用 deviceId，重注册 409/1005 且不消耗令牌次数。"""
    h = support_002.h(admin_token)
    t1 = support_002.create_token(client, admin_token, name="占用令牌1")
    assert support_002.register(client, t1["token"], "dev-blocked").status_code == 200
    items = client.get(
        "/api/devices", params={"keyword": "dev-blocked"}, headers=h
    ).json()["data"]["items"]
    pk = items[0]["id"]

    assert client.post(f"/api/devices/{pk}/disable", headers=h).status_code == 200
    t2 = support_002.create_token(client, admin_token, name="占用令牌2", max_uses=3)
    dup = support_002.register(client, t2["token"], "dev-blocked")
    assert dup.status_code == 409 and dup.json()["code"] == 1005
    assert dup.json()["message"] == "设备标识已存在"

    assert client.post(f"/api/devices/{pk}/retire", headers=h).status_code == 200
    t3 = support_002.create_token(client, admin_token, name="占用令牌3", max_uses=3)
    dup_retired = support_002.register(client, t3["token"], "dev-blocked")
    assert dup_retired.status_code == 409 and dup_retired.json()["code"] == 1005

    with app.state.session_factory() as db:
        for name in ("占用令牌2", "占用令牌3"):
            row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.name == name))
            assert row is not None and row.used_count == 0
