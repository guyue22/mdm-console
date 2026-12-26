"""004 AC-28~AC-40：冲突检测（实时、裁定排序、过滤、截断）与 fieldWarnings 兼容提示。"""

from __future__ import annotations

from tests import support_002, support_004
from tests.support_004 import h

CONFLICT_ITEM_KEYS = {
    "field",
    "values",
    "preferredPolicyId",
    "affectedDeviceCount",
    "affectedDevices",
    "devicesTruncated",
}
CONFLICT_VALUE_KEYS = {"policyId", "policyName", "priority", "value"}
WARNING_KEYS = {"field", "minApiLevel", "affectedDeviceCount", "sampleDevices"}


def _active_policy(client, admin_token, name: str, body: dict, *, priority: int = 50) -> dict:
    policy = support_004.create_policy(
        client, admin_token, name=name, body=body, priority=priority
    )
    resp = support_004.enable_policy(client, admin_token, policy["id"])
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _register_batch(
    client,
    admin_token,
    count: int,
    *,
    prefix: str,
    api_level: int | None,
    group_ids: list[int] | None = None,
):
    token = support_002.create_token(
        client,
        admin_token,
        name=f"令牌-{prefix}",
        max_uses=max(count, 1),
        group_ids=group_ids,
    )
    device_ids: list[str] = []
    for index in range(count):
        device_id = f"{prefix}-{index:02d}"
        kwargs = {} if api_level is None else {"api_level": api_level}
        resp = support_002.register(client, token["token"], device_id, **kwargs)
        assert resp.status_code == 200, resp.text
        device_ids.append(device_id)
    return token, device_ids


# --------------------------------------------------------------------------- #
# AC-28 两个 ACTIVE 策略同字段不同值 + 设备同时命中 → 1 个 ConflictItem
# --------------------------------------------------------------------------- #
def test_ac28_conflict_item_between_two_active_policies(client, base_data, admin_token):
    # AC-28
    group = support_002.create_group(client, admin_token, name="ac28-分组")
    support_004.create_device(
        client, admin_token, "ac28-dev", api_level=30, group_ids=[group["id"]]
    )
    policy_a = _active_policy(
        client, admin_token, "ac28-A", {"cameraDisabled": True}, priority=60
    )
    policy_b = _active_policy(
        client, admin_token, "ac28-B", {"cameraDisabled": False}, priority=40
    )
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group["id"]])

    data = support_004.conflicts_ok(client, admin_token)
    assert set(data.keys()) == {"items", "total"}
    assert data["total"] == 1 and len(data["items"]) == 1
    item = data["items"][0]
    assert set(item.keys()) == CONFLICT_ITEM_KEYS
    assert item["field"] == "cameraDisabled"
    assert item["affectedDeviceCount"] == 1
    assert item["affectedDevices"] == ["ac28-dev"]
    assert item["devicesTruncated"] is False
    values = item["values"]
    assert len(values) == 2
    for entry in values:
        assert set(entry.keys()) == CONFLICT_VALUE_KEYS
    assert values[0] == {
        "policyId": policy_a["id"],
        "policyName": "ac28-A",
        "priority": 60,
        "value": True,
    }
    assert values[1] == {
        "policyId": policy_b["id"],
        "policyName": "ac28-B",
        "priority": 40,
        "value": False,
    }
    assert item["preferredPolicyId"] == policy_a["id"]


