"""003 AC-11~AC-16、AC-25~AC-30：在线状态派生、配置校验、列表 `online` 字段与筛选。

在线判定一律走 `presence.is_online()`（纯派生、无缓存）；TTL 边界用冻结时钟验证。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect

from app.core.config import Settings, get_settings
from app.core.permissions import all_keys
from tests import support, support_002
from tests.conftest import TEST_PASSWORD


def _new_device(client, admin_token, device_id: str, *, name: str = "在线令牌", **metadata):
    token = support_002.create_token(client, admin_token, name=name, max_uses=1)
    resp = support_002.register(client, token["token"], device_id, **metadata)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _heartbeat(client, device_token: str, body: dict | None = None):
    headers = support_002.h(device_token)
    if body is None:
        return client.post("/api/device/v1/heartbeat", headers=headers)
    return client.post("/api/device/v1/heartbeat", json=body, headers=headers)


def _list(client, admin_token, **params):
    resp = client.get("/api/devices", params=params, headers=support_002.h(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _device_ids(data) -> list[str]:
    return sorted(item["deviceId"] for item in data["items"])


def _device_pk(client, admin_token, device_id: str) -> int:
    items = client.get(
        "/api/devices", params={"keyword": device_id}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    return next(item["id"] for item in items if item["deviceId"] == device_id)


# --------------------------------------------------------------------------- #
# AC-11 从未心跳（last_seen_at 为 NULL）→ 离线
# --------------------------------------------------------------------------- #
def test_ac11_never_heartbeat_is_offline(client, app, base_data, admin_token, frozen_clock):
    # AC-11
    data = _new_device(client, admin_token, "pres-ac11", name="在线-11")

    item = _list(client, admin_token, keyword="pres-ac11")["items"][0]
    assert item["online"] is False
    assert item["lastSeenAt"] is None

    me = client.get("/api/device/v1/me", headers=support_002.h(data["deviceToken"]))
    assert me.status_code == 200
    assert me.json()["data"]["online"] is False
    assert me.json()["data"]["lastSeenAt"] is None


# --------------------------------------------------------------------------- #
# AC-12 now - last_seen_at == TTL 仍在线（闭区间）
# --------------------------------------------------------------------------- #
def test_ac12_online_at_exact_ttl_boundary(client, app, base_data, admin_token, frozen_clock):
    # AC-12
    ttl = client.app.state.settings.HEARTBEAT_ONLINE_TTL_SECONDS
    assert ttl == 90
    data = _new_device(client, admin_token, "pres-ac12", name="在线-12")
    assert _heartbeat(client, data["deviceToken"], {}).status_code == 200

    frozen_clock["ms"] += ttl * 1000  # now - last_seen_at == TTL
    assert _list(client, admin_token, keyword="pres-ac12")["items"][0]["online"] is True
    me = client.get("/api/device/v1/me", headers=support_002.h(data["deviceToken"]))
    assert me.json()["data"]["online"] is True


# --------------------------------------------------------------------------- #
# AC-13 超过 TTL 1 秒即翻转为离线
# --------------------------------------------------------------------------- #
def test_ac13_offline_after_ttl_exceeded(client, app, base_data, admin_token, frozen_clock):
    # AC-13
    ttl = client.app.state.settings.HEARTBEAT_ONLINE_TTL_SECONDS
    data = _new_device(client, admin_token, "pres-ac13", name="在线-13")
    assert _heartbeat(client, data["deviceToken"], {}).status_code == 200
    assert _list(client, admin_token, keyword="pres-ac13")["items"][0]["online"] is True

    frozen_clock["ms"] += (ttl + 1) * 1000
    assert _list(client, admin_token, keyword="pres-ac13")["items"][0]["online"] is False
    me = client.get("/api/device/v1/me", headers=support_002.h(data["deviceToken"]))
    assert me.json()["data"]["online"] is False


# --------------------------------------------------------------------------- #
# AC-14 device 表无 online 列（不新增迁移、不冗余存储）
# --------------------------------------------------------------------------- #
def test_ac14_device_table_has_no_online_column(app, base_data, frozen_clock):
    # AC-14
    columns = {col["name"] for col in inspect(app.state.engine).get_columns("device")}
    assert "online" not in columns
    assert {"device_id", "device_token_hash", "last_seen_at", "updated_at"} <= columns


# --------------------------------------------------------------------------- #
# AC-15 默认配置 60/90；环境变量覆盖后响应与判定阈值同步变化
# --------------------------------------------------------------------------- #
def test_ac15_heartbeat_config_defaults_and_env_override(
    client, app, base_data, admin_token, frozen_clock, monkeypatch
):
    # AC-15
    defaults = Settings()
    assert defaults.HEARTBEAT_INTERVAL_SECONDS == 60
    assert defaults.HEARTBEAT_ONLINE_TTL_SECONDS == 90

    data = _new_device(client, admin_token, "pres-ac15", name="在线-15")
    base_ms = frozen_clock["ms"]

    monkeypatch.setenv("HEARTBEAT_INTERVAL_SECONDS", "30")
    monkeypatch.setenv("HEARTBEAT_ONLINE_TTL_SECONDS", "45")
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.HEARTBEAT_INTERVAL_SECONDS == 30
        assert settings.HEARTBEAT_ONLINE_TTL_SECONDS == 45

        resp = _heartbeat(client, data["deviceToken"], {})
        assert resp.status_code == 200
        assert resp.json()["data"]["nextHeartbeatSeconds"] == 30

        frozen_clock["ms"] = base_ms + 45_000
        assert _list(client, admin_token, keyword="pres-ac15")["items"][0]["online"] is True
        frozen_clock["ms"] = base_ms + 46_000
        assert _list(client, admin_token, keyword="pres-ac15")["items"][0]["online"] is False
    finally:
        get_settings.cache_clear()
        frozen_clock["ms"] = base_ms


# --------------------------------------------------------------------------- #
# AC-16 TTL < interval / 越界取值 → Settings 构造即失败
# --------------------------------------------------------------------------- #
def test_ac16_invalid_heartbeat_settings_rejected():
    # AC-16
    invalid_kwargs = (
        {"HEARTBEAT_INTERVAL_SECONDS": 120, "HEARTBEAT_ONLINE_TTL_SECONDS": 90},  # TTL < interval
        {"HEARTBEAT_INTERVAL_SECONDS": 10, "HEARTBEAT_ONLINE_TTL_SECONDS": 9},  # TTL < 10
        {"HEARTBEAT_INTERVAL_SECONDS": 5},  # interval < 10
        {"HEARTBEAT_INTERVAL_SECONDS": 3601},  # interval > 3600
        {"HEARTBEAT_ONLINE_TTL_SECONDS": 3601},  # TTL > 3600
    )
    for kwargs in invalid_kwargs:
        with pytest.raises(ValidationError):
            Settings(**kwargs)

    boundary = Settings(HEARTBEAT_INTERVAL_SECONDS=10, HEARTBEAT_ONLINE_TTL_SECONDS=10)
    assert boundary.HEARTBEAT_INTERVAL_SECONDS == 10
    assert boundary.HEARTBEAT_ONLINE_TTL_SECONDS == 10


# --------------------------------------------------------------------------- #
# AC-25 列表每项新增 online（与设备端同一派生函数）并保留 lastSeenAt
# --------------------------------------------------------------------------- #
def test_ac25_list_items_expose_online_and_last_seen(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-25
    fresh = _new_device(client, admin_token, "pres-ac25-a", name="在线-25A")
    _new_device(client, admin_token, "pres-ac25-b", name="在线-25B")
    assert _heartbeat(client, fresh["deviceToken"], {}).status_code == 200

    resp = client.get(
        "/api/devices", params={"keyword": "pres-ac25"}, headers=support_002.h(admin_token)
    )
    assert resp.status_code == 200
    mapping = {item["deviceId"]: item for item in resp.json()["data"]["items"]}
    assert set(mapping) == {"pres-ac25-a", "pres-ac25-b"}
    assert mapping["pres-ac25-a"]["online"] is True
    assert mapping["pres-ac25-b"]["online"] is False
    assert isinstance(mapping["pres-ac25-a"]["online"], bool)
    assert mapping["pres-ac25-a"]["lastSeenAt"] is not None
    assert mapping["pres-ac25-b"]["lastSeenAt"] is None
    assert "deviceTokenHash" not in resp.text
    assert "tokenHash" not in resp.text


# --------------------------------------------------------------------------- #
# AC-26 online=true 只返回在线；online=false 只返回离线（含从未心跳）
# --------------------------------------------------------------------------- #
def test_ac26_online_filter_true_and_false(client, app, base_data, admin_token, frozen_clock):
    # AC-26
    ttl = client.app.state.settings.HEARTBEAT_ONLINE_TTL_SECONDS
    first = _new_device(client, admin_token, "pres-ac26-a", name="在线-26A")
    second = _new_device(client, admin_token, "pres-ac26-b", name="在线-26B")
    _new_device(client, admin_token, "pres-ac26-c", name="在线-26C")  # 从未心跳

    assert _heartbeat(client, first["deviceToken"], {}).status_code == 200
    frozen_clock["ms"] += (ttl + 10) * 1000  # A 翻转为离线
    assert _heartbeat(client, second["deviceToken"], {}).status_code == 200

    online_true = _list(client, admin_token, online="true", keyword="pres-ac26")
    assert online_true["total"] == 1
    assert [item["deviceId"] for item in online_true["items"]] == ["pres-ac26-b"]

    online_false = _list(client, admin_token, online="false", keyword="pres-ac26")
    assert online_false["total"] == 2
    assert _device_ids(online_false) == ["pres-ac26-a", "pres-ac26-c"]

    plain = _list(client, admin_token, keyword="pres-ac26")
    assert plain["total"] == 3
    assert _device_ids(plain) == ["pres-ac26-a", "pres-ac26-b", "pres-ac26-c"]


# --------------------------------------------------------------------------- #
# AC-27 online 与 keyword / groupId / status / page / size 可组合
# --------------------------------------------------------------------------- #
def test_ac27_online_filter_combines_with_other_filters(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-27
    admin_headers = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="在线筛选组")
    first = _new_device(client, admin_token, "pres-ac27-a", name="在线-27A", brand="Pixel")
    _new_device(client, admin_token, "pres-ac27-b", name="在线-27B", brand="Pixel")
    third = _new_device(client, admin_token, "pres-ac27-c", name="在线-27C", brand="Xiaomi")
    pks = [
        _device_pk(client, admin_token, device_id)
        for device_id in ("pres-ac27-a", "pres-ac27-b", "pres-ac27-c")
    ]
    added = client.post(
        f"/api/device-groups/{group['id']}/members",
        json={"deviceIds": pks},
        headers=admin_headers,
    )
    assert added.status_code == 200

    assert _heartbeat(client, first["deviceToken"], {}).status_code == 200
    assert _heartbeat(client, third["deviceToken"], {}).status_code == 200
    assert client.post(f"/api/devices/{pks[1]}/disable", headers=admin_headers).status_code == 200

    by_keyword = _list(client, admin_token, online="true", keyword="pres-ac27")
    assert _device_ids(by_keyword) == ["pres-ac27-a", "pres-ac27-c"]

    by_group = _list(client, admin_token, online="true", groupId=group["id"])
    assert _device_ids(by_group) == ["pres-ac27-a", "pres-ac27-c"]

    by_status = _list(client, admin_token, online="true", status="ACTIVE", groupId=group["id"])
    assert _device_ids(by_status) == ["pres-ac27-a", "pres-ac27-c"]

    offline_disabled = _list(
        client, admin_token, online="false", status="DISABLED", groupId=group["id"]
    )
    assert [item["deviceId"] for item in offline_disabled["items"]] == ["pres-ac27-b"]

    paged = _list(client, admin_token, online="true", page=1, size=1)
    assert len(paged["items"]) == 1
    assert paged["total"] == 2
    assert paged["page"] == 1 and paged["size"] == 1

    no_filter = _list(client, admin_token, groupId=group["id"])
    assert no_filter["total"] == 3
    assert _device_ids(no_filter) == ["pres-ac27-a", "pres-ac27-b", "pres-ac27-c"]


# --------------------------------------------------------------------------- #
# AC-28 不新增权限键（仍 25）；默认角色访问新筛选与模拟心跳 403/1003
# --------------------------------------------------------------------------- #
def test_ac28_permission_keys_unchanged_and_default_role_denied(
    client, app, public_pem, base_data, admin_token, frozen_clock
):
    # AC-28
    assert len(all_keys()) == 37  # 004：25 → 37（策略管理 12 项）
    groups = client.get("/api/permissions", headers=support_002.h(admin_token)).json()["data"]
    assert [len(group["interfaces"]) for group in groups] == [5, 10, 10, 12]
    assert {item["key"] for group in groups for item in group["interfaces"]} == set(all_keys())

    data = _new_device(client, admin_token, "pres-ac28", name="在线-28")
    pk = _device_pk(client, admin_token, "pres-ac28")

    support.create_admin(
        app,
        username="pres-default-user",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
    )
    login, _ = support.full_login(client, public_pem, "pres-default-user", TEST_PASSWORD)
    headers = support_002.h(login["accessToken"])

    denied_list = client.get("/api/devices", params={"online": "true"}, headers=headers)
    assert denied_list.status_code == 403
    assert denied_list.json()["code"] == 1003

    denied_sim = client.post(f"/api/devices/{pk}/simulate-heartbeat", headers=headers)
    assert denied_sim.status_code == 403
    assert denied_sim.json()["code"] == 1003

    assert len(support.load_audits(app, "ACCESS_DENIED")) >= 2
    # 设备端心跳不依赖管理台权限键
    assert _heartbeat(client, data["deviceToken"], {}).status_code == 200


# --------------------------------------------------------------------------- #
# AC-29 online 非布尔值 → 422/1001；既有分页边界保持 422/1001
# --------------------------------------------------------------------------- #
def test_ac29_invalid_online_param_and_paging_bounds(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-29
    headers = support_002.h(admin_token)
    for params in ({"online": "abc"}, {"online": "1.5"}, {"page": 0}, {"size": 101}):
        resp = client.get("/api/devices", params=params, headers=headers)
        assert resp.status_code == 422, params
        assert resp.json()["code"] == 1001, params


# --------------------------------------------------------------------------- #
# AC-30 同进程无缓存：心跳后立即可命中，推进时钟超过 TTL 同一查询变离线
# --------------------------------------------------------------------------- #
def test_ac30_online_is_derived_without_cache(client, app, base_data, admin_token, frozen_clock):
    # AC-30
    ttl = client.app.state.settings.HEARTBEAT_ONLINE_TTL_SECONDS
    data = _new_device(client, admin_token, "pres-ac30", name="在线-30")

    assert _heartbeat(client, data["deviceToken"], {}).status_code == 200
    assert _list(client, admin_token, online="true", keyword="pres-ac30")["total"] == 1

    frozen_clock["ms"] += (ttl + 1) * 1000
    assert _list(client, admin_token, online="true", keyword="pres-ac30")["total"] == 0
    assert _list(client, admin_token, online="false", keyword="pres-ac30")["total"] == 1
