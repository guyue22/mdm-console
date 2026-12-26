"""004 AC-14~AC-16、AC-19~AC-27：状态机、优先级、分配幂等、审计与 002 删除清理联动。"""

from __future__ import annotations

from sqlalchemy import func, select

from app.models import PolicyAssignment
from tests import support, support_002, support_004
from tests.support_004 import h


def _assignment_count(app, policy_id: int) -> int:
    with app.state.session_factory() as db:
        return int(
            db.scalar(
                select(func.count(PolicyAssignment.id)).where(
                    PolicyAssignment.policy_id == policy_id
                )
            )
            or 0
        )


# --------------------------------------------------------------------------- #
# AC-14 状态流转：DRAFT→ACTIVE（enable）、ACTIVE→DISABLED（disable）、DISABLED→ACTIVE
# --------------------------------------------------------------------------- #
def test_ac14_state_transitions(client, base_data, admin_token):
    # AC-14
    policy = support_004.create_policy(client, admin_token, name="ac14-状态机")
    pid = policy["id"]
    assert policy["status"] == "DRAFT"

    enabled = support_004.enable_policy(client, admin_token, pid)
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["data"]["status"] == "ACTIVE"
    assert enabled.json()["data"]["version"] == 1

    disabled = support_004.disable_policy(client, admin_token, pid)
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["data"]["status"] == "DISABLED"
    assert disabled.json()["data"]["version"] == 1

    restored = support_004.enable_policy(client, admin_token, pid)
    assert restored.status_code == 200, restored.text
    detail = restored.json()["data"]
    assert detail["status"] == "ACTIVE"
    assert detail["version"] == 1
    assert support_004.detail(client, admin_token, pid)["status"] == "ACTIVE"


# --------------------------------------------------------------------------- #
# AC-15 非法流转 400/1006；同态重复幂等 200、不审计不升版本
# --------------------------------------------------------------------------- #
def test_ac15_invalid_and_idempotent_transitions(client, app, base_data, admin_token):
    # AC-15
    policy = support_004.create_policy(client, admin_token, name="ac15-状态机")
    pid = policy["id"]

    illegal = support_004.disable_policy(client, admin_token, pid)
    assert illegal.status_code == 400, illegal.text
    assert illegal.json()["code"] == 1006
    assert illegal.json()["message"] == "当前状态不允许该操作"
    assert support_004.detail(client, admin_token, pid)["status"] == "DRAFT"
    assert support.load_audits(app, "POLICY_DISABLE") == []

    assert support_004.enable_policy(client, admin_token, pid).status_code == 200
    assert len(support.load_audits(app, "POLICY_ENABLE")) == 1
    versions_after_enable = support_004.versions_ok(client, admin_token, pid)["items"]
    assert len(versions_after_enable) == 1

    repeat_enable = support_004.enable_policy(client, admin_token, pid)
    assert repeat_enable.status_code == 200
    assert repeat_enable.json()["data"]["status"] == "ACTIVE"
    assert repeat_enable.json()["data"]["version"] == 1
    assert len(support.load_audits(app, "POLICY_ENABLE")) == 1
    assert len(support_004.versions_ok(client, admin_token, pid)["items"]) == 1

    assert support_004.disable_policy(client, admin_token, pid).status_code == 200
    assert len(support.load_audits(app, "POLICY_DISABLE")) == 1
    repeat_disable = support_004.disable_policy(client, admin_token, pid)
    assert repeat_disable.status_code == 200
    assert repeat_disable.json()["data"]["status"] == "DISABLED"
    assert repeat_disable.json()["data"]["version"] == 1
    assert len(support.load_audits(app, "POLICY_DISABLE")) == 1


