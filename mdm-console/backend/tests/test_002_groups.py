"""002 AC-29~AC-36：分组 CRUD、多对多成员、幂等、ruleJson 与审计。"""

from __future__ import annotations

import json

from tests import support, support_002


def _seed_devices(client, admin_token, count: int) -> list[int]:
    pks = []
    for index in range(1, count + 1):
        token = support_002.create_token(client, admin_token, name=f"分组种子{index}", max_uses=1)
        assert support_002.register(client, token["token"], f"grp-dev-{index}").status_code == 200
        items = client.get(
            "/api/devices", params={"keyword": f"grp-dev-{index}"},
            headers=support_002.h(admin_token),
        ).json()["data"]["items"]
        pks.append(next(item["id"] for item in items if item["deviceId"] == f"grp-dev-{index}"))
    return pks


def test_ac29_group_crud(client, base_data, admin_token):
    h = support_002.h(admin_token)
    created = support_002.create_group(client, admin_token, name="研发组", description="研发设备")
    assert created["memberCount"] == 0 and created["createdAt"].endswith("Z")
    assert created["description"] == "研发设备"

    groups = client.get("/api/device-groups", headers=h).json()["data"]
    assert [g["id"] for g in groups] == [created["id"]]
    by_keyword = client.get(
        "/api/device-groups", params={"keyword": "研发"}, headers=h
    ).json()["data"]
    assert len(by_keyword) == 1

    updated = client.put(
        f"/api/device-groups/{created['id']}",
        json={"name": "研发一组", "description": "新说明", "ruleJson": '{"os":"android"}'},
        headers=h,
    )
    assert updated.status_code == 200
    item = updated.json()["data"]
    assert item["name"] == "研发一组" and item["ruleJson"] == '{"os":"android"}'

    assert client.delete(f"/api/device-groups/{created['id']}", headers=h).status_code == 200
    assert client.get("/api/device-groups", headers=h).json()["data"] == []


def test_ac30_group_name_unique_and_nonempty_delete(client, base_data, admin_token):
    h = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="唯一组")
    dup = client.post("/api/device-groups", json={"name": "唯一组"}, headers=h)
    assert dup.status_code == 409 and dup.json()["code"] == 1005

    pk = _seed_devices(client, admin_token, 1)[0]
    assert client.post(
        f"/api/device-groups/{group['id']}/members", json={"deviceIds": [pk]}, headers=h
    ).status_code == 200
    resp = client.delete(f"/api/device-groups/{group['id']}", headers=h)
    assert resp.status_code == 400
    assert resp.json()["code"] == 1006
    assert resp.json()["message"] == "该分组下仍有设备，无法删除"


def test_ac31_many_to_many(client, base_data, admin_token):
    h = support_002.h(admin_token)
    g1 = support_002.create_group(client, admin_token, name="多对多A")
    g2 = support_002.create_group(client, admin_token, name="多对多B")
    d1, d2 = _seed_devices(client, admin_token, 2)

    assert client.post(
        f"/api/device-groups/{g1['id']}/members", json={"deviceIds": [d1, d2]}, headers=h
    ).status_code == 200
    assert client.post(
        f"/api/device-groups/{g2['id']}/members", json={"deviceIds": [d1]}, headers=h
    ).status_code == 200

    groups = {g["id"]: g for g in client.get("/api/device-groups", headers=h).json()["data"]}
    assert groups[g1["id"]]["memberCount"] == 2
    assert groups[g2["id"]]["memberCount"] == 1
    all_items = client.get("/api/devices", headers=h).json()["data"]["items"]
    assert all(item["deviceId"] for item in all_items)