# --------------------------------------------------------------------------- #
# AC-29 同值不冲突；不同字段各赋不同值不冲突（正对照确认检测有效）
# --------------------------------------------------------------------------- #
def test_ac29_same_value_or_different_fields_no_conflict(client, base_data, admin_token):
    # AC-29
    group_a = support_002.create_group(client, admin_token, name="ac29-同值组")
    support_004.create_device(
        client, admin_token, "ac29-dev-a", api_level=30, group_ids=[group_a["id"]]
    )
    same_1 = _active_policy(client, admin_token, "ac29-同值A", {"cameraDisabled": True})
    same_2 = _active_policy(client, admin_token, "ac29-同值B", {"cameraDisabled": True})
    support_004.assign_ok(client, admin_token, same_1["id"], "GROUP", [group_a["id"]])
    support_004.assign_ok(client, admin_token, same_2["id"], "GROUP", [group_a["id"]])
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    group_b = support_002.create_group(client, admin_token, name="ac29-异字段组")
    support_004.create_device(
        client, admin_token, "ac29-dev-b", api_level=30, group_ids=[group_b["id"]]
    )
    diff_1 = _active_policy(
        client,
        admin_token,
        "ac29-异字段A",
        {"cameraDisabled": True, "wifiDisabled": True},
    )
    diff_2 = _active_policy(
        client,
        admin_token,
        "ac29-异字段B",
        {"cameraDisabled": True, "bluetoothDisabled": False},
    )
    support_004.assign_ok(client, admin_token, diff_1["id"], "GROUP", [group_b["id"]])
    support_004.assign_ok(client, admin_token, diff_2["id"], "GROUP", [group_b["id"]])
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    # 正对照：再加一个 cameraDisabled=false 的 ACTIVE 策略 → cameraDisabled 冲突出现
    third = _active_policy(client, admin_token, "ac29-异字段C", {"cameraDisabled": False})
    support_004.assign_ok(client, admin_token, third["id"], "GROUP", [group_b["id"]])
    data = support_004.conflicts_ok(client, admin_token)
    assert data["total"] == 1
    item = data["items"][0]
    assert item["field"] == "cameraDisabled"
    assert item["affectedDeviceCount"] == 1
    assert item["affectedDevices"] == ["ac29-dev-b"]
    assert len(item["values"]) == 3
    assert {entry["policyId"] for entry in item["values"]} == {
        diff_1["id"],
        diff_2["id"],
        third["id"],
    }


# --------------------------------------------------------------------------- #
# AC-30 仅 ACTIVE 参与：DRAFT/DISABLED 不产生冲突，启停即时出现/消失
# --------------------------------------------------------------------------- #
def test_ac30_draft_disabled_toggle_conflicts(client, base_data, admin_token):
    # AC-30
    group = support_002.create_group(client, admin_token, name="ac30-分组")
    support_004.create_device(
        client, admin_token, "ac30-dev", api_level=30, group_ids=[group["id"]]
    )
    active = _active_policy(client, admin_token, "ac30-ACTIVE", {"cameraDisabled": True})
    support_004.assign_ok(client, admin_token, active["id"], "GROUP", [group["id"]])

    draft = support_004.create_policy(
        client, admin_token, name="ac30-DRAFT", body={"cameraDisabled": False}
    )
    support_004.assign_ok(client, admin_token, draft["id"], "GROUP", [group["id"]])
    disabled = _active_policy(client, admin_token, "ac30-DISABLED", {"cameraDisabled": False})
    assert support_004.disable_policy(client, admin_token, disabled["id"]).status_code == 200
    support_004.assign_ok(client, admin_token, disabled["id"], "GROUP", [group["id"]])

    # DRAFT 与 DISABLED 均不参与
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    assert support_004.enable_policy(client, admin_token, draft["id"]).status_code == 200
    appeared = support_004.conflicts_ok(client, admin_token)
    assert appeared["total"] == 1
    assert appeared["items"][0]["affectedDeviceCount"] == 1
    assert support_004.disable_policy(client, admin_token, draft["id"]).status_code == 200
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    assert support_004.enable_policy(client, admin_token, disabled["id"]).status_code == 200
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1