# --------------------------------------------------------------------------- #
# AC-16 enable/disable 审计（ADMIN / POLICY / target_id=str(id) / name + 状态前后）
# --------------------------------------------------------------------------- #
def test_ac16_enable_disable_audit(client, app, base_data, admin_token):
    # AC-16
    policy = support_004.create_policy(client, admin_token, name="ac16-审计策略")
    pid = policy["id"]
    assert support_004.enable_policy(client, admin_token, pid).status_code == 200

    enables = support.load_audits(app, "POLICY_ENABLE")
    assert len(enables) == 1
    row = enables[0]
    assert row.actor_type == "ADMIN"
    assert row.actor_id == base_data["admin_id"]
    assert row.target_type == "POLICY"
    assert row.target_id == str(pid)
    assert row.result == "SUCCESS"
    detail = row.detail or ""
    assert "name=ac16-审计策略" in detail
    assert "fromStatus=DRAFT" in detail
    assert "toStatus=ACTIVE" in detail

    assert support_004.disable_policy(client, admin_token, pid).status_code == 200
    disables = support.load_audits(app, "POLICY_DISABLE")
    assert len(disables) == 1
    row = disables[0]
    assert row.actor_type == "ADMIN"
    assert row.actor_id == base_data["admin_id"]
    assert row.target_type == "POLICY"
    assert row.target_id == str(pid)
    detail = row.detail or ""
    assert "name=ac16-审计策略" in detail
    assert "fromStatus=ACTIVE" in detail
    assert "toStatus=DISABLED" in detail
    for audit_row in (enables[0], disables[0]):
        assert "password" not in (audit_row.detail or "").lower()
        assert "token" not in (audit_row.detail or "").lower()


# --------------------------------------------------------------------------- #
# AC-19 仅 ACTIVE 策略参与冲突检测（DRAFT 不参与；启用后即时出现）
# --------------------------------------------------------------------------- #
def test_ac19_only_active_policies_conflict(client, base_data, admin_token):
    # AC-19
    group = support_002.create_group(client, admin_token, name="ac19-分组")
    support_004.create_device(
        client, admin_token, "ac19-dev", api_level=30, group_ids=[group["id"]]
    )
    policy_a = support_004.create_policy(
        client, admin_token, name="ac19-A", body={"cameraDisabled": True}
    )
    policy_b = support_004.create_policy(
        client, admin_token, name="ac19-B", body={"cameraDisabled": False}
    )
    assert support_004.enable_policy(client, admin_token, policy_a["id"]).status_code == 200
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group["id"]])

    # B 仍为 DRAFT → 不参与冲突
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    assert support_004.enable_policy(client, admin_token, policy_b["id"]).status_code == 200
    data = support_004.conflicts_ok(client, admin_token)
    assert data["total"] == 1
    assert data["items"][0]["field"] == "cameraDisabled"
    assert data["items"][0]["affectedDeviceCount"] == 1

    assert support_004.disable_policy(client, admin_token, policy_b["id"]).status_code == 200
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}


# --------------------------------------------------------------------------- #
# AC-20 停用保留分配；重新启用后恢复参与冲突，无需重新分配
# --------------------------------------------------------------------------- #
def test_ac20_disabled_keeps_assignments_and_restores(
    client, app, base_data, admin_token
):
    # AC-20
    group = support_002.create_group(client, admin_token, name="ac20-分组")
    support_004.create_device(
        client, admin_token, "ac20-dev", api_level=30, group_ids=[group["id"]]
    )
    policy_a = support_004.create_policy(
        client, admin_token, name="ac20-A", body={"cameraDisabled": True}
    )
    policy_b = support_004.create_policy(
        client, admin_token, name="ac20-B", body={"cameraDisabled": False}
    )
    assert support_004.enable_policy(client, admin_token, policy_a["id"]).status_code == 200
    assert support_004.enable_policy(client, admin_token, policy_b["id"]).status_code == 200
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
    assigned = support_004.assign_ok(
        client, admin_token, policy_b["id"], "GROUP", [group["id"]]
    )
    assert len(assigned) == 1
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1

    assert support_004.disable_policy(client, admin_token, policy_b["id"]).status_code == 200
    kept = support_004.detail(client, admin_token, policy_b["id"])
    assert kept["status"] == "DISABLED"
    assert kept["assignments"] == assigned
    assert _assignment_count(app, policy_b["id"]) == 1
    listed = support_004.list_policies_ok(client, admin_token, keyword="ac20-B")
    assert listed["items"][0]["assignmentCount"] == 1
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}

    restored = support_004.enable_policy(client, admin_token, policy_b["id"])
    assert restored.status_code == 200
    assert restored.json()["data"]["assignments"] == assigned
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1


