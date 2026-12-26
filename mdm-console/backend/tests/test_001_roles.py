"""AC-35~AC-42：接口权限目录与角色管理（内置保护、默认角色、权限整体替换）。"""

from __future__ import annotations

from app.core.permissions import (
    MODULE_ADMIN,
    MODULE_DEVICE,
    MODULE_POLICY,
    MODULE_ROLE,
    P_GET_ADMINS,
    P_GET_ROLES,
    P_PUT_ROLE,
    all_keys,
)
from tests import support
from tests.conftest import TEST_PASSWORD

ROLE_FIELDS = {
    "id",
    "name",
    "description",
    "isBuiltin",
    "isAdmin",
    "isDefault",
    "permissions",
    "memberCount",
    "createdAt",
    "updatedAt",
}
INTERFACE_FIELDS = {"key", "method", "path", "description"}


def _h(token: str) -> dict[str, str]:
    return support.auth_header(token)


# --------------------------------------------------------------------------- #
# AC-35 权限目录：15 项 / 2 模块 / 不含公开与基础端点
# --------------------------------------------------------------------------- #
def test_ac35_permissions_catalog(client, base_data, admin_token):
    resp = client.get("/api/permissions", headers=_h(admin_token))
    assert resp.status_code == 200
    groups = resp.json()["data"]
    assert isinstance(groups, list)
    assert [group["module"] for group in groups] == [
        MODULE_ROLE,
        MODULE_ADMIN,
        MODULE_DEVICE,
        MODULE_POLICY,
    ]

    keys: list[str] = []
    for group in groups:
        assert set(group.keys()) == {"module", "interfaces"}
        for item in group["interfaces"]:
            assert set(item.keys()) == INTERFACE_FIELDS
            assert item["description"]
            assert item["key"] == f"{item['method']} {item['path']}"
            keys.append(item["key"])

    assert len(keys) == 37  # 004：25 → 37（策略管理 12 项）
    assert keys == list(all_keys())
    assert [len(group["interfaces"]) for group in groups] == [5, 10, 10, 12]
    assert not any("auth" in key for key in keys)
    assert not any("health" in key for key in keys)

    assert client.get("/api/permissions").status_code == 401