# --------------------------------------------------------------------------- #
# AC-31 多对多：设备经两个分组分别命中两冲突策略；同策略多路径不重复计
# --------------------------------------------------------------------------- #
def test_ac31_many_to_many_groups(client, base_data, admin_token):
    # AC-31
    group_a = support_002.create_group(client, admin_token, name="ac31-分组A")
    group_b = support_002.create_group(client, admin_token, name="ac31-分组B")
    support_004.create_device(
        client,
        admin_token,
        "ac31-dev",
        api_level=30,
        group_ids=[group_a["id"], group_b["id"]],
    )
    pk = support_004.device_pk(client, admin_token, "ac31-dev")
    policy_a = _active_policy(client, admin_token, "ac31-A", {"cameraDisabled": True})
    policy_b = _active_policy(client, admin_token, "ac31-B", {"cameraDisabled": False})
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group_a["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group_b["id"]])

    def _assert_single_conflict():
        data = support_004.conflicts_ok(client, admin_token)
        assert data["total"] == 1
        item = data["items"][0]
        assert item["field"] == "cameraDisabled"
        assert item["affectedDeviceCount"] == 1
        assert item["affectedDevices"] == ["ac31-dev"]
        return item

    _assert_single_conflict()

    # 两策略各自再挂到另一个分组 + 直挂 → 多路径命中仍只计一次
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group_b["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group_a["id"]])
    _assert_single_conflict()
    support_004.assign_ok(client, admin_token, policy_a["id"], "DEVICE", [pk])
    support_004.assign_ok(client, admin_token, policy_b["id"], "DEVICE", [pk])
    item = _assert_single_conflict()
    assert len(item["values"]) == 2


# --------------------------------------------------------------------------- #
# AC-32 裁定排序：priority 高者优先；并列按严格度；values 按 (priority, 严格度) 降序
# --------------------------------------------------------------------------- #
def test_ac32_preferred_policy_by_priority_and_strictness(client, base_data, admin_token):
    # AC-32

    def _scenario(tag: str, body_a: dict, body_b: dict, prio_a: int, prio_b: int):
        group = support_002.create_group(client, admin_token, name=f"ac32-{tag}")
        support_004.create_device(
            client,
            admin_token,
            f"ac32-{tag}-dev",
            api_level=30,
            group_ids=[group["id"]],
        )
        policy_a = _active_policy(
            client, admin_token, f"ac32-{tag}-A", body_a, priority=prio_a
        )
        policy_b = _active_policy(
            client, admin_token, f"ac32-{tag}-B", body_b, priority=prio_b
        )
        support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
        support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group["id"]])
        data = support_004.conflicts_ok(client, admin_token, policy_id=policy_a["id"])
        assert data["total"] == 1, (tag, data)
        return data["items"][0], policy_a, policy_b

    # 1) priority 高者胜（即使取值不更严格）
    item, a, b = _scenario(
        "prio", {"cameraDisabled": False}, {"cameraDisabled": True}, 60, 40
    )
    assert item["preferredPolicyId"] == a["id"]
    assert [v["policyId"] for v in item["values"]] == [a["id"], b["id"]]
    assert [v["priority"] for v in item["values"]] == [60, 40]
    assert [v["value"] for v in item["values"]] == [False, True]

    # 2) 同 priority：bool true 更严格
    item, a, b = _scenario(
        "bool", {"bluetoothDisabled": True}, {"bluetoothDisabled": False}, 50, 50
    )
    assert item["preferredPolicyId"] == a["id"]
    assert [v["policyId"] for v in item["values"]] == [a["id"], b["id"]]
    assert [v["value"] for v in item["values"]] == [True, False]

    # 3) 同 priority：passwordMinLength 大更严格
    item, a, b = _scenario(
        "pwd", {"passwordMinLength": 8}, {"passwordMinLength": 12}, 50, 50
    )
    assert item["preferredPolicyId"] == b["id"]
    assert [v["policyId"] for v in item["values"]] == [b["id"], a["id"]]
    assert [v["value"] for v in item["values"]] == [12, 8]

    # 4) 同 priority：screenLockTimeoutSeconds 小更严格
    item, a, b = _scenario(
        "lock",
        {"screenLockTimeoutSeconds": 30},
        {"screenLockTimeoutSeconds": 60},
        50,
        50,
    )
    assert item["preferredPolicyId"] == a["id"]
    assert [v["policyId"] for v in item["values"]] == [a["id"], b["id"]]
    assert [v["value"] for v in item["values"]] == [30, 60]

    # 5) 三策略同 priority 并列：true 胜，同严格度按 policyId 升序
    group = support_002.create_group(client, admin_token, name="ac32-three")
    support_004.create_device(
        client, admin_token, "ac32-three-dev", api_level=30, group_ids=[group["id"]]
    )
    first = _active_policy(
        client, admin_token, "ac32-three-A", {"usbDebuggingDisabled": True}, priority=30
    )
    second = _active_policy(
        client, admin_token, "ac32-three-B", {"usbDebuggingDisabled": False}, priority=30
    )
    third = _active_policy(
        client, admin_token, "ac32-three-C", {"usbDebuggingDisabled": False}, priority=30
    )
    for policy in (first, second, third):
        support_004.assign_ok(client, admin_token, policy["id"], "GROUP", [group["id"]])
    data = support_004.conflicts_ok(client, admin_token, policy_id=second["id"])
    item = data["items"][0]
    assert item["preferredPolicyId"] == first["id"]
    assert [v["policyId"] for v in item["values"]] == [
        first["id"],
        second["id"],
        third["id"],
    ]
    assert [v["value"] for v in item["values"]] == [True, False, False]