# --------------------------------------------------------------------------- #
# AC-21 批量分配 GROUP/DEVICE：返回 assignments（id/targetType/targetId/targetName）
# --------------------------------------------------------------------------- #
def test_ac21_assignments_batch_group_and_device(client, app, base_data, admin_token):
    # AC-21
    group = support_002.create_group(client, admin_token, name="ac21-分组")
    support_004.create_device(client, admin_token, "ac21-dev", group_ids=[group["id"]])
    pk = support_004.device_pk(client, admin_token, "ac21-dev")
    policy = support_004.create_policy(client, admin_token, name="ac21-策略")

    by_group = support_004.assign_ok(client, admin_token, policy["id"], "GROUP", [group["id"]])
    assert isinstance(by_group, list) and len(by_group) == 1
    group_item = by_group[0]
    assert set(group_item.keys()) == {"id", "targetType", "targetId", "targetName"}
    assert group_item["targetType"] == "GROUP"
    assert group_item["targetId"] == group["id"]
    assert group_item["targetName"] == "ac21-分组"

    by_device = support_004.assign_ok(client, admin_token, policy["id"], "DEVICE", [pk])
    assert len(by_device) == 2
    device_item = next(item for item in by_device if item["targetType"] == "DEVICE")
    assert device_item["targetId"] == pk
    assert device_item["targetName"] == "ac21-dev"
    assert by_device[0]["id"] == group_item["id"]
    assert support_004.detail(client, admin_token, policy["id"])["assignments"] == by_device
    assert _assignment_count(app, policy["id"]) == 2


# --------------------------------------------------------------------------- #
# AC-22 分配校验：目标不存在 404/1004、非法 targetType/空 targetIds 422/1001、去重
# --------------------------------------------------------------------------- #
def test_ac22_assignment_validation_and_dedup(client, app, base_data, admin_token):
    # AC-22
    group = support_002.create_group(client, admin_token, name="ac22-分组")
    support_004.create_device(client, admin_token, "ac22-dev", group_ids=[group["id"]])
    policy = support_004.create_policy(client, admin_token, name="ac22-策略")
    pid = policy["id"]

    bad_group = support_004.assign(client, admin_token, pid, "GROUP", [999_999])
    assert bad_group.status_code == 404, bad_group.text
    assert bad_group.json()["code"] == 1004
    assert bad_group.json()["message"] == "分组不存在"

    bad_device = support_004.assign(client, admin_token, pid, "DEVICE", [999_999])
    assert bad_device.status_code == 404
    assert bad_device.json()["code"] == 1004
    assert bad_device.json()["message"] == "设备不存在"

    for target_type in ("USER", "group", ""):
        resp = support_004.assign(client, admin_token, pid, target_type, [group["id"]])
        assert resp.status_code == 422, (target_type, resp.text)
        assert resp.json()["code"] == 1001, target_type
    bad_type = support_004.assign(client, admin_token, pid, "USER", [group["id"]])
    assert bad_type.json()["message"] == "targetType 必须为 GROUP 或 DEVICE"
    assert bad_type.json()["data"]["errors"][0]["field"] == "targetType"

    empty_ids = support_004.assign(client, admin_token, pid, "GROUP", [])
    assert empty_ids.status_code == 422
    assert empty_ids.json()["code"] == 1001

    # 一半合法一半不存在 → 整体 404 且不落任何分配
    mixed = support_004.assign(client, admin_token, pid, "GROUP", [group["id"], 999_999])
    assert mixed.status_code == 404
    assert mixed.json()["message"] == "分组不存在"
    assert support_004.detail(client, admin_token, pid)["assignments"] == []

    deduped = support_004.assign_ok(
        client, admin_token, pid, "GROUP", [group["id"], group["id"], group["id"]]
    )
    assert len(deduped) == 1
    assert _assignment_count(app, pid) == 1