def test_ac32_add_members_idempotent(client, base_data, admin_token):
    h = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="幂等组")
    d1, d2 = _seed_devices(client, admin_token, 2)
    url = f"/api/device-groups/{group['id']}/members"
    first = client.post(url, json={"deviceIds": [d1, d2, d1]}, headers=h)
    second = client.post(url, json={"deviceIds": [d1, d2]}, headers=h)
    assert first.status_code == 200 and first.json()["data"]["added"] == 2
    assert second.status_code == 200 and second.json()["data"]["added"] == 0
    assert second.json()["data"]["memberCount"] == 2
    groups = client.get("/api/device-groups", headers=h).json()["data"]
    assert groups[0]["memberCount"] == 2


def test_ac33_remove_member_and_404(client, base_data, admin_token):
    h = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="移出组")
    d1, d2 = _seed_devices(client, admin_token, 2)
    assert client.post(
        f"/api/device-groups/{group['id']}/members", json={"deviceIds": [d1, d2]}, headers=h
    ).status_code == 200
    assert client.delete(
        f"/api/device-groups/{group['id']}/members/{d1}", headers=h
    ).status_code == 200
    again = client.delete(f"/api/device-groups/{group['id']}/members/{d1}", headers=h)
    assert again.status_code == 404 and again.json()["code"] == 1004


def test_ac34_rule_json_validation(client, base_data, admin_token):
    h = support_002.h(admin_token)
    payload = {"k": "v", "n": 1}
    group = support_002.create_group(
        client, admin_token, name="规则组", rule_json=json.dumps(payload)
    )
    assert json.loads(group["ruleJson"]) == payload

    bad_json = client.post(
        "/api/device-groups", json={"name": "非法JSON", "ruleJson": "{not-json"}, headers=h
    )
    assert bad_json.status_code == 422 and bad_json.json()["code"] == 1001
    too_long = client.put(
        f"/api/device-groups/{group['id']}",
        json={"ruleJson": "x" * 4097},
        headers=h,
    )
    assert too_long.status_code == 422 and too_long.json()["code"] == 1001
    # ruleJson 不影响成员关系
    pk = _seed_devices(client, admin_token, 1)[0]
    assert client.post(
        f"/api/device-groups/{group['id']}/members", json={"deviceIds": [pk]}, headers=h
    ).status_code == 200
    assert client.put(
        f"/api/device-groups/{group['id']}", json={"ruleJson": '{"a":1}'}, headers=h
    ).status_code == 200
    assert client.get("/api/device-groups", headers=h).json()["data"][0]["memberCount"] == 1


def test_ac35_devices_filter_by_group(client, base_data, admin_token):
    h = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="筛选成员组")
    d1, d2 = _seed_devices(client, admin_token, 2)
    assert client.post(
        f"/api/device-groups/{group['id']}/members", json={"deviceIds": [d1, d2]}, headers=h
    ).status_code == 200
    by_group = client.get("/api/devices", params={"groupId": group["id"]}, headers=h).json()["data"]
    assert by_group["total"] == 2

    assert client.delete(
        f"/api/device-groups/{group['id']}/members/{d1}", headers=h
    ).status_code == 200
    after = client.get("/api/devices", params={"groupId": group["id"]}, headers=h).json()["data"]
    assert after["total"] == 1


def test_ac36_group_audit_actions(client, app, base_data, admin_token):
    h = support_002.h(admin_token)
    group = support_002.create_group(client, admin_token, name="审计分组")
    client.put(f"/api/device-groups/{group['id']}", json={"description": "改"}, headers=h)
    pk = _seed_devices(client, admin_token, 1)[0]
    client.post(f"/api/device-groups/{group['id']}/members", json={"deviceIds": [pk]}, headers=h)
    client.delete(f"/api/device-groups/{group['id']}/members/{pk}", headers=h)
    client.delete(f"/api/device-groups/{group['id']}", headers=h)
    recorded = {row.action for row in support.load_audits(app)}
    assert {
        "DEVICE_GROUP_CREATE",
        "DEVICE_GROUP_UPDATE",
        "DEVICE_GROUP_DELETE",
        "DEVICE_GROUP_MEMBER_ADD",
        "DEVICE_GROUP_MEMBER_REMOVE",
    } <= recorded