# --------------------------------------------------------------------------- #
# AC-33 policyId 过滤（values 仍完整）、未知 policyId 404、无冲突空结果
# --------------------------------------------------------------------------- #
def test_ac33_policy_id_filter_and_unknown(client, base_data, admin_token):
    # AC-33
    group_1 = support_002.create_group(client, admin_token, name="ac33-组1")
    support_004.create_device(
        client, admin_token, "ac33-dev-1", api_level=30, group_ids=[group_1["id"]]
    )
    policy_a = _active_policy(
        client, admin_token, "ac33-A", {"cameraDisabled": True}, priority=60
    )
    policy_b = _active_policy(
        client,
        admin_token,
        "ac33-B",
        {"cameraDisabled": False, "bluetoothDisabled": True},
        priority=40,
    )
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group_1["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group_1["id"]])

    group_2 = support_002.create_group(client, admin_token, name="ac33-组2")
    support_004.create_device(
        client, admin_token, "ac33-dev-2", api_level=30, group_ids=[group_2["id"]]
    )
    policy_c = _active_policy(
        client, admin_token, "ac33-C", {"bluetoothDisabled": False}, priority=50
    )
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group_2["id"]])
    support_004.assign_ok(client, admin_token, policy_c["id"], "GROUP", [group_2["id"]])

    all_conflicts = support_004.conflicts_ok(client, admin_token)
    assert all_conflicts["total"] == 2
    assert [item["field"] for item in all_conflicts["items"]] == [
        "cameraDisabled",
        "bluetoothDisabled",
    ]
    camera_item, bluetooth_item = all_conflicts["items"]
    assert camera_item["affectedDevices"] == ["ac33-dev-1"]
    assert [v["policyId"] for v in camera_item["values"]] == [policy_a["id"], policy_b["id"]]
    assert bluetooth_item["affectedDevices"] == ["ac33-dev-2"]
    assert [v["policyId"] for v in bluetooth_item["values"]] == [policy_c["id"], policy_b["id"]]
    assert bluetooth_item["preferredPolicyId"] == policy_c["id"]

    only_a = support_004.conflicts_ok(client, admin_token, policy_id=policy_a["id"])
    assert only_a["total"] == 1
    assert [item["field"] for item in only_a["items"]] == ["cameraDisabled"]
    # values 仍含全部参与策略，受影响设备只计「命中 A 且在该字段冲突」的设备
    assert [v["policyId"] for v in only_a["items"][0]["values"]] == [
        policy_a["id"],
        policy_b["id"],
    ]
    assert only_a["items"][0]["affectedDeviceCount"] == 1
    assert only_a["items"][0]["affectedDevices"] == ["ac33-dev-1"]

    only_c = support_004.conflicts_ok(client, admin_token, policy_id=policy_c["id"])
    assert only_c["total"] == 1
    assert [item["field"] for item in only_c["items"]] == ["bluetoothDisabled"]
    assert [v["policyId"] for v in only_c["items"][0]["values"]] == [
        policy_c["id"],
        policy_b["id"],
    ]
    assert only_c["items"][0]["affectedDevices"] == ["ac33-dev-2"]

    only_b = support_004.conflicts_ok(client, admin_token, policy_id=policy_b["id"])
    assert only_b["total"] == 2

    # 无冲突的 ACTIVE 策略（未分配）→ 过滤返回空
    clean = _active_policy(client, admin_token, "ac33-无冲突", {"screenCaptureDisabled": True})
    empty = support_004.conflicts_ok(client, admin_token, policy_id=clean["id"])
    assert empty == {"items": [], "total": 0}

    unknown = support_004.conflicts(client, admin_token, policy_id=999_999)
    assert unknown.status_code == 404
    assert unknown.json()["code"] == 1004
    assert unknown.json()["message"] == "策略不存在"