# --------------------------------------------------------------------------- #
# AC-23 幂等：重复分配不新增行、不重复计数、不写第二条 POLICY_ASSIGN 审计
# --------------------------------------------------------------------------- #
def test_ac23_assignment_idempotent(client, app, base_data, admin_token):
    # AC-23
    group_a = support_002.create_group(client, admin_token, name="ac23-分组A")
    group_b = support_002.create_group(client, admin_token, name="ac23-分组B")
    policy = support_004.create_policy(client, admin_token, name="ac23-策略")
    pid = policy["id"]

    first = support_004.assign_ok(client, admin_token, pid, "GROUP", [group_a["id"]])
    assert len(first) == 1
    assert len(support.load_audits(app, "POLICY_ASSIGN")) == 1
    assert _assignment_count(app, pid) == 1

    repeat = support_004.assign_ok(client, admin_token, pid, "GROUP", [group_a["id"]])
    assert repeat == first
    assert len(support.load_audits(app, "POLICY_ASSIGN")) == 1
    assert _assignment_count(app, pid) == 1

    batch = support_004.assign_ok(
        client, admin_token, pid, "GROUP", [group_a["id"], group_b["id"]]
    )
    assert len(batch) == 2
    assigns = support.load_audits(app, "POLICY_ASSIGN")
    assert len(assigns) == 2
    assert "count=1" in (assigns[1].detail or "")
    assert f"targetIds={group_b['id']}" in (assigns[1].detail or "")
    assert _assignment_count(app, pid) == 2

    again = support_004.assign_ok(
        client, admin_token, pid, "GROUP", [group_a["id"], group_b["id"]]
    )
    assert len(again) == 2
    assert len(support.load_audits(app, "POLICY_ASSIGN")) == 2
    assert _assignment_count(app, pid) == 2
    listed = support_004.list_policies_ok(client, admin_token, keyword="ac23-策略")
    assert listed["items"][0]["assignmentCount"] == 2


# --------------------------------------------------------------------------- #
# AC-24 移除分配；不存在或不属于该策略 → 404/1004「策略分配不存在」
# --------------------------------------------------------------------------- #
def test_ac24_remove_assignment(client, app, base_data, admin_token):
    # AC-24
    group_a = support_002.create_group(client, admin_token, name="ac24-分组A")
    group_b = support_002.create_group(client, admin_token, name="ac24-分组B")
    policy_a = support_004.create_policy(client, admin_token, name="ac24-策略A")
    policy_b = support_004.create_policy(client, admin_token, name="ac24-策略B")
    assigned_a = support_004.assign_ok(
        client, admin_token, policy_a["id"], "GROUP", [group_a["id"]]
    )[0]
    assigned_b = support_004.assign_ok(
        client, admin_token, policy_b["id"], "GROUP", [group_b["id"]]
    )[0]

    removed = support_004.unassign(client, admin_token, policy_a["id"], assigned_a["id"])
    assert removed.status_code == 200, removed.text
    assert removed.json()["data"] is None
    assert support_004.detail(client, admin_token, policy_a["id"])["assignments"] == []
    assert _assignment_count(app, policy_a["id"]) == 0

    again = support_004.unassign(client, admin_token, policy_a["id"], assigned_a["id"])
    assert again.status_code == 404
    assert again.json()["code"] == 1004
    assert again.json()["message"] == "策略分配不存在"

    cross = support_004.unassign(client, admin_token, policy_a["id"], assigned_b["id"])
    assert cross.status_code == 404
    assert cross.json()["code"] == 1004
    assert cross.json()["message"] == "策略分配不存在"
    assert len(support_004.detail(client, admin_token, policy_b["id"])["assignments"]) == 1
    assert _assignment_count(app, policy_b["id"]) == 1

    unknown = support_004.unassign(client, admin_token, policy_a["id"], 999_999)
    assert unknown.status_code == 404
    assert unknown.json()["message"] == "策略分配不存在"


