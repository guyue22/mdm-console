"""003 AC-01~AC-10、AC-17~AC-24：设备端心跳、元数据合并与 `DEVICE_METADATA_CHANGED` 审计。

冻结时钟统一用 `frozen_clock`（改 `["ms"]` 做时间旅行），禁止 sleep。
"""

from __future__ import annotations

import json
import re

from sqlalchemy import select

from app.core import clock
from app.models import Device
from tests import support, support_002

DEVICE_TOKEN_MSG = "设备令牌无效或已失效"
AUDIT_ACTION = "DEVICE_METADATA_CHANGED"

SNAPSHOT_FIELDS = (
    "id",
    "device_id",
    "device_token_hash",
    "serial",
    "brand",
    "model",
    "android_version",
    "api_level",
    "rom",
    "security_patch_level",
    "status",
    "department",
    "owner",
    "location",
    "asset_no",
    "registered_at",
    "last_seen_at",
    "created_at",
    "updated_at",
)


def _new_device(
    client, admin_token, device_id: str, *, name: str = "心跳令牌", **metadata
):
    """发放一次性注册令牌并真实注册一台设备，返回 `{deviceToken, groupIds, ...}`。"""
    token = support_002.create_token(client, admin_token, name=name, max_uses=1)
    resp = support_002.register(client, token["token"], device_id, **metadata)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _snapshot(app, device_id: str) -> dict:
    with app.state.session_factory() as db:
        row = db.scalar(select(Device).where(Device.device_id == device_id))
        assert row is not None, device_id
        return {field: getattr(row, field) for field in SNAPSHOT_FIELDS}


