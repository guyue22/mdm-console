"""004 AC-41~AC-45、AC-55：权限目录、审计动作、权限即时生效、契约计数与迁移升降级。"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import inspect, text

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
from app.models.enums import AuditAction
from tests import support, support_002, support_004
from tests.conftest import TEST_PASSWORD
from tests.support_004 import h

BACKEND_DIR = Path(__file__).resolve().parents[1]

POLICY_PERMISSION_KEYS = {
    "GET /api/policy-fields",
    "GET /api/policies",
    "POST /api/policies",
    "GET /api/policies/{policy_id}",
    "PUT /api/policies/{policy_id}",
    "DELETE /api/policies/{policy_id}",
    "POST /api/policies/{policy_id}/enable",
    "POST /api/policies/{policy_id}/disable",
    "GET /api/policies/{policy_id}/versions",
    "POST /api/policies/{policy_id}/assignments",
    "DELETE /api/policies/{policy_id}/assignments/{assignment_id}",
    "GET /api/policy-conflicts",
}

POLICY_AUDIT_ACTIONS = {
    "POLICY_CREATE",
    "POLICY_UPDATE",
    "POLICY_ENABLE",
    "POLICY_DISABLE",
    "POLICY_DELETE",
    "POLICY_ASSIGN",
    "POLICY_UNASSIGN",
}

POLICY_ENDPOINTS = [
    ("GET", "/api/policy-fields", None),
    ("GET", "/api/policies", None),
    ("POST", "/api/policies", {"name": "denied", "body": {"cameraDisabled": True}}),
    ("GET", "/api/policies/1", None),
    ("PUT", "/api/policies/1", {}),
    ("DELETE", "/api/policies/1", None),
    ("POST", "/api/policies/1/enable", None),
    ("POST", "/api/policies/1/disable", None),
    ("GET", "/api/policies/1/versions", None),
    (
        "POST",
        "/api/policies/1/assignments",
        {"targetType": "GROUP", "targetIds": [1]},
    ),
    ("DELETE", "/api/policies/1/assignments/1", None),
    ("GET", "/api/policy-conflicts", None),
]


# --------------------------------------------------------------------------- #
# AC-41 12 个新权限键 + 策略管理分组 + 管理员 37 项 / 默认角色 0 权限 403
# --------------------------------------------------------------------------- #
def test_ac41_policy_permissions_and_default_denied(
    client, app, public_pem, base_data, admin_token
):
    # AC-41
    keys = all_keys()
    assert len(keys) == 37
    assert MODULE_POLICY == "策略管理"

    resp = client.get("/api/permissions", headers=h(admin_token))
    assert resp.status_code == 200
    groups = resp.json()["data"]
    assert [group["module"] for group in groups] == [
        MODULE_ROLE,
        MODULE_ADMIN,
        MODULE_DEVICE,
        MODULE_POLICY,
    ]
    assert [len(group["interfaces"]) for group in groups] == [5, 10, 10, 12]
    policy_group = groups[3]
    assert policy_group["module"] == "策略管理"
    assert {item["key"] for item in policy_group["interfaces"]} == POLICY_PERMISSION_KEYS
    flat_keys = [item["key"] for group in groups for item in group["interfaces"]]
    assert flat_keys == list(keys)
    assert set(keys) >= POLICY_PERMISSION_KEYS

    admin_me = client.get("/api/auth/me", headers=h(admin_token))
    assert admin_me.status_code == 200
    assert admin_me.json()["data"]["permissions"] == list(keys)
    assert len(admin_me.json()["data"]["permissions"]) == 37

    support.create_admin(
        app,
        username="ac41-default",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
    )
    login_data, _ = support.full_login(client, public_pem, "ac41-default", TEST_PASSWORD)
    token = login_data["accessToken"]
    me = client.get("/api/auth/me", headers=h(token))
    assert me.json()["data"]["permissions"] == []

    for method, path, body in POLICY_ENDPOINTS:
        denied = client.request(method, path, json=body, headers=h(token))
        assert denied.status_code == 403, (method, path, denied.text)
        assert denied.json()["code"] == 1003, (method, path)
    denied_audits = support.load_audits(app, "ACCESS_DENIED")
    assert len(denied_audits) >= len(POLICY_ENDPOINTS)
    for row in denied_audits[-len(POLICY_ENDPOINTS):]:
        assert row.result == "FAIL"
        assert row.target_type == "PERMISSION"
    assert support_004.list_policies_ok(client, admin_token)["total"] == 0


# --------------------------------------------------------------------------- #
# AC-42 7 个新审计 action 由真实操作触发；detail 只含非敏感信息
# --------------------------------------------------------------------------- #
def test_ac42_policy_audit_actions_triggered(client, app, base_data, admin_token):
    # AC-42
    assert len(list(AuditAction)) == 40
    action_values = {action.value for action in AuditAction}
    assert action_values >= POLICY_AUDIT_ACTIONS
    assert {action.name for action in AuditAction} >= POLICY_AUDIT_ACTIONS

    group = support_002.create_group(client, admin_token, name="ac42-分组")
    policy = support_004.create_policy(
        client, admin_token, name="ac42-审计策略", description="初始说明"
    )
    pid = policy["id"]
    assert support_004.put_policy(
        client, admin_token, pid, {"description": "更新说明"}
    ).status_code == 200
    assert support_004.enable_policy(client, admin_token, pid).status_code == 200
    assignment = support_004.assign_ok(client, admin_token, pid, "GROUP", [group["id"]])[0]
    assert support_004.unassign(client, admin_token, pid, assignment["id"]).status_code == 200
    assert support_004.disable_policy(client, admin_token, pid).status_code == 200
    deleted = client.delete(f"/api/policies/{pid}", headers=h(admin_token))
    assert deleted.status_code == 200
    assert deleted.json()["data"] is None

    rows = [row for row in support.load_audits(app) if row.action.startswith("POLICY_")]
    by_action: dict[str, list] = {}
    for row in rows:
        by_action.setdefault(row.action, []).append(row)
    assert set(by_action) == POLICY_AUDIT_ACTIONS
    assert {action: len(items) for action, items in by_action.items()} == {
        "POLICY_CREATE": 1,
        "POLICY_UPDATE": 1,
        "POLICY_ENABLE": 1,
        "POLICY_UNASSIGN": 1,
        "POLICY_DISABLE": 1,
        "POLICY_DELETE": 1,
        "POLICY_ASSIGN": 1,
    }
    for action, items in by_action.items():
        for row in items:
            assert row.actor_type == "ADMIN", action
            assert row.actor_id == base_data["admin_id"], action
            assert row.target_type == "POLICY", action
            assert row.target_id == str(pid), action
            assert row.result == "SUCCESS", action
            detail = (row.detail or "").lower()
            assert "password" not in detail, action
            assert "token" not in detail, action
            assert "hash" not in detail, action

    create_detail = by_action["POLICY_CREATE"][0].detail or ""
    assert "name=ac42-审计策略" in create_detail
    assert "priority=50" in create_detail
    assert "version=1" in create_detail
    update_detail = by_action["POLICY_UPDATE"][0].detail or ""
    assert "version=2" in update_detail
    assert "fields=description" in update_detail
    enable_detail = by_action["POLICY_ENABLE"][0].detail or ""
    assert "name=ac42-审计策略" in enable_detail
    assert "fromStatus=DRAFT" in enable_detail and "toStatus=ACTIVE" in enable_detail
    assign_detail = by_action["POLICY_ASSIGN"][0].detail or ""
    assert f"policyId={pid}" in assign_detail
    assert "targetType=GROUP" in assign_detail
    assert f"targetIds={group['id']}" in assign_detail
    assert "count=1" in assign_detail
    unassign_detail = by_action["POLICY_UNASSIGN"][0].detail or ""
    assert f"policyId={pid}" in unassign_detail
    assert "targetType=GROUP" in unassign_detail
    assert f"targetId={group['id']}" in unassign_detail
    disable_detail = by_action["POLICY_DISABLE"][0].detail or ""
    assert "fromStatus=ACTIVE" in disable_detail and "toStatus=DISABLED" in disable_detail
    delete_detail = by_action["POLICY_DELETE"][0].detail or ""
    assert "name=ac42-审计策略" in delete_detail
    assert "version=2" in delete_detail


# --------------------------------------------------------------------------- #
# AC-43 自定义角色部分策略权限：同一 token 即时生效 / 撤销即时 403
# --------------------------------------------------------------------------- #
def test_ac43_custom_role_policy_permissions_immediate(
    client, app, public_pem, base_data, admin_token
):
    # AC-43
    role_id = support.create_role(
        app, name="ac43-策略只读", permissions=("GET /api/policies",)
    )
    support.create_admin(
        app, username="ac43-user", password=TEST_PASSWORD, role_id=role_id
    )
    login_data, _ = support.full_login(client, public_pem, "ac43-user", TEST_PASSWORD)
    token = login_data["accessToken"]

    assert client.get("/api/policies", headers=h(token)).status_code == 200
    assert client.get("/api/policy-fields", headers=h(token)).status_code == 403
    denied_create = client.post(
        "/api/policies",
        json={"name": "ac43-未授权", "body": {"cameraDisabled": True}},
        headers=h(token),
    )
    assert denied_create.status_code == 403 and denied_create.json()["code"] == 1003

    granted = client.put(
        f"/api/roles/{role_id}",
        json={
            "permissions": [
                "GET /api/policies",
                "GET /api/policy-fields",
                "POST /api/policies",
            ]
        },
        headers=h(admin_token),
    )
    assert granted.status_code == 200, granted.text
    assert client.get("/api/policy-fields", headers=h(token)).status_code == 200
    created = client.post(
        "/api/policies",
        json={"name": "ac43-已授权", "body": {"cameraDisabled": True}},
        headers=h(token),
    )
    assert created.status_code == 200, created.text
    assert client.get("/api/policy-conflicts", headers=h(token)).status_code == 403

    revoked = client.put(
        f"/api/roles/{role_id}",
        json={"permissions": ["GET /api/policies"]},
        headers=h(admin_token),
    )
    assert revoked.status_code == 200
    assert client.get("/api/policy-fields", headers=h(token)).status_code == 403
    assert client.get("/api/policies", headers=h(token)).status_code == 200
    assert len(support.load_audits(app, "ACCESS_DENIED")) >= 3


# --------------------------------------------------------------------------- #
# AC-44 数量类口径：权限 37、AuditAction 40、迁移仅 0001~0003、e2e 断言同步
# --------------------------------------------------------------------------- #
def test_ac44_counts_aligned_with_spec(client, base_data, admin_token):
    # AC-44
    assert len(all_keys()) == 37
    assert len(list(AuditAction)) == 40
    migrations = sorted(
        path.name
        for path in (BACKEND_DIR / "alembic" / "versions").glob("*.py")
        if path.name[:1].isdigit()
    )
    assert [name[:4] for name in migrations] == ["0001", "0002", "0003"]
    e2e_source = (BACKEND_DIR.parent / "scripts" / "e2e_001_smoke.py").read_text(
        encoding="utf-8"
    )
    assert "len(perms) == 37" in e2e_source
    assert "permissions 为 37 项" in e2e_source


# --------------------------------------------------------------------------- #
# AC-45 OpenAPI 契约：42 路径 / 53 操作；新增 9 路径 12 操作与查询参数
# --------------------------------------------------------------------------- #
def test_ac45_openapi_contract_42_paths_53_operations(client, base_data, admin_token):
    # AC-45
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

    new_paths = {
        "/api/policy-fields",
        "/api/policies",
        "/api/policies/{policy_id}",
        "/api/policies/{policy_id}/enable",
        "/api/policies/{policy_id}/disable",
        "/api/policies/{policy_id}/versions",
        "/api/policies/{policy_id}/assignments",
        "/api/policies/{policy_id}/assignments/{assignment_id}",
        "/api/policy-conflicts",
    }
    assert len(new_paths) == 9
    assert new_paths <= set(paths)
    new_operations = {
        ("GET", "/api/policy-fields"),
        ("GET", "/api/policies"),
        ("POST", "/api/policies"),
        ("GET", "/api/policies/{policy_id}"),
        ("PUT", "/api/policies/{policy_id}"),
        ("DELETE", "/api/policies/{policy_id}"),
        ("POST", "/api/policies/{policy_id}/enable"),
        ("POST", "/api/policies/{policy_id}/disable"),
        ("GET", "/api/policies/{policy_id}/versions"),
        ("POST", "/api/policies/{policy_id}/assignments"),
        ("DELETE", "/api/policies/{policy_id}/assignments/{assignment_id}"),
        ("GET", "/api/policy-conflicts"),
    }
    assert len(new_operations) == 12
    assert new_operations <= operations
    for method, path in new_operations:
        operation = paths[path][method.lower()]
        assert "200" in {str(code) for code in operation["responses"]}, (method, path)

    list_params = {param["name"] for param in paths["/api/policies"]["get"]["parameters"]}
    assert {"page", "size", "keyword", "status"} <= list_params
    conflict_params = {
        param["name"] for param in paths["/api/policy-conflicts"]["get"]["parameters"]
    }
    assert "policyId" in conflict_params


# --------------------------------------------------------------------------- #
# AC-55 迁移 0003_policies：upgrade head 建三表；downgrade 0002 仅删三表
# --------------------------------------------------------------------------- #
def test_ac55_migration_0003_upgrade_and_downgrade(tmp_path):
    # AC-55
    db_file = tmp_path / "migration_004.db"
    url = f"sqlite:///{db_file.as_posix()}"
    cfg = make_alembic_config(url)
    command.upgrade(cfg, "head")

    engine = build_engine(url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"policy", "policy_version", "policy_assignment"} <= tables
    assert {
        "admin_user",
        "role",
        "role_permission",
        "audit_log",
        "device",
        "device_group",
        "device_group_member",
    } <= tables

    policy_cols = {col["name"] for col in inspector.get_columns("policy")}
    assert policy_cols == {
        "id",
        "name",
        "description",
        "priority",
        "status",
        "version",
        "body_json",
        "created_by",
        "updated_by",
        "created_at",
        "updated_at",
    }
    version_cols = {col["name"] for col in inspector.get_columns("policy_version")}
    assert version_cols == {
        "id",
        "policy_id",
        "version",
        "name",
        "description",
        "priority",
        "body_json",
        "created_by",
        "created_at",
    }
    assignment_cols = {col["name"] for col in inspector.get_columns("policy_assignment")}
    assert assignment_cols == {
        "id",
        "policy_id",
        "target_type",
        "target_id",
        "assigned_by",
        "assigned_at",
    }

    assert ("name",) in {
        tuple(item["column_names"]) for item in inspector.get_unique_constraints("policy")
    }
    assert ("policy_id", "version") in {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("policy_version")
    }
    assert ("policy_id", "target_type", "target_id") in {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("policy_assignment")
    }
    assert "ix_policy_status" in {
        item["name"] for item in inspector.get_indexes("policy")
    }
    assert "ix_policy_assignment_target" in {
        item["name"] for item in inspector.get_indexes("policy_assignment")
    }

    # 001/002 表结构不被改动（device 列集仍含 003 字段）
    device_cols = {col["name"] for col in inspector.get_columns("device")}
    assert {"device_id", "device_token_hash", "api_level", "last_seen_at"} <= device_cols

    command.downgrade(cfg, "0002_device_groups")
    after_inspector = inspect(engine)
    after_tables = set(after_inspector.get_table_names())
    assert not ({"policy", "policy_version", "policy_assignment"} & after_tables)
    assert {
        "admin_user",
        "role",
        "audit_log",
        "device",
        "device_group",
        "device_group_member",
    } <= after_tables
    with engine.connect() as conn:
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert revision == "0002_device_groups"
    engine.dispose()