# --------------------------------------------------------------------------- #
# AC-25 同策略多路径命中（多分组 + 直挂）只计一次命中
# --------------------------------------------------------------------------- #
def test_ac25_multi_path_hit_counts_once(client, base_data, admin_token):
    # AC-25
    group_a = support_002.create_group(client, admin_token, name="ac25-分组A")
    group_b = support_002.create_group(client, admin_token, name="ac25-分组B")
    support_004.create_device(
        client,
        admin_token,
        "ac25-dev",
        api_level=30,
        group_ids=[group_a["id"], group_b["id"]],
    )
    pk = support_004.device_pk(client, admin_token, "ac25-dev")
    policy_a = support_004.create_policy(
        client, admin_token, name="ac25-A", body={"cameraDisabled": True}
    )
    policy_b = support_004.create_policy(
        client, admin_token, name="ac25-B", body={"cameraDisabled": False}
    )
    assert support_004.enable_policy(client, admin_token, policy_a["id"]).status_code == 200
    assert support_004.enable_policy(client, admin_token, policy_b["id"]).status_code == 200
    # A 经两个分组 + 直挂三条路径命中同一设备
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group_a["id"]])
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group_b["id"]])
    support_004.assign_ok(client, admin_token, policy_a["id"], "DEVICE", [pk])
    support_004.assign_ok(client, admin_token, policy_b["id"], "GROUP", [group_a["id"]])

    data = support_004.conflicts_ok(client, admin_token)
    assert data["total"] == 1
    item = data["items"][0]
    assert item["field"] == "cameraDisabled"
    assert item["affectedDeviceCount"] == 1
    assert item["affectedDevices"] == ["ac25-dev"]
    assert item["devicesTruncated"] is False
    assert len(item["values"]) == 2


# --------------------------------------------------------------------------- #
# AC-26 POLICY_ASSIGN / POLICY_UNASSIGN 审计（policyId/name/targetType/targetId 或 count）
# --------------------------------------------------------------------------- #
def test_ac26_assign_unassign_audit(client, app, base_data, admin_token):
    # AC-26
    group_a = support_002.create_group(client, admin_token, name="ac26-分组A")
    group_b = support_002.create_group(client, admin_token, name="ac26-分组B")
    policy = support_004.create_policy(client, admin_token, name="ac26-策略")
    pid = policy["id"]

    batch = support_004.assign_ok(
        client, admin_token, pid, "GROUP", [group_a["id"], group_b["id"]]
    )
    asserts = support.load_audits(app, "POLICY_ASSIGN")
    assert len(asserts) == 1
    row = asserts[0]
    assert row.actor_type == "ADMIN"
    assert row.actor_id == base_data["admin_id"]
    assert row.target_type == "POLICY"
    assert row.target_id == str(pid)
    assert row.result == "SUCCESS"
    detail = row.detail or ""
    assert f"policyId={pid}" in detail
    assert "name=ac26-策略" in detail
    assert "targetType=GROUP" in detail
    assert f"targetIds={group_a['id']},{group_b['id']}" in detail
    assert "count=2" in detail

    for item in batch:
        assert support_004.unassign(client, admin_token, pid, item["id"]).status_code == 200
    unassigns = support.load_audits(app, "POLICY_UNASSIGN")
    assert len(unassigns) == 2
    for row, item in zip(unassigns, batch, strict=True):
        assert row.actor_type == "ADMIN"
        assert row.actor_id == base_data["admin_id"]
        assert row.target_type == "POLICY"
        assert row.target_id == str(pid)
        detail = row.detail or ""
        assert f"policyId={pid}" in detail
        assert "name=ac26-策略" in detail
        assert "targetType=GROUP" in detail
        assert f"targetId={item['targetId']}" in detail
    assert _assignment_count(app, pid) == 0