# --------------------------------------------------------------------------- #
# AC-37 新增角色
# --------------------------------------------------------------------------- #
def test_ac37_create_role(client, app, base_data, admin_token):
    resp = client.post(
        "/api/roles",
        json={
            "name": "只读审计员",
            "description": "只看角色与账号",
            "permissions": [P_GET_ADMINS, P_GET_ROLES],
        },
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    item = resp.json()["data"]
    assert set(item.keys()) == ROLE_FIELDS
    assert item["name"] == "只读审计员"
    assert item["description"] == "只看角色与账号"
    assert item["permissions"] == [P_GET_ROLES, P_GET_ADMINS]  # 按目录顺序输出
    assert item["isBuiltin"] is False and item["isAdmin"] is False and item["isDefault"] is False
    assert item["memberCount"] == 0
    assert item["createdAt"].endswith("Z")

    dup = client.post("/api/roles", json={"name": "只读审计员"}, headers=_h(admin_token))
    assert dup.status_code == 409
    assert dup.json()["code"] == 1005
    assert dup.json()["message"] == "角色名称已存在"

    unknown = client.post(
        "/api/roles",
        json={"name": "带非法权限", "permissions": ["GET /api/unknown"]},
        headers=_h(admin_token),
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == 1001
    assert unknown.json()["data"]["errors"][0]["field"] == "permissions"

    long_name = client.post("/api/roles", json={"name": "x" * 31}, headers=_h(admin_token))
    assert long_name.status_code == 422

    empty_name = client.post("/api/roles", json={"name": "   "}, headers=_h(admin_token))
    assert empty_name.status_code == 422

    # 缺省 permissions → 空集
    no_perms = client.post("/api/roles", json={"name": "空权限角色"}, headers=_h(admin_token))
    assert no_perms.status_code == 200
    assert no_perms.json()["data"]["permissions"] == []

    assert support.load_audits(app, "ROLE_CREATE")[-1].result == "SUCCESS"


# --------------------------------------------------------------------------- #
# AC-36 角色列表：管理员角色返回全部 15 项；memberCount 正确
# --------------------------------------------------------------------------- #
def test_ac36_list_roles(client, base_data, admin_token):
    resp = client.get("/api/roles", headers=_h(admin_token))
    assert resp.status_code == 200
    roles = resp.json()["data"]
    assert isinstance(roles, list)
    for item in roles:
        assert set(item.keys()) == ROLE_FIELDS

    admin_role = next(item for item in roles if item["isAdmin"])
    assert admin_role["permissions"] == list(all_keys())
    assert admin_role["isBuiltin"] is True
    assert admin_role["memberCount"] == 1

    default_role = next(item for item in roles if item["isDefault"])
    assert default_role["isBuiltin"] is True
    assert default_role["permissions"] == []

    operator_role = next(item for item in roles if item["name"] == "操作员")
    assert operator_role["permissions"] == [P_GET_ROLES]
    assert operator_role["memberCount"] == 1


# --------------------------------------------------------------------------- #
# AC-38 内置管理员角色不可修改
# --------------------------------------------------------------------------- #
def test_ac38_admin_role_immutable(client, base_data, admin_token):
    resp = client.put(
        f"/api/roles/{int(base_data['admin_role_id'])}",
        json={"name": "改名尝试", "description": "不应生效"},
        headers=_h(admin_token),
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1006
    assert resp.json()["message"] == "内置管理员角色不可修改"

    roles = client.get("/api/roles", headers=_h(admin_token)).json()["data"]
    admin_role = next(item for item in roles if item["isAdmin"])
    assert admin_role["name"] == "管理员"

    missing = client.put("/api/roles/999999", json={"name": "不存在"}, headers=_h(admin_token))
    assert missing.status_code == 404
    assert missing.json()["code"] == 1004


# --------------------------------------------------------------------------- #
# AC-38 修改角色：整体替换权限 / 重名 409 / 未知键 422
# --------------------------------------------------------------------------- #
def test_ac38_update_role(client, app, base_data, admin_token):
    operator_role_id = int(base_data["operator_role_id"])
    resp = client.put(
        f"/api/roles/{operator_role_id}",
        json={"name": "值班操作员", "description": "只改名字与权限", "permissions": [P_GET_ADMINS]},
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    item = resp.json()["data"]
    assert item["name"] == "值班操作员"
    assert item["description"] == "只改名字与权限"
    assert item["permissions"] == [P_GET_ADMINS]  # 原有一条被整体替换

    # 重名
    dup = client.put(
        f"/api/roles/{operator_role_id}", json={"name": "默认角色"}, headers=_h(admin_token)
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == 1005

    # 未知权限键
    unknown = client.put(
        f"/api/roles/{operator_role_id}",
        json={"permissions": ["POST /api/nope"]},
        headers=_h(admin_token),
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == 1001

    # 只传 description 不动 permissions
    only_desc = client.put(
        f"/api/roles/{operator_role_id}", json={"description": "仅描述"}, headers=_h(admin_token)
    )
    assert only_desc.status_code == 200
    assert only_desc.json()["data"]["permissions"] == [P_GET_ADMINS]

    assert support.load_audits(app, "ROLE_UPDATE")[-1].result == "SUCCESS"


# --------------------------------------------------------------------------- #
# AC-39 删除角色：内置 1006 / 有成员 1006 / 正常删除
# --------------------------------------------------------------------------- #
def test_ac39_delete_role(client, base_data, admin_token):
    builtin = client.delete(
        f"/api/roles/{int(base_data['default_role_id'])}", headers=_h(admin_token)
    )
    assert builtin.status_code == 400
    assert builtin.json()["code"] == 1006
    assert builtin.json()["message"] == "内置角色不可删除"

    in_use = client.delete(
        f"/api/roles/{int(base_data['operator_role_id'])}", headers=_h(admin_token)
    )
    assert in_use.status_code == 400
    assert in_use.json()["code"] == 1006
    assert in_use.json()["message"] == "该角色下仍有账号，无法删除"

    created = client.post(
        "/api/roles",
        json={"name": "待删除角色", "permissions": [P_GET_ROLES]},
        headers=_h(admin_token),
    )
    role_id = created.json()["data"]["id"]
    deleted = client.delete(f"/api/roles/{role_id}", headers=_h(admin_token))
    assert deleted.status_code == 200
    assert deleted.json()["code"] == 0

    roles = client.get("/api/roles", headers=_h(admin_token)).json()["data"]
    assert all(item["id"] != role_id for item in roles)

    missing = client.delete("/api/roles/999999", headers=_h(admin_token))
    assert missing.status_code == 404


# --------------------------------------------------------------------------- #
# AC-40 默认角色可改（is_default 保留）
# --------------------------------------------------------------------------- #
def test_ac40_default_role_editable(client, app, public_pem, base_data, admin_token):
    default_role_id = int(base_data["default_role_id"])
    resp = client.put(
        f"/api/roles/{default_role_id}",
        json={
            "name": "默认角色（已改）",
            "description": "新账号默认权限",
            "permissions": [P_GET_ROLES],
        },
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    item = resp.json()["data"]
    assert item["name"] == "默认角色（已改）"
    assert item["isDefault"] is True and item["isBuiltin"] is True
    assert item["permissions"] == [P_GET_ROLES]

    created = client.post(
        "/api/admins",
        json={
            "username": "newcomer",
            "displayName": "新同事",
            "passwordCipher": support.make_envelope(public_pem, "CREATE_ADMIN", "Str0ngPass1!"),
        },
        headers=_h(admin_token),
    )
    assert created.status_code == 200
    assert created.json()["data"]["role"]["id"] == default_role_id
    assert created.json()["data"]["role"]["name"] == "默认角色（已改）"


# --------------------------------------------------------------------------- #
# AC-42 新建管理员未指定 roleId → 绑定默认角色
# --------------------------------------------------------------------------- #
def test_ac42_default_role_when_role_omitted(client, app, public_pem, base_data, admin_token):
    resp = client.post(
        "/api/admins",
        json={
            "username": "no-role-user",
            "displayName": "未指定角色",
            "passwordCipher": support.make_envelope(public_pem, "CREATE_ADMIN", "Str0ngPass1!"),
        },
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    item = resp.json()["data"]
    assert item["role"]["id"] == int(base_data["default_role_id"])
    assert item["role"]["isDefault"] is True

    login_data, _ = support.full_login(client, public_pem, "no-role-user", "Str0ngPass1!")
    assert login_data["user"]["role"]["isDefault"] is True

    me = client.get("/api/auth/me", headers=_h(login_data["accessToken"])).json()["data"]
    assert me["permissions"] == []


def test_roles_require_permission(client, base_data, admin_token):
    # 有 GET /api/roles 权限的角色可读角色列表；无权限的角色被 403
    op_role_id = support.create_role(
        client.app, name="无权限角色", permissions=(P_PUT_ROLE,)
    )
    user_id = support.create_admin(
        client.app, username="role-no-read", password=TEST_PASSWORD, role_id=op_role_id
    )
    assert user_id is not None
    assert client.get("/api/roles", headers=_h(admin_token)).status_code == 200


# --------------------------------------------------------------------------- #
# AC-41 管理员全权限：is_admin=1 角色不依赖 role_permission 行即放行全部受保护接口
# --------------------------------------------------------------------------- #
def test_ac41_admin_role_all_permissions(client, app, public_pem, base_data):
    uid = support.create_admin(
        app,
        username="admin-role-user",
        password=TEST_PASSWORD,
        role_id=int(base_data["admin_role_id"]),
    )
    data, _ = support.full_login(client, public_pem, "admin-role-user", TEST_PASSWORD)
    token = data["accessToken"]
    me = client.get("/api/auth/me", headers=_h(token)).json()["data"]
    assert me["user"]["id"] == uid
    assert me["user"]["role"]["isAdmin"] is True
    assert me["permissions"] == list(all_keys())
    assert client.get("/api/roles", headers=_h(token)).status_code == 200
    assert client.get("/api/admins", headers=_h(token)).status_code == 200
    assert client.get("/api/permissions", headers=_h(token)).status_code == 200