# --------------------------------------------------------------------------- #
# AC-34 total == len(items)；affectedDevices 超 50 条截断并置 devicesTruncated
# --------------------------------------------------------------------------- #
def test_ac34_total_and_affected_devices_truncated(client, base_data, admin_token):
    # AC-34
    group = support_002.create_group(client, admin_token, name="ac34-分组")
    _token, device_ids = _register_batch(
        client,
        admin_token,
        count=51,
        prefix="ac34-dev",
        api_level=30,
        group_ids=[group["id"]],
    )
    assert len(device_ids) == 51
    policy_a = _active_policy(client, admin_token, "ac34-A", {"cameraDisabled": True})
    policy_b = _active_policy(client, admin_token, "ac34-B", {"cameraDisabled": False})
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group["id"]])

    data = support_004.conflicts_ok(client, admin_token)
    assert data["total"] == len(data["items"]) == 1
    item = data["items"][0]
    assert item["field"] == "cameraDisabled"
    assert item["affectedDeviceCount"] == 51
    assert item["devicesTruncated"] is True
    assert len(item["affectedDevices"]) == 50
    assert item["affectedDevices"][0] == "ac34-dev-00"
    assert item["affectedDevices"][-1] == "ac34-dev-49"
    assert "ac34-dev-50" not in item["affectedDevices"]