# --------------------------------------------------------------------------- #
# AC-27 删除分组/设备时同事务清理 policy_assignment；002 既有语义不变
# --------------------------------------------------------------------------- #
def test_ac27_delete_group_and_device_cleanup(client, app, base_data, admin_token):
    # AC-27
    group = support_002.create_group(client, admin_token, name="ac27-分组")
    support_004.create_device(
        client, admin_token, "ac27-dev", api_level=30, group_ids=[group["id"]]
    )
    pk = support_004.device_pk(client, admin_token, "ac27-dev")
    policy_a = support_004.create_policy(
        client, admin_token, name="ac27-A", body={"cameraDisabled": True}
    )
    policy_b = support_004.create_policy(
        client, admin_token, name="ac27-B", body={"cameraDisabled": False}
    )
    assert support_004.enable_policy(client, admin_token, policy_a["id"]).status_code == 200
    assert support_004.enable_policy(client, admin_token, policy_b["id"]).status_code == 200
    support_004.assign_ok(client, admin_token, policy_a["id"], "GROUP", [group["id"]])
    support_004.assign_ok(client, admin_token, policy_a["id"], "DEVICE", [pk])
    support_004.assign_ok(client, admin_token, policy_b["id"], "DEVICE", [pk])
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1
    assert len(support_004.detail(client, admin_token, policy_a["id"])["assignments"]) == 2

    # 002 语义：非空分组不可删除（400/1006）
    other_group = support_002.create_group(client, admin_token, name="ac27-非空分组")
    added = support_004.add_group_member(client, admin_token, other_group["id"], [pk])
    assert added.status_code == 200
    blocked = client.delete(f"/api/device-groups/{other_group['id']}", headers=h(admin_token))
    assert blocked.status_code == 400
    assert blocked.json()["code"] == 1006
    assert blocked.json()["message"] == "该分组下仍有设备，无法删除"

    # 删除空分组 → 清理指向该分组的分配
    assert support_004.remove_group_member(client, admin_token, group["id"], pk).status_code == 200
    deleted_group = client.delete(f"/api/device-groups/{group['id']}", headers=h(admin_token))
    assert deleted_group.status_code == 200
    assert deleted_group.json()["data"] is None
    after_group = support_004.detail(client, admin_token, policy_a["id"])
    assert [item["targetType"] for item in after_group["assignments"]] == ["DEVICE"]
    assert _assignment_count(app, policy_a["id"]) == 1
    listed = support_004.list_policies_ok(client, admin_token, keyword="ac27-A")
    assert listed["items"][0]["assignmentCount"] == 1
    assert support_004.conflicts_ok(client, admin_token)["total"] == 1

    # 删除设备 → 清理指向该设备的分配，冲突消失
    unassign_before = len(support.load_audits(app, "POLICY_UNASSIGN"))
    deleted_device = client.delete(f"/api/devices/{pk}", headers=h(admin_token))
    assert deleted_device.status_code == 200
    assert deleted_device.json()["data"] is None
    assert support_004.detail(client, admin_token, policy_a["id"])["assignments"] == []
    assert support_004.detail(client, admin_token, policy_b["id"])["assignments"] == []
    assert _assignment_count(app, policy_a["id"]) == 0
    assert _assignment_count(app, policy_b["id"]) == 0
    assert support_004.conflicts_ok(client, admin_token) == {"items": [], "total": 0}
    # 清理联动不新增 POLICY_UNASSIGN 审计
    assert len(support.load_audits(app, "POLICY_UNASSIGN")) == unassign_before

    # 002 既有删除语义不变：未知设备 404/1004「设备不存在」
    unknown = client.delete("/api/devices/999999", headers=h(admin_token))
    assert unknown.status_code == 404
    assert unknown.json()["code"] == 1004
    assert unknown.json()["message"] == "设备不存在"
