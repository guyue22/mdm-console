"""004 AC-01~AC-13、AC-17~AC-18：字段目录、策略 CRUD、版本快照、重名与 priority 校验。"""

from __future__ import annotations

import re

from sqlalchemy import select

from app.models import Policy, PolicyVersion
from app.modules.policy import policy_fields
from tests import support, support_002, support_004
from tests.support_004 import h

DETAIL_KEYS = {
    "id",
    "name",
    "description",
    "priority",
    "status",
    "version",
    "body",
    "assignments",
    "fieldWarnings",
    "conflictCount",
    "createdByUsername",
    "createdAt",
    "updatedAt",
}
LIST_ITEM_KEYS = {
    "id",
    "name",
    "description",
    "priority",
    "status",
    "version",
    "fieldCount",
    "assignmentCount",
    "updatedAt",
}
VERSION_ITEM_KEYS = {
    "version",
    "name",
    "description",
    "priority",
    "body",
    "createdByUsername",
    "createdAt",
}
FIELD_ITEM_KEYS = {
    "key",
    "label",
    "type",
    "minApiLevel",
    "strictness",
    "constraints",
}
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

EXPECTED_FIELDS: list[tuple[str, str, int, str, dict]] = [
    ("cameraDisabled", "bool", 21, "trueStricter", {}),
    ("bluetoothDisabled", "bool", 21, "trueStricter", {}),
    ("usbDebuggingDisabled", "bool", 21, "trueStricter", {}),
    ("installUnknownSourcesDisabled", "bool", 21, "trueStricter", {}),
    ("wifiDisabled", "bool", 21, "trueStricter", {}),
    (
        "screenLockTimeoutSeconds",
        "int",
        23,
        "smallerStricter",
        {"min": 15, "max": 3600, "unit": "秒"},
    ),
    ("passwordMinLength", "int", 21, "largerStricter", {"min": 4, "max": 16, "unit": "位"}),
    ("storageEncryptionRequired", "bool", 23, "trueStricter", {}),
    ("screenCaptureDisabled", "bool", 21, "trueStricter", {}),
]


def _post_policy(client, admin_token, payload: dict):
    return client.post("/api/policies", json=payload, headers=h(admin_token))


def _assert_422(resp, message: str | None = None, *, field: str | None = None) -> dict:
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == 1001, body
    errors = body["data"]["errors"]
    assert isinstance(errors, list) and errors, body
    if message is not None:
        assert message in body["message"], body
        assert any(error["message"] == body["message"] for error in errors), errors
    if field is not None:
        assert errors[0]["field"] == field, errors
    return body


def _policy_versions(app, policy_id: int) -> list[PolicyVersion]:
    with app.state.session_factory() as db:
        return list(
            db.scalars(
                select(PolicyVersion)
                .where(PolicyVersion.policy_id == policy_id)
                .order_by(PolicyVersion.version.asc())
            ).all()
        )