# --------------------------------------------------------------------------- #
# AC-35 读时实时：分配/启停/优先级/取值/成员变化后下一次查询立即反映
# --------------------------------------------------------------------------- #
def test_ac35_realtime_recalculation(client, base_data, admin_token):
    # AC-35
    group = support_002.create_group(client, admin_token, name="ac35-分组")
    support_004.create_device(
        client, admin_token, "ac35-dev", api_level=30, group_ids=[group["id"]]
    )
    pk = support_004.device_pk(client, admin_token, "ac35-dev")
    policy_a = _active_policy(
        client, admin_token, "ac35-A", {"cameraDisabled": True}, priority=50
    )
    policy_b = _active_policy(
        client, admin_token, "ac35-B", {"cameraDisabled": False}, priority=60
    )
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    # 新增分配 → 立即出现，priority 60 的 B 为首选
    assigned_b = support_004.assign_ok(
        client, admin_token, policy_b["id"], "GROUP", [group["id"]]
    )
    appeared = support_004.conflicts_ok(client, admin_token)
    assert appeared["total"] == 1
    assert appeared["items"][0]["preferredPolicyId"] == policy_b["id"]

    # 修改优先级 → 首选立即变化
    support_004.put_policy_ok(client, admin_token, policy_b["id"], {"priority": 40})
    after_prio = support_004.conflicts_ok(client, admin_token)
    assert after_prio["total"] == 1
    assert after_prio["items"][0]["preferredPolicyId"] == policy_a["id"]
    assert [v["policyId"] for v in after_prio["items"][0]["values"]] == [
        policy_a["id"],
        policy_b["id"],
    ]

    # 修改取值 → 相同后冲突消失，改回后立即出现
    support_004.put_policy_ok(
        client, admin_token, policy_b["id"], {"body": {"cameraDisabled": True}}
    )
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}
    support_004.put_policy_ok(
        client, admin_token, policy_b["id"], {"body": {"cameraDisabled": False}}
    )
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1

    # 停用 → 消失；重新启用 → 出现
    assert support_004.disable_policy(client, admin_token, policy_b["id"]).status_code == 200
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}
    assert support_004.enable_policy(client, admin_token, policy_b["id"]).status_code == 200
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1

    # 移除分配 → 消失；重新分配 → 出现
    assert support_004.unassign(
        client, admin_token, policy_b["id"], assigned_b[0]["id"]
    ).status_code == 200
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group["id"]])
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1

    # 设备移出分组 → 无命中 → 消失；加回 → 出现
    assert support_004.remove_group_member(client, admin_token, group["id"], pk).status_code == 200
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}
    assert support_004.add_group_member(client, admin_token, group["id"], [pk]).status_code == 200
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1