def _device_pk(client, admin_token, device_id: str) -> int:
    items = client.get(
        "/api/devices", params={"keyword": device_id}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    return next(item["id"] for item in items if item["deviceId"] == device_id)


def _heartbeat(client, device_token: str, body: dict | None = None):
    headers = support_002.h(device_token)
    if body is None:
        return client.post("/api/device/v1/heartbeat", headers=headers)
    return client.post("/api/device/v1/heartbeat", json=body, headers=headers)


# --------------------------------------------------------------------------- #
# AC-01 心跳成功：last_seen_at 更新 + 响应结构
# --------------------------------------------------------------------------- #
def test_ac01_heartbeat_updates_last_seen_at(client, app, base_data, admin_token, frozen_clock):
    # AC-01
    data = _new_device(client, admin_token, "hb-ac01", name="心跳-01")
    assert _snapshot(app, "hb-ac01")["last_seen_at"] is None

    resp = _heartbeat(client, data["deviceToken"], {})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == 0
    result = body["data"]
    assert set(result.keys()) == {
        "serverTime",
        "nextHeartbeatSeconds",
        "lastSeenAt",
        "metadataChanged",
    }
    assert result["metadataChanged"] is False
    now = clock.now()
    assert _snapshot(app, "hb-ac01")["last_seen_at"] == now
    assert result["lastSeenAt"] == clock.to_iso(now)
    assert result["serverTime"] == result["lastSeenAt"]


# --------------------------------------------------------------------------- #
# AC-02 响应时间格式与 nextHeartbeatSeconds
# --------------------------------------------------------------------------- #
def test_ac02_heartbeat_response_format(client, app, base_data, admin_token, frozen_clock):
    # AC-02
    settings = client.app.state.settings
    data = _new_device(client, admin_token, "hb-ac02", name="心跳-02")

    result = _heartbeat(client, data["deviceToken"], {}).json()["data"]
    iso = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
    assert iso.match(result["serverTime"])
    assert iso.match(result["lastSeenAt"])
    assert result["nextHeartbeatSeconds"] == settings.HEARTBEAT_INTERVAL_SECONDS
    assert result["nextHeartbeatSeconds"] == 60


# --------------------------------------------------------------------------- #
# AC-03 鉴权失败：无令牌 / 伪造令牌 / 管理台 access token → 401/1002
# --------------------------------------------------------------------------- #
def test_ac03_heartbeat_auth_failures(client, app, base_data, admin_token, frozen_clock):
    # AC-03
    _new_device(client, admin_token, "hb-ac03", name="心跳-03")

    for headers in ({}, support_002.h("fake-device-token"), support_002.h(admin_token)):
        resp = client.post("/api/device/v1/heartbeat", json={}, headers=headers)
        assert resp.status_code == 401, headers
        assert resp.json()["code"] == 1002
        assert resp.json()["message"] == DEVICE_TOKEN_MSG
    assert _snapshot(app, "hb-ac03")["last_seen_at"] is None


# --------------------------------------------------------------------------- #
# AC-04 设备禁用 / 退役 / 删除后原令牌心跳 401/1002
# --------------------------------------------------------------------------- #
def test_ac04_heartbeat_rejected_when_device_not_active(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-04
    admin_headers = support_002.h(admin_token)
    tokens: dict[str, str] = {}
    for suffix, label in (("disable", "禁用"), ("retire", "退役"), ("delete", "删除")):
        device_id = f"hb-ac04-{suffix}"
        data = _new_device(client, admin_token, device_id, name=f"心跳-{label}")
        tokens[suffix] = data["deviceToken"]
        pk = _device_pk(client, admin_token, device_id)
        if suffix == "delete":
            assert client.delete(f"/api/devices/{pk}", headers=admin_headers).status_code == 200
        else:
            resp = client.post(f"/api/devices/{pk}/{suffix}", headers=admin_headers)
            assert resp.status_code == 200, resp.text

    for suffix in ("disable", "retire", "delete"):
        resp = _heartbeat(client, tokens[suffix], {})
        assert resp.status_code == 401, suffix
        assert resp.json()["code"] == 1002
        assert resp.json()["message"] == DEVICE_TOKEN_MSG


# --------------------------------------------------------------------------- #
# AC-05 连续心跳不写审计（心跳不逐条审计）
# --------------------------------------------------------------------------- #
def test_ac05_repeated_heartbeat_writes_no_audit(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-05
    data = _new_device(client, admin_token, "hb-ac05", name="心跳-05")
    before = len(support.load_audits(app))

    for _ in range(3):
        assert _heartbeat(client, data["deviceToken"], {}).status_code == 200

    assert len(support.load_audits(app)) == before
    assert support.load_audits(app, AUDIT_ACTION) == []


# --------------------------------------------------------------------------- #
# AC-06 无 body 与空对象 {} 均可心跳
# --------------------------------------------------------------------------- #
def test_ac06_heartbeat_body_is_optional(client, app, base_data, admin_token, frozen_clock):
    # AC-06
    data = _new_device(client, admin_token, "hb-ac06", name="心跳-06")
    headers = support_002.h(data["deviceToken"])

    no_body = client.post("/api/device/v1/heartbeat", headers=headers)
    assert no_body.status_code == 200, no_body.text
    assert no_body.json()["data"]["metadataChanged"] is False

    frozen_clock["ms"] += 1_000
    empty_object = client.post("/api/device/v1/heartbeat", json={}, headers=headers)
    assert empty_object.status_code == 200, empty_object.text
    assert empty_object.json()["data"]["metadataChanged"] is False
    assert empty_object.json()["data"]["lastSeenAt"] == clock.to_iso(clock.now())


# --------------------------------------------------------------------------- #
# AC-07 非法字段 → 422/1001，且不更新 last_seen_at
# --------------------------------------------------------------------------- #
def test_ac07_heartbeat_invalid_payload(client, app, base_data, admin_token, frozen_clock):
    # AC-07
    data = _new_device(client, admin_token, "hb-ac07", name="心跳-07")
    headers = support_002.h(data["deviceToken"])

    bad_bodies = [
        {"batteryLevel": 88},
        {"foo": "bar"},
        {"apiLevel": 19},
        {"apiLevel": 41},
        {"securityPatchLevel": "2026-13-01"},
        {"securityPatchLevel": "2026-01-02"},
        {"androidVersion": "v" * 33},
    ]
    for body in bad_bodies:
        resp = client.post("/api/device/v1/heartbeat", json=body, headers=headers)
        assert resp.status_code == 422, body
        assert resp.json()["code"] == 1001, body

    assert _snapshot(app, "hb-ac07")["last_seen_at"] is None


# --------------------------------------------------------------------------- #
# AC-08 心跳与 me 不回显令牌/哈希；me 新增 online 且跟随派生规则
# --------------------------------------------------------------------------- #
def test_ac08_heartbeat_and_me_never_echo_tokens(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-08
    data = _new_device(client, admin_token, "hb-ac08", name="心跳-08")
    headers = support_002.h(data["deviceToken"])
    token_hash = _snapshot(app, "hb-ac08")["device_token_hash"]

    me_before = client.get("/api/device/v1/me", headers=headers)
    assert me_before.status_code == 200
    assert me_before.json()["data"]["online"] is False

    hb = _heartbeat(client, data["deviceToken"], {})
    assert hb.status_code == 200
    assert data["deviceToken"] not in hb.text
    assert token_hash not in hb.text

    me_after = client.get("/api/device/v1/me", headers=headers)
    assert me_after.status_code == 200
    assert me_after.json()["data"]["online"] is True
    assert "deviceTokenHash" not in me_after.text
    assert data["deviceToken"] not in me_after.text
    assert token_hash not in me_after.text


# --------------------------------------------------------------------------- #
# AC-09 心跳不改动状态、归属资产与非心跳列
# --------------------------------------------------------------------------- #
def test_ac09_heartbeat_keeps_other_columns(client, app, base_data, admin_token, frozen_clock):
    # AC-09
    data = _new_device(
        client,
        admin_token,
        "hb-ac09",
        name="心跳-09",
        serial="SN-AC09",
        brand="Pixel",
        model="P8",
        android_version="14",
        api_level=33,
        rom="Android 14",
        security_patch_level="2026-01-01",
    )
    pk = _device_pk(client, admin_token, "hb-ac09")
    patched = client.patch(
        f"/api/devices/{pk}",
        json={"department": "研发部", "owner": "张三", "location": "深圳", "assetNo": "AS-09"},
        headers=support_002.h(admin_token),
    )
    assert patched.status_code == 200, patched.text

    before = _snapshot(app, "hb-ac09")
    resp = _heartbeat(client, data["deviceToken"], {"androidVersion": "15", "apiLevel": 35})
    assert resp.status_code == 200
    assert resp.json()["data"]["metadataChanged"] is True

    after = _snapshot(app, "hb-ac09")
    untouched = (
        "device_id",
        "device_token_hash",
        "serial",
        "brand",
        "model",
        "status",
        "department",
        "owner",
        "location",
        "asset_no",
        "registered_at",
        "created_at",
    )
    for field in untouched:
        assert after[field] == before[field], field


# --------------------------------------------------------------------------- #
# AC-10 updated_at 只在元数据变更时刷新
# --------------------------------------------------------------------------- #
def test_ac10_updated_at_only_refreshed_on_metadata_change(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-10
    data = _new_device(client, admin_token, "hb-ac10", name="心跳-10", rom="ROM-1")
    registered_updated_at = _snapshot(app, "hb-ac10")["updated_at"]

    frozen_clock["ms"] += 5_000
    plain = _heartbeat(client, data["deviceToken"], {})
    assert plain.json()["data"]["metadataChanged"] is False
    assert _snapshot(app, "hb-ac10")["updated_at"] == registered_updated_at

    frozen_clock["ms"] += 5_000
    changed = _heartbeat(client, data["deviceToken"], {"rom": "ROM-2"})
    assert changed.json()["data"]["metadataChanged"] is True
    now = clock.now()
    assert now != registered_updated_at
    assert _snapshot(app, "hb-ac10")["updated_at"] == now


# --------------------------------------------------------------------------- #
# AC-17 心跳上报与现值不同 → 更新 4 个元数据列 + metadataChanged=true
# --------------------------------------------------------------------------- #
def test_ac17_heartbeat_updates_metadata_columns(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-17
    data = _new_device(
        client,
        admin_token,
        "hb-ac17",
        name="心跳-17",
        android_version="14",
        api_level=33,
        rom="MIUI 14",
        security_patch_level="2026-01-01",
    )
    frozen_clock["ms"] += 1_000
    payload = {
        "androidVersion": "15",
        "apiLevel": 35,
        "rom": "HyperOS 1.0",
        "securityPatchLevel": "2026-05-05",
    }
    resp = _heartbeat(client, data["deviceToken"], payload)
    assert resp.status_code == 200
    assert resp.json()["data"]["metadataChanged"] is True

    snap = _snapshot(app, "hb-ac17")
    assert snap["android_version"] == "15"
    assert snap["api_level"] == 35
    assert snap["rom"] == "HyperOS 1.0"
    assert snap["security_patch_level"] == "2026-05-05"


# --------------------------------------------------------------------------- #
# AC-18 未出现或显式 null 的字段不参与更新、不置空
# --------------------------------------------------------------------------- #
def test_ac18_absent_or_null_fields_keep_current_values(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-18
    data = _new_device(
        client,
        admin_token,
        "hb-ac18",
        name="心跳-18",
        android_version="14",
        api_level=33,
        rom="MIUI 14",
        security_patch_level="2026-01-01",
    )
    headers = support_002.h(data["deviceToken"])

    all_null = client.post(
        "/api/device/v1/heartbeat",
        json={"androidVersion": None, "apiLevel": None, "rom": None, "securityPatchLevel": None},
        headers=headers,
    )
    assert all_null.status_code == 200
    assert all_null.json()["data"]["metadataChanged"] is False

    partial = client.post(
        "/api/device/v1/heartbeat", json={"rom": "NewROM", "apiLevel": None}, headers=headers
    )
    assert partial.status_code == 200
    assert partial.json()["data"]["metadataChanged"] is True

    snap = _snapshot(app, "hb-ac18")
    assert snap["rom"] == "NewROM"
    assert snap["android_version"] == "14"
    assert snap["api_level"] == 33
    assert snap["security_patch_level"] == "2026-01-01"


# --------------------------------------------------------------------------- #
# AC-19 上报值与现值完全相同 → 不更新、不写审计
# --------------------------------------------------------------------------- #
def test_ac19_same_values_no_update_no_audit(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-19
    data = _new_device(
        client,
        admin_token,
        "hb-ac19",
        name="心跳-19",
        android_version="14",
        api_level=33,
        rom="MIUI 14",
        security_patch_level="2026-01-01",
    )
    before_snap = _snapshot(app, "hb-ac19")
    before_audits = len(support.load_audits(app))

    resp = _heartbeat(
        client,
        data["deviceToken"],
        {
            "androidVersion": "14",
            "apiLevel": 33,
            "rom": "MIUI 14",
            "securityPatchLevel": "2026-01-01",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["metadataChanged"] is False
    assert len(support.load_audits(app)) == before_audits

    after_snap = _snapshot(app, "hb-ac19")
    assert after_snap["updated_at"] == before_snap["updated_at"]
    assert after_snap["last_seen_at"] is not None


# --------------------------------------------------------------------------- #
# AC-20 元数据变更写 1 条 DEVICE_METADATA_CHANGED（字段级前后值）
# --------------------------------------------------------------------------- #
def test_ac20_metadata_change_writes_audit(client, app, base_data, admin_token, frozen_clock):
    # AC-20
    data = _new_device(client, admin_token, "hb-ac20", name="心跳-20", rom="ROM-A")
    device_pk = _snapshot(app, "hb-ac20")["id"]

    resp = _heartbeat(client, data["deviceToken"], {"rom": "ROM-B"})
    assert resp.status_code == 200
    assert resp.json()["data"]["metadataChanged"] is True

    audits = support.load_audits(app, AUDIT_ACTION)
    assert len(audits) == 1
    row = audits[0]
    assert row.actor_type == "DEVICE"
    assert row.actor_id == device_pk
    assert row.target_type == "DEVICE"
    assert row.target_id == "hb-ac20"
    assert row.result == "SUCCESS"
    detail = json.loads(row.detail or "{}")
    assert detail == {
        "deviceId": "hb-ac20",
        "changes": {"rom": {"from": "ROM-A", "to": "ROM-B"}},
    }


# --------------------------------------------------------------------------- #
# AC-21 多字段同时变更只写 1 条审计
# --------------------------------------------------------------------------- #
def test_ac21_multiple_changes_single_audit(client, app, base_data, admin_token, frozen_clock):
    # AC-21
    data = _new_device(
        client,
        admin_token,
        "hb-ac21",
        name="心跳-21",
        android_version="14",
        api_level=33,
        rom="ROM-A",
        security_patch_level="2026-01-01",
    )
    payload = {
        "androidVersion": "15",
        "apiLevel": 35,
        "rom": "ROM-B",
        "securityPatchLevel": "2026-05-05",
    }
    resp = _heartbeat(client, data["deviceToken"], payload)
    assert resp.json()["data"]["metadataChanged"] is True

    audits = support.load_audits(app, AUDIT_ACTION)
    assert len(audits) == 1
    changes = json.loads(audits[0].detail)["changes"]
    assert set(changes) == {"androidVersion", "apiLevel", "rom", "securityPatchLevel"}
    assert changes["androidVersion"] == {"from": "14", "to": "15"}
    assert changes["apiLevel"] == {"from": 33, "to": 35}
    assert changes["securityPatchLevel"] == {"from": "2026-01-01", "to": "2026-05-05"}


# --------------------------------------------------------------------------- #
# AC-22 连续两次变更写 2 条审计，第二条 from 为第一次更新后的值
# --------------------------------------------------------------------------- #
def test_ac22_consecutive_changes_chain_from_values(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-22
    data = _new_device(client, admin_token, "hb-ac22", name="心跳-22", android_version="14")

    assert _heartbeat(
        client, data["deviceToken"], {"androidVersion": "15"}
    ).json()["data"]["metadataChanged"] is True
    frozen_clock["ms"] += 1_000
    assert _heartbeat(
        client, data["deviceToken"], {"androidVersion": "16"}
    ).json()["data"]["metadataChanged"] is True

    audits = support.load_audits(app, AUDIT_ACTION)
    assert len(audits) == 2
    first = json.loads(audits[0].detail)["changes"]["androidVersion"]
    second = json.loads(audits[1].detail)["changes"]["androidVersion"]
    assert first == {"from": "14", "to": "15"}
    assert second == {"from": "15", "to": "16"}


# --------------------------------------------------------------------------- #
# AC-23 me 与列表返回新值；无变化心跳期间审计计数不增长
# --------------------------------------------------------------------------- #
def test_ac23_me_and_list_reflect_new_metadata(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-23
    data = _new_device(
        client,
        admin_token,
        "hb-ac23",
        name="心跳-23",
        android_version="14",
        api_level=33,
    )
    _heartbeat(client, data["deviceToken"], {"androidVersion": "15", "apiLevel": 35})

    me = client.get("/api/device/v1/me", headers=support_002.h(data["deviceToken"]))
    assert me.status_code == 200
    assert me.json()["data"]["androidVersion"] == "15"
    assert me.json()["data"]["apiLevel"] == 35

    items = client.get(
        "/api/devices", params={"keyword": "hb-ac23"}, headers=support_002.h(admin_token)
    ).json()["data"]["items"]
    assert items[0]["androidVersion"] == "15"
    assert items[0]["apiLevel"] == 35

    count_before = len(support.load_audits(app, AUDIT_ACTION))
    for _ in range(4):
        resp = _heartbeat(client, data["deviceToken"], {"androidVersion": "15", "apiLevel": 35})
        assert resp.json()["data"]["metadataChanged"] is False
    assert len(support.load_audits(app, AUDIT_ACTION)) == count_before


# --------------------------------------------------------------------------- #
# AC-24 审计 detail 不含令牌 / 哈希 / 请求头
# --------------------------------------------------------------------------- #
def test_ac24_metadata_audit_detail_has_no_secrets(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-24
    data = _new_device(client, admin_token, "hb-ac24", name="心跳-24", rom="ROM-X")
    token_hash = _snapshot(app, "hb-ac24")["device_token_hash"]

    resp = _heartbeat(client, data["deviceToken"], {"rom": "ROM-Y", "apiLevel": 35})
    assert resp.json()["data"]["metadataChanged"] is True

    detail = support.load_audits(app, AUDIT_ACTION)[0].detail or ""
    assert data["deviceToken"] not in detail
    assert token_hash not in detail
    assert re.search(r"[0-9a-f]{64}", detail) is None
    assert "Authorization" not in detail
    assert "Bearer" not in detail
    parsed = json.loads(detail)
    assert set(parsed.keys()) == {"deviceId", "changes"}


# --------------------------------------------------------------------------- #
# AC-21 超长 detail 退化：合法 JSON、≤ 500 字符、只留变更字段名（真实 + 模拟）
# --------------------------------------------------------------------------- #
def test_ac21_metadata_detail_over_500_chars_degrades_to_valid_json(
    client, app, base_data, admin_token, frozen_clock
):
    # AC-21（spec v1.1 §4.4：`audit_log.detail` 列上限 500，超长退化为仅字段名）
    long_id = "hb-dim-" + "z" * 121  # 128 字符，deviceId 合法上限（z 非十六进制，便于 hex 断言）
    assert len(long_id) == 128
    old_rom = "R" * 64
    new_rom = "S" * 64
    old_spl = "2026-01-01"
    new_spl = "2026-05-05"
    old_android = "o" * 32
    new_android = "v" * 32

    data = _new_device(
        client,
        admin_token,
        long_id,
        name="心跳-超长detail",
        android_version=old_android,
        api_level=33,
        rom=old_rom,
        security_patch_level=old_spl,
    )
    payload = {
        "androidVersion": new_android,
        "apiLevel": 35,
        "rom": new_rom,
        "securityPatchLevel": new_spl,
    }
    full = json.dumps(
        {
            "deviceId": long_id,
            "changes": {
                "androidVersion": {"from": old_android, "to": new_android},
                "apiLevel": {"from": 33, "to": 35},
                "rom": {"from": old_rom, "to": new_rom},
                "securityPatchLevel": {"from": old_spl, "to": new_spl},
            },
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    assert len(full) > 500  # 确认确实进入退化分支

    resp = _heartbeat(client, data["deviceToken"], payload)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["metadataChanged"] is True

    audits = support.load_audits(app, AUDIT_ACTION)
    assert len(audits) == 1
    detail = audits[0].detail or ""
    assert len(detail) <= 500
    obj = json.loads(detail)
    assert obj["deviceId"] == long_id
    assert obj["truncated"] is True
    assert obj["changed"] == ["androidVersion", "apiLevel", "rom", "securityPatchLevel"]
    assert set(obj["changed"]) == {"androidVersion", "apiLevel", "rom", "securityPatchLevel"}
    assert "changes" not in obj
    assert "simulated" not in obj
    assert data["deviceToken"] not in detail
    assert re.search(r"[0-9a-f]{64}", detail) is None

    snap = _snapshot(app, long_id)
    assert snap["android_version"] == new_android
    assert snap["api_level"] == 35
    assert snap["rom"] == new_rom
    assert snap["security_patch_level"] == new_spl

    # 模拟心跳在退化分支同样保留 simulated + truncated（AC-33）
    sim_id = "hb-sim-" + "y" * 121
    assert len(sim_id) == 128
    _new_device(
        client,
        admin_token,
        sim_id,
        name="心跳-超长detail-模拟",
        android_version=old_android,
        api_level=33,
        rom=old_rom,
        security_patch_level=old_spl,
    )
    pk = int(_snapshot(app, sim_id)["id"])  # deviceId 128 字符超出 keyword 上限，直接取主键
    frozen_clock["ms"] += 1_000
    simulated = client.post(
        f"/api/devices/{pk}/simulate-heartbeat",
        json=payload,
        headers=support_002.h(admin_token),
    )
    assert simulated.status_code == 200, simulated.text
    assert simulated.json()["data"]["metadataChanged"] is True

    sim_audits = support.load_audits(app, AUDIT_ACTION)
    assert len(sim_audits) == 2
    sim_detail = sim_audits[1].detail or ""
    assert len(sim_detail) <= 500
    sim_obj = json.loads(sim_detail)
    assert sim_obj["deviceId"] == sim_id
    assert sim_obj["truncated"] is True
    assert sim_obj["simulated"] is True
    assert set(sim_obj["changed"]) == {
        "androidVersion",
        "apiLevel",
        "rom",
        "securityPatchLevel",
    }
    assert "changes" not in sim_obj