# --------------------------------------------------------------------------- #
# AC-01 字段目录：9 项、顺序同 spec §2.1、结构稳定
# --------------------------------------------------------------------------- #
def test_ac01_policy_fields_catalog(client, base_data, admin_token):
    # AC-01
    resp = client.get("/api/policy-fields", headers=h(admin_token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["code"] == 0
    items = resp.json()["data"]["items"]
    assert len(items) == 9
    assert [item["key"] for item in items] == [entry[0] for entry in EXPECTED_FIELDS]
    for item, expected in zip(items, EXPECTED_FIELDS, strict=True):
        key, type_, min_api, strictness, constraints = expected
        assert set(item.keys()) == FIELD_ITEM_KEYS, item
        assert item["key"] == key
        assert item["label"]
        assert item["type"] == type_
        assert item["minApiLevel"] == min_api
        assert item["strictness"] == strictness
        assert item["constraints"] == constraints
    assert items[0]["label"] == "禁用相机"
    assert items[5]["label"] == "锁屏超时（秒）"


# --------------------------------------------------------------------------- #
# AC-02 创建策略：DRAFT、version=1、默认 priority=50、body 规范化
# --------------------------------------------------------------------------- #
def test_ac02_create_policy_draft_v1(client, app, base_data, admin_token):
    # AC-02
    resp = _post_policy(
        client,
        admin_token,
        {
            "name": "  相机管控策略  ",
            "description": "禁用相机与截屏",
            "body": {"screenCaptureDisabled": True, "cameraDisabled": True},
        },
    )
    assert resp.status_code == 200, resp.text
    detail = resp.json()["data"]
    assert set(detail.keys()) == DETAIL_KEYS
    assert detail["name"] == "相机管控策略"
    assert detail["description"] == "禁用相机与截屏"
    assert detail["priority"] == 50
    assert detail["status"] == "DRAFT"
    assert detail["version"] == 1
    # 按元数据顺序重排 + 紧凑序列化（camelCase 原样输出为 JSON 对象）
    assert list(detail["body"].keys()) == ["cameraDisabled", "screenCaptureDisabled"]
    assert detail["body"] == {"cameraDisabled": True, "screenCaptureDisabled": True}
    assert detail["assignments"] == []
    assert detail["fieldWarnings"] == []
    assert detail["conflictCount"] == 0
    assert detail["createdByUsername"] == "admin"
    assert ISO_RE.match(detail["createdAt"])
    assert detail["updatedAt"] == detail["createdAt"]

    with app.state.session_factory() as db:
        row = db.scalar(select(Policy).where(Policy.id == detail["id"]))
        assert row is not None
        assert row.body_json == '{"cameraDisabled":true,"screenCaptureDisabled":true}'
        assert row.status == "DRAFT"
        assert row.version == 1
        assert row.created_by == base_data["admin_id"]
        assert row.updated_by == base_data["admin_id"]


# --------------------------------------------------------------------------- #
# AC-03 创建即写 version=1 快照，内容与策略一致
# --------------------------------------------------------------------------- #
def test_ac03_create_writes_v1_snapshot(client, app, base_data, admin_token):
    # AC-03
    detail = support_004.create_policy(
        client,
        admin_token,
        name="ac03-快照策略",
        description="v1 说明",
        priority=66,
        body={"passwordMinLength": 8, "cameraDisabled": True},
    )
    rows = _policy_versions(app, detail["id"])
    assert len(rows) == 1
    snap = rows[0]
    assert snap.version == 1
    assert snap.name == "ac03-快照策略"
    assert snap.description == "v1 说明"
    assert snap.priority == 66
    assert snap.body_json == '{"cameraDisabled":true,"passwordMinLength":8}'
    assert snap.created_by == base_data["admin_id"]

    versions = support_004.versions_ok(client, admin_token, detail["id"])
    assert len(versions["items"]) == 1
    item = versions["items"][0]
    assert set(item.keys()) == VERSION_ITEM_KEYS
    assert item["version"] == 1
    assert item["name"] == snap.name
    assert item["description"] == snap.description
    assert item["priority"] == 66
    assert item["body"] == {"cameraDisabled": True, "passwordMinLength": 8}
    assert item["createdByUsername"] == "admin"
    assert ISO_RE.match(item["createdAt"])


# --------------------------------------------------------------------------- #
# AC-04 body 未知字段 / 类型错误 → 422/1001（顶层 message 为具体原因）
# --------------------------------------------------------------------------- #
def test_ac04_body_unknown_field_or_bad_types_422(client, base_data, admin_token):
    # AC-04
    unknown = _post_policy(
        client,
        admin_token,
        {"name": "ac04-未知字段", "body": {"cameraDisabled": True, "unknownField": 1}},
    )
    body = _assert_422(unknown, "策略体包含未知字段", field="body")
    assert body["message"] == "策略体包含未知字段"

    for bad in ("true", 1, 0, None, [], {}):
        resp = _post_policy(
            client, admin_token, {"name": "ac04-bool", "body": {"cameraDisabled": bad}}
        )
        _assert_422(resp, "cameraDisabled 必须为布尔值", field="body.cameraDisabled")

    for bad in ("8", 8.5, True, False, None):
        resp = _post_policy(
            client, admin_token, {"name": "ac04-int", "body": {"passwordMinLength": bad}}
        )
        _assert_422(resp, "passwordMinLength 必须为整数", field="body.passwordMinLength")

    resp = _post_policy(
        client,
        admin_token,
        {"name": "ac04-int2", "body": {"screenLockTimeoutSeconds": "30"}},
    )
    _assert_422(resp, "screenLockTimeoutSeconds 必须为整数", field="body.screenLockTimeoutSeconds")

    listed = support_004.list_policies_ok(client, admin_token, keyword="ac04-")
    assert listed["total"] == 0


# --------------------------------------------------------------------------- #
# AC-05 body 越界 / 空对象 → 422/1001（空 body 文案含「至少包含一个控制项」）
# --------------------------------------------------------------------------- #
def test_ac05_body_out_of_range_or_empty_422(client, base_data, admin_token):
    # AC-05
    for value in (3, 17):
        resp = _post_policy(
            client,
            admin_token,
            {"name": "ac05-pwd", "body": {"passwordMinLength": value}},
        )
        _assert_422(resp, "passwordMinLength 必须在 4~16 之间", field="body.passwordMinLength")

    for value in (14, 3601):
        resp = _post_policy(
            client,
            admin_token,
            {"name": "ac05-lock", "body": {"screenLockTimeoutSeconds": value}},
        )
        _assert_422(
            resp,
            "screenLockTimeoutSeconds 必须在 15~3600 之间",
            field="body.screenLockTimeoutSeconds",
        )

    empty = _post_policy(client, admin_token, {"name": "ac05-empty", "body": {}})
    body = _assert_422(empty, "至少包含一个控制项", field="body")
    assert body["message"] == "策略体至少包含一个控制项"

    # 边界值合法
    support_004.create_policy(client, admin_token, name="ac05-4", body={"passwordMinLength": 4})
    support_004.create_policy(client, admin_token, name="ac05-16", body={"passwordMinLength": 16})
    support_004.create_policy(
        client, admin_token, name="ac05-15", body={"screenLockTimeoutSeconds": 15}
    )
    support_004.create_policy(
        client, admin_token, name="ac05-3600", body={"screenLockTimeoutSeconds": 3600}
    )


# --------------------------------------------------------------------------- #
# AC-06 body 非对象 / 序列化超 4096 字节 → 422/1001
# --------------------------------------------------------------------------- #
def test_ac06_body_not_object_or_over_4096_422(
    client, base_data, admin_token, monkeypatch
):
    # AC-06
    for bad in ([], "cameraDisabled", None, 42, True):
        resp = _post_policy(client, admin_token, {"name": "ac06-非对象", "body": bad})
        _assert_422(resp, "策略体必须为 JSON 对象", field="body")

    # 白名单字段总量远小于 4096 字节；通过收紧上限验证超限分支（同一校验函数）
    monkeypatch.setattr(policy_fields, "POLICY_BODY_MAX_BYTES", 20)
    over = _post_policy(
        client,
        admin_token,
        {"name": "ac06-超长", "body": {"cameraDisabled": True, "passwordMinLength": 8}},
    )
    _assert_422(over, "策略体序列化后不得超过 20 字节", field="body")
    monkeypatch.undo()
    assert policy_fields.POLICY_BODY_MAX_BYTES == 4096

    listed = support_004.list_policies_ok(client, admin_token, keyword="ac06-")
    assert listed["total"] == 0


# --------------------------------------------------------------------------- #
# AC-07 重名（创建 / 改名）→ 409/1005「策略名称已存在」；名称长度与空白
# --------------------------------------------------------------------------- #
def test_ac07_duplicate_name_409(client, app, base_data, admin_token):
    # AC-07
    first = support_004.create_policy(client, admin_token, name="ac07-重名策略")
    dup = _post_policy(
        client, admin_token, {"name": "ac07-重名策略", "body": {"wifiDisabled": True}}
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["code"] == 1005
    assert dup.json()["message"] == "策略名称已存在"

    dup_trim = _post_policy(
        client, admin_token, {"name": "  ac07-重名策略  ", "body": {"wifiDisabled": True}}
    )
    assert dup_trim.status_code == 409
    assert dup_trim.json()["message"] == "策略名称已存在"

    other = support_004.create_policy(client, admin_token, name="ac07-另一策略")
    rename = support_004.put_policy(client, admin_token, other["id"], {"name": "ac07-重名策略"})
    assert rename.status_code == 409
    assert rename.json()["code"] == 1005
    assert rename.json()["message"] == "策略名称已存在"
    # 失败不改策略、不升版本
    unchanged = support_004.detail(client, admin_token, other["id"])
    assert unchanged["name"] == "ac07-另一策略"
    assert unchanged["version"] == 1

    # 名称长度：1~64，长 65 拒绝；纯空白 trim 后为空拒绝
    long_name = "x" * 65
    _assert_422(
        _post_policy(client, admin_token, {"name": long_name, "body": {"wifiDisabled": True}}),
        field="name",
    )
    blank = _post_policy(client, admin_token, {"name": "   ", "body": {"wifiDisabled": True}})
    _assert_422(blank, field="name")
    support_004.create_policy(client, admin_token, name="y" * 64)
    assert first["name"] == "ac07-重名策略"


# --------------------------------------------------------------------------- #
# AC-08 列表：分页、keyword（name/description）、status 筛选与项结构
# --------------------------------------------------------------------------- #
def test_ac08_list_policies_filters_pagination(client, base_data, admin_token):
    # AC-08
    group = support_002.create_group(client, admin_token, name="ac08-分组")
    alpha = support_004.create_policy(
        client,
        admin_token,
        name="ac08-阿尔法策略",
        description="alpha 描述",
        body={"cameraDisabled": True},
    )
    beta = support_004.create_policy(
        client, admin_token, name="ac08-贝塔策略", body={"passwordMinLength": 8}
    )
    gamma = support_004.create_policy(
        client, admin_token, name="ac08-伽马策略", body={"wifiDisabled": True}
    )
    assert support_004.enable_policy(client, admin_token, beta["id"]).status_code == 200
    assert support_004.enable_policy(client, admin_token, gamma["id"]).status_code == 200
    assert support_004.disable_policy(client, admin_token, gamma["id"]).status_code == 200
    support_004.assign_ok(client, admin_token, alpha["id"], "GROUP", [group["id"]])

    listed = support_004.list_policies_ok(client, admin_token, keyword="ac08-")
    assert set(listed.keys()) == {"items", "total", "page", "size"}
    assert listed["total"] == 3
    assert listed["page"] == 1 and listed["size"] == 20
    items = listed["items"]
    assert [item["name"] for item in items] == [
        "ac08-阿尔法策略",
        "ac08-贝塔策略",
        "ac08-伽马策略",
    ]
    for item in items:
        assert set(item.keys()) == LIST_ITEM_KEYS
        assert ISO_RE.match(item["updatedAt"])
    by_name = {item["name"]: item for item in items}
    assert by_name["ac08-阿尔法策略"]["status"] == "DRAFT"
    assert by_name["ac08-阿尔法策略"]["version"] == 1
    assert by_name["ac08-阿尔法策略"]["fieldCount"] == 1
    assert by_name["ac08-阿尔法策略"]["assignmentCount"] == 1
    assert by_name["ac08-阿尔法策略"]["priority"] == 50
    assert by_name["ac08-贝塔策略"]["status"] == "ACTIVE"
    assert by_name["ac08-贝塔策略"]["assignmentCount"] == 0
    assert by_name["ac08-伽马策略"]["status"] == "DISABLED"

    page1 = support_004.list_policies_ok(client, admin_token, keyword="ac08-", page=1, size=2)
    assert page1["total"] == 3 and page1["page"] == 1 and page1["size"] == 2
    assert len(page1["items"]) == 2
    page2 = support_004.list_policies_ok(client, admin_token, keyword="ac08-", page=2, size=2)
    assert len(page2["items"]) == 1 and page2["items"][0]["name"] == "ac08-伽马策略"

    # description 模糊匹配 / name 模糊匹配 / 无命中
    by_desc = support_004.list_policies_ok(client, admin_token, keyword="alpha")
    assert [item["name"] for item in by_desc["items"]] == ["ac08-阿尔法策略"]
    by_name_kw = support_004.list_policies_ok(client, admin_token, keyword="贝塔")
    assert [item["name"] for item in by_name_kw["items"]] == ["ac08-贝塔策略"]
    none = support_004.list_policies_ok(client, admin_token, keyword="无此策略zzz")
    assert none["total"] == 0 and none["items"] == []

    draft = support_004.list_policies_ok(client, admin_token, keyword="ac08-", status="DRAFT")
    assert [item["name"] for item in draft["items"]] == ["ac08-阿尔法策略"]
    active = support_004.list_policies_ok(client, admin_token, keyword="ac08-", status="ACTIVE")
    assert [item["name"] for item in active["items"]] == ["ac08-贝塔策略"]
    disabled = support_004.list_policies_ok(client, admin_token, keyword="ac08-", status="DISABLED")
    assert [item["name"] for item in disabled["items"]] == ["ac08-伽马策略"]

    bad_status = client.get(
        "/api/policies", params={"status": "BAD"}, headers=h(admin_token)
    )
    _assert_422(bad_status)
    bad_page = client.get("/api/policies", params={"page": 0}, headers=h(admin_token))
    assert bad_page.status_code == 422
    bad_size = client.get("/api/policies", params={"size": 101}, headers=h(admin_token))
    assert bad_size.status_code == 422


# --------------------------------------------------------------------------- #
# AC-09 详情：PolicyDetail 字段与取值
# --------------------------------------------------------------------------- #
def test_ac09_policy_detail_fields(client, base_data, admin_token):
    # AC-09
    group = support_002.create_group(client, admin_token, name="ac09-分组")
    device = support_004.create_device(
        client, admin_token, "ac09-dev", api_level=23, group_ids=[group["id"]]
    )
    assert device["groupIds"] == [group["id"]]
    policy = support_004.create_policy(
        client,
        admin_token,
        name="ac09-详情策略",
        description="详情说明",
        body={"passwordMinLength": 8},
    )
    support_004.assign_ok(client, admin_token, policy["id"], "GROUP", [group["id"]])

    resp = support_004.get_policy(client, admin_token, policy["id"])
    assert resp.status_code == 200
    detail = resp.json()["data"]
    assert set(detail.keys()) == DETAIL_KEYS
    assert detail["id"] == policy["id"]
    assert detail["name"] == "ac09-详情策略"
    assert detail["description"] == "详情说明"
    assert detail["priority"] == 50
    assert detail["status"] == "DRAFT"
    assert detail["version"] == 1
    assert detail["body"] == {"passwordMinLength": 8}
    assert len(detail["assignments"]) == 1
    assignment = detail["assignments"][0]
    assert set(assignment.keys()) == {"id", "targetType", "targetId", "targetName"}
    assert assignment["targetType"] == "GROUP"
    assert assignment["targetId"] == group["id"]
    assert assignment["targetName"] == "ac09-分组"
    assert detail["fieldWarnings"] == []
    assert detail["conflictCount"] == 0
    assert detail["createdByUsername"] == "admin"
    assert ISO_RE.match(detail["createdAt"])
    assert ISO_RE.match(detail["updatedAt"])


# --------------------------------------------------------------------------- #
# AC-10 部分更新、{} 合法、非法字段/值 422/1001
# --------------------------------------------------------------------------- #
def test_ac10_update_partial_and_validation(client, base_data, admin_token):
    # AC-10
    policy = support_004.create_policy(
        client,
        admin_token,
        name="ac10-策略",
        description="旧说明",
        priority=60,
        body={"cameraDisabled": True},
    )
    pid = policy["id"]

    only_desc = support_004.put_policy_ok(client, admin_token, pid, {"description": "新说明"})
    assert only_desc["description"] == "新说明"
    assert only_desc["name"] == "ac10-策略"
    assert only_desc["priority"] == 60
    assert only_desc["body"] == {"cameraDisabled": True}
    assert only_desc["version"] == 2

    multi = support_004.put_policy_ok(
        client,
        admin_token,
        pid,
        {
            "name": "ac10-改名",
            "priority": 75,
            "body": {"passwordMinLength": 10, "wifiDisabled": False},
        },
    )
    assert multi["name"] == "ac10-改名"
    assert multi["priority"] == 75
    assert list(multi["body"].keys()) == ["wifiDisabled", "passwordMinLength"]
    assert multi["version"] == 3

    blank = support_004.put_policy_ok(client, admin_token, pid, {})
    assert blank["version"] == 4
    assert blank["name"] == "ac10-改名" and blank["priority"] == 75
    assert blank["body"] == {"wifiDisabled": False, "passwordMinLength": 10}

    cleared = support_004.put_policy_ok(client, admin_token, pid, {"description": None})
    assert cleared["description"] is None
    assert cleared["version"] == 5

    for payload in (
        {"unknownField": 1},
        {"id": 1},
        {"name": ""},
        {"priority": "high"},
        {"body": {"cameraDisabled": "yes"}},
        {"body": {}},
    ):
        resp = support_004.put_policy(client, admin_token, pid, payload)
        assert resp.status_code == 422, (payload, resp.text)
        assert resp.json()["code"] == 1001
    bad_body = support_004.put_policy(client, admin_token, pid, {"body": {"cameraDisabled": "yes"}})
    assert "cameraDisabled 必须为布尔值" in bad_body.json()["message"]

    final = support_004.detail(client, admin_token, pid)
    assert final["version"] == 5
    assert final["name"] == "ac10-改名"
    assert final["body"] == {"wifiDisabled": False, "passwordMinLength": 10}


# --------------------------------------------------------------------------- #
# AC-11 每次 PUT version+1 且追加一致快照；既有快照不可改
# --------------------------------------------------------------------------- #
def test_ac11_versions_increment_and_snapshots_immutable(client, app, base_data, admin_token):
    # AC-11
    policy = support_004.create_policy(
        client, admin_token, name="ac11-策略", body={"cameraDisabled": True}
    )
    pid = policy["id"]
    support_004.put_policy_ok(client, admin_token, pid, {"description": "v2 说明"})
    third = support_004.put_policy_ok(
        client, admin_token, pid, {"body": {"passwordMinLength": 12}}
    )
    assert third["version"] == 3

    versions = support_004.versions_ok(client, admin_token, pid)
    items = versions["items"]
    assert [item["version"] for item in items] == [3, 2, 1]
    for item in items:
        assert set(item.keys()) == VERSION_ITEM_KEYS
        assert item["name"] == "ac11-策略"
        assert item["createdByUsername"] == "admin"
        assert ISO_RE.match(item["createdAt"])

    v1, v2, v3 = items[2], items[1], items[0]
    assert v1["body"] == {"cameraDisabled": True} and v1["description"] is None
    assert v2["body"] == {"cameraDisabled": True} and v2["description"] == "v2 说明"
    assert v3["body"] == {"passwordMinLength": 12} and v3["description"] == "v2 说明"

    rows = _policy_versions(app, pid)
    assert [row.version for row in rows] == [1, 2, 3]
    assert rows[0].body_json == '{"cameraDisabled":true}'
    assert rows[1].description == "v2 说明"
    assert rows[2].body_json == '{"passwordMinLength":12}'
    current = support_004.detail(client, admin_token, pid)
    assert current["version"] == 3 == rows[-1].version


# --------------------------------------------------------------------------- #
# AC-12 值相同 / {} 也产生新版本快照（版本只增不减）
# --------------------------------------------------------------------------- #
def test_ac12_put_same_value_or_empty_still_bumps_version(
    client, app, base_data, admin_token
):
    # AC-12
    policy = support_004.create_policy(
        client, admin_token, name="ac12-策略", priority=50, body={"cameraDisabled": True}
    )
    pid = policy["id"]
    same = support_004.put_policy_ok(
        client,
        admin_token,
        pid,
        {"name": "ac12-策略", "priority": 50, "body": {"cameraDisabled": True}},
    )
    assert same["version"] == 2
    blank = support_004.put_policy_ok(client, admin_token, pid, {})
    assert blank["version"] == 3

    rows = _policy_versions(app, pid)
    assert [row.version for row in rows] == [1, 2, 3]
    assert {row.body_json for row in rows} == {'{"cameraDisabled":true}'}
    versions = support_004.versions_ok(client, admin_token, pid)["items"]
    assert [item["version"] for item in versions] == [3, 2, 1]
    audits = support.load_audits(app, "POLICY_UPDATE")
    assert len(audits) == 2


# --------------------------------------------------------------------------- #
# AC-13 未知策略 id → 404/1004「策略不存在」
# --------------------------------------------------------------------------- #
def test_ac13_unknown_policy_id_404(client, base_data, admin_token):
    # AC-13
    missing = 999_999
    responses = [
        support_004.get_policy(client, admin_token, missing),
        support_004.put_policy(client, admin_token, missing, {}),
        client.delete(f"/api/policies/{missing}", headers=h(admin_token)),
        support_004.enable_policy(client, admin_token, missing),
        support_004.disable_policy(client, admin_token, missing),
        support_004.versions(client, admin_token, missing),
        support_004.assign(client, admin_token, missing, "GROUP", [1]),
        support_004.unassign(client, admin_token, missing, 1),
    ]
    for resp in responses:
        assert resp.status_code == 404, resp.text
        body = resp.json()
        assert body["code"] == 1004
        assert body["message"] == "策略不存在"


# --------------------------------------------------------------------------- #
# AC-17 priority 仅接受 1~100 的严格整数
# --------------------------------------------------------------------------- #
def test_ac17_priority_strict_int_range(client, base_data, admin_token):
    # AC-17
    low = support_004.create_policy(client, admin_token, name="ac17-1", priority=1)
    high = support_004.create_policy(client, admin_token, name="ac17-100", priority=100)
    assert low["priority"] == 1
    assert high["priority"] == 100

    for bad in (True, False, 50.5, 50.0, "50", 0, 101, -1, None):
        resp = _post_policy(
            client,
            admin_token,
            {"name": "ac17-bad", "priority": bad, "body": {"cameraDisabled": True}},
        )
        assert resp.status_code == 422, (bad, resp.text)
        assert resp.json()["code"] == 1001, bad

    policy = support_004.create_policy(client, admin_token, name="ac17-更新")
    for bad in (True, 50.5, "50", 0, 101):
        resp = support_004.put_policy(client, admin_token, policy["id"], {"priority": bad})
        assert resp.status_code == 422, (bad, resp.text)
        assert resp.json()["code"] == 1001, bad
    unchanged = support_004.detail(client, admin_token, policy["id"])
    assert unchanged["priority"] == 50 and unchanged["version"] == 1


# --------------------------------------------------------------------------- #
# AC-18 更新 priority → version+1 + 快照；未传 priority 默认 50
# --------------------------------------------------------------------------- #
def test_ac18_update_priority_bumps_version_and_default_50(
    client, app, base_data, admin_token
):
    # AC-18
    policy = support_004.create_policy(client, admin_token, name="ac18-策略")
    assert policy["priority"] == 50
    updated = support_004.put_policy_ok(
        client, admin_token, policy["id"], {"priority": 88}
    )
    assert updated["priority"] == 88
    assert updated["version"] == 2

    items = support_004.versions_ok(client, admin_token, policy["id"])["items"]
    assert [item["version"] for item in items] == [2, 1]
    assert items[0]["priority"] == 88
    assert items[1]["priority"] == 50
    assert items[0]["body"] == items[1]["body"] == {"cameraDisabled": True}

    audits = support.load_audits(app, "POLICY_UPDATE")
    assert len(audits) == 1
    detail = audits[0].detail or ""
    assert "version=2" in detail
    assert "fields=priority" in detail