# --------------------------------------------------------------------------- #
# AC-36 只命中冲突策略之一的设备不计入 affectedDeviceCount
# --------------------------------------------------------------------------- #
def test_ac36_device_hitting_one_policy_not_counted(client, base_data, admin_token):
    # AC-36
    group_1 = support_002.create_group(client, admin_token, name="ac36-组1")
    group_2 = support_002.create_group(client, admin_token, name="ac36-组2")
    support_004.create_device(
        client, admin_token, "ac36-only-a", api_level=30, group_ids=[group_1["id"]]
    )
    support_004.create_device(
        client, admin_token, "ac36-only-b", api_level=30, group_ids=[group_2["id"]]
    )
    support_004.create_device(
        client,
        admin_token,
        "ac36-both",
        api_level=30,
        group_ids=[group_1["id"], group_2["id"]],
    )
    policy_a = _active_policy(client, admin_token, "ac36-A", {"cameraDisabled": True})
    policy_b = _active_policy(client, admin_token, "ac36-B", {"cameraDisabled": False})
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group_1["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group_2["id"]])

    data = support_004.conflicts_ok(client, admin_token)
    assert data["total"] == 1
    item = data["items"][0]
    assert item["affectedDeviceCount"] == 1
    assert item["affectedDevices"] == ["ac36-both"]
    assert item["devicesTruncated"] is False

    filtered = support_004.conflicts_ok(client, admin_token, policy_id=policy_a["id"])
    assert filtered["total"] == 1
    assert filtered["items"][0]["affectedDeviceCount"] == 1
    assert filtered["items"][0]["affectedDevices"] == ["ac36-both"]


# --------------------------------------------------------------------------- #
# AC-37 fieldWarnings：低 apiLevel 设备命中字段 → 提示但不阻断保存/启用/分配
# --------------------------------------------------------------------------- #
def test_ac37_field_warnings_min_api_level(client, base_data, admin_token):
    # AC-37
    group = support_002.create_group(client, admin_token, name="ac37-分组")
    token = support_002.create_token(
        client, admin_token, name="ac37-批量令牌", max_uses=7, group_ids=[group["id"]]
    )
    low_ids: list[str] = []
    for index in range(6):
        device_id = f"ac37-low-{index}"
        resp = support_002.register(client, token["token"], device_id, api_level=21)
        assert resp.status_code == 200, resp.text
        low_ids.append(device_id)
    high = support_002.register(client, token["token"], "ac37-high", api_level=23)
    assert high.status_code == 200, high.text

    body = {
        "cameraDisabled": True,
        "screenLockTimeoutSeconds": 30,
        "storageEncryptionRequired": True,
    }
    created = support_004.create_policy(client, admin_token, name="ac37-策略", body=body)
    assert created["status"] == "DRAFT"
    enabled = support_004.enable_policy(client, admin_token, created["id"])
    assert enabled.status_code == 200 and enabled.json()["code"] == 0
    assigned = support_004.assign_ok(client, admin_token, created["id"], "GROUP", [group["id"]])
    assert len(assigned) == 1

    detail = support_004.detail(client, admin_token, created["id"])
    warnings = detail["fieldWarnings"]
    assert [w["field"] for w in warnings] == [
        "screenLockTimeoutSeconds",
        "storageEncryptionRequired",
    ]
    for warning in warnings:
        assert set(warning.keys()) == WARNING_KEYS
        assert warning["minApiLevel"] == 23
        assert warning["affectedDeviceCount"] == 6
        assert warning["sampleDevices"] == sorted(low_ids)[:5]
        assert len(warning["sampleDevices"]) == 5
    # cameraDisabled 的 minApiLevel=21，api_level=21 不满足 < 21 → 不出现
    assert "cameraDisabled" not in {w["field"] for w in warnings}

    # 保存（PUT）含高版本字段也不被阻断
    updated = support_004.put_policy(
        client, admin_token, created["id"], {"body": body, "description": "带提示保存"}
    )
    assert updated.status_code == 200 and updated.json()["code"] == 0


# --------------------------------------------------------------------------- #
# AC-38 api_level 为空不计入；无任何分配 → fieldWarnings=[]
# --------------------------------------------------------------------------- #
def test_ac38_empty_api_level_or_no_assignment(client, base_data, admin_token):
    # AC-38
    body = {"screenLockTimeoutSeconds": 30}
    unassigned = support_004.create_policy(client, admin_token, name="ac38-无分配", body=body)
    assert support_004.detail(client, admin_token, unassigned["id"])["fieldWarnings"] == []

    group = support_002.create_group(client, admin_token, name="ac38-分组")
    token = support_002.create_token(
        client, admin_token, name="ac38-令牌", max_uses=2, group_ids=[group["id"]]
    )
    no_level = support_002.register(client, token["token"], "ac38-null")
    assert no_level.status_code == 200, no_level.text
    high_level = support_002.register(client, token["token"], "ac38-high", api_level=30)
    assert high_level.status_code == 200, high_level.text

    policy = support_004.create_policy(client, admin_token, name="ac38-策略", body=body)
    support_004.assign_ok(client, admin_token, policy["id"], "GROUP", [group["id"]])
    detail = support_004.detail(client, admin_token, policy["id"])
    assert detail["assignments"] and detail["fieldWarnings"] == []


# --------------------------------------------------------------------------- #
# AC-39 心跳更新 apiLevel 后再次读取详情，fieldWarnings 按最新值重算
# --------------------------------------------------------------------------- #
def test_ac39_heartbeat_updates_api_level_recomputes_warnings(
    client, base_data, admin_token
):
    # AC-39
    group = support_002.create_group(client, admin_token, name="ac39-分组")
    device = support_004.create_device(
        client, admin_token, "ac39-dev", api_level=30, group_ids=[group["id"]]
    )
    policy = support_004.create_policy(
        client,
        admin_token,
        name="ac39-策略",
        body={"screenLockTimeoutSeconds": 30, "storageEncryptionRequired": True},
    )
    support_004.assign_ok(client, admin_token, policy["id"], "GROUP", [group["id"]])
    assert support_004.detail(client, admin_token, policy["id"])["fieldWarnings"] == []

    down = support_004.heartbeat(client, device["deviceToken"], {"apiLevel": 21})
    assert down.status_code == 200, down.text
    lowered = support_004.detail(client, admin_token, policy["id"])["fieldWarnings"]
    assert [w["field"] for w in lowered] == [
        "screenLockTimeoutSeconds",
        "storageEncryptionRequired",
    ]
    for warning in lowered:
        assert warning["minApiLevel"] == 23
        assert warning["affectedDeviceCount"] == 1
        assert warning["sampleDevices"] == ["ac39-dev"]

    up = support_004.heartbeat(client, device["deviceToken"], {"apiLevel": 24})
    assert up.status_code == 200, up.text
    assert support_004.detail(client, admin_token, policy["id"])["fieldWarnings"] == []


# --------------------------------------------------------------------------- #
# AC-40 minApiLevel 与 /api/policy-fields 一致；未包含字段不出现
# --------------------------------------------------------------------------- #
def test_ac40_warnings_min_api_level_matches_catalog(client, base_data, admin_token):
    # AC-40
    catalog_items = client.get("/api/policy-fields", headers=h(admin_token)).json()["data"][
        "items"
    ]
    catalog = {item["key"]: item for item in catalog_items}
    group = support_002.create_group(client, admin_token, name="ac40-分组")
    support_004.create_device(
        client, admin_token, "ac40-dev", api_level=21, group_ids=[group["id"]]
    )
    all_body = {
        "cameraDisabled": True,
        "bluetoothDisabled": True,
        "usbDebuggingDisabled": True,
        "installUnknownSourcesDisabled": True,
        "wifiDisabled": True,
        "screenLockTimeoutSeconds": 60,
        "passwordMinLength": 8,
        "storageEncryptionRequired": True,
        "screenCaptureDisabled": True,
    }
    full = support_004.create_policy(client, admin_token, name="ac40-全字段", body=all_body)
    support_004.assign_ok(client, admin_token, full["id"], "GROUP", [group["id"]])
    warnings = support_004.detail(client, admin_token, full["id"])["fieldWarnings"]
    expected_fields = [
        key for key, meta in catalog.items() if meta["minApiLevel"] > 21
    ]
    assert [w["field"] for w in warnings] == expected_fields
    assert expected_fields == ["screenLockTimeoutSeconds", "storageEncryptionRequired"]
    for warning in warnings:
        assert warning["minApiLevel"] == catalog[warning["field"]]["minApiLevel"] == 23
        assert warning["affectedDeviceCount"] == 1
        assert warning["sampleDevices"] == ["ac40-dev"]

    # 策略未包含的字段不出现：仅 cameraDisabled（minApiLevel=21 且 21 不 < 21）→ []
    only_camera = support_004.create_policy(
        client, admin_token, name="ac40-仅相机", body={"cameraDisabled": True}
    )
    support_004.assign_ok(client, admin_token, only_camera["id"], "GROUP", [group["id"]])
    assert support_004.detail(client, admin_token, only_camera["id"])["fieldWarnings"] == []

    # 只包含 screenLockTimeoutSeconds → 只出现该字段（不包含 storageEncryptionRequired）
    subset = support_004.create_policy(
        client,
        admin_token,
        name="ac40-仅锁屏",
        body={"screenLockTimeoutSeconds": 120},
    )
    support_004.assign_ok(client, admin_token, subset["id"], "GROUP", [group["id"]])
    subset_warnings = support_004.detail(client, admin_token, subset["id"])["fieldWarnings"]
    assert [w["field"] for w in subset_warnings] == ["screenLockTimeoutSeconds"]
    assert subset_warnings[0]["minApiLevel"] == catalog["screenLockTimeoutSeconds"]["minApiLevel"]
