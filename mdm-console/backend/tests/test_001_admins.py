"""AC-23~AC-34：管理员管理（列表/新增/改显示名/改绑角色/启停/删除/重置密码/解锁/重置TOTP/未认证）。"""

from __future__ import annotations

import time

from sqlalchemy import select

from app.core.permissions import (
    P_DELETE_ADMIN,
    P_GET_ADMINS,
    P_POST_ADMIN_DISABLE,
    P_POST_ADMIN_RESET_PASSWORD,
    P_POST_ADMINS,
    P_PUT_ADMIN_ROLE,
)
from app.core.security import create_access_token
from app.models import AdminUser
from tests import support
from tests.conftest import ADMIN_PASSWORD, TEST_PASSWORD

ITEM_FIELDS = {
    "id",
    "username",
    "displayName",
    "role",
    "status",
    "isLocked",
    "lockedUntil",
    "totpBound",
    "lastLoginAt",
    "createdAt",
}
ROLE_FIELDS = {"id", "name", "isAdmin", "isDefault"}


def _h(token: str) -> dict[str, str]:
    return support.auth_header(token)


def _create_cipher(public_pem: str, password: str) -> str:
    return support.make_envelope(public_pem, "CREATE_ADMIN", password)


def _reset_cipher(public_pem: str, password: str) -> str:
    return support.make_envelope(public_pem, "RESET_PASSWORD", password)


def _make_user_manager(client, app, public_pem, base_data) -> tuple[str, int]:
    """创建一个「非管理员角色但拥有人事权限」的账号并登录，用于触达「最后一个管理员」保护。"""
    role_id = support.create_role(
        app,
        name="人事管理",
        permissions=(
            P_GET_ADMINS,
            P_POST_ADMINS,
            P_PUT_ADMIN_ROLE,
            P_POST_ADMIN_DISABLE,
            P_DELETE_ADMIN,
            P_POST_ADMIN_RESET_PASSWORD,
        ),
    )
    user_id = support.create_admin(
        app, username="people-mgr", password=TEST_PASSWORD, role_id=role_id
    )
    data, _ = support.full_login(client, public_pem, "people-mgr", TEST_PASSWORD)
    return str(data["accessToken"]), user_id


# --------------------------------------------------------------------------- #
# AC-23 列表：分页 / 关键字 / isLocked / 脱敏
# --------------------------------------------------------------------------- #
def test_ac23_list_admins(client, app, public_pem, base_data, admin_token, frozen_clock):
    support.create_admin(
        app,
        username="alice",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
        display_name="Alice Wang",
    )
    resp = client.get("/api/admins", headers=_h(admin_token))
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert set(data.keys()) == {"items", "total", "page", "size"}
    assert data["total"] >= 3
    assert data["page"] == 1 and data["size"] == 20
    for item in data["items"]:
        assert set(item.keys()) == ITEM_FIELDS
        assert set(item["role"].keys()) == ROLE_FIELDS
    assert "password" not in resp.text.lower().replace("reset-password", "")
    assert "$argon2" not in resp.text

    by_username = client.get("/api/admins", params={"keyword": "alice"}, headers=_h(admin_token))
    assert [item["username"] for item in by_username.json()["data"]["items"]] == ["alice"]

    by_display = client.get("/api/admins", params={"keyword": "Wang"}, headers=_h(admin_token))
    assert [item["username"] for item in by_display.json()["data"]["items"]] == ["alice"]

    paged = client.get("/api/admins", params={"page": 2, "size": 2}, headers=_h(admin_token))
    paged_data = paged.json()["data"]
    assert len(paged_data["items"]) == data["total"] - 2
    assert paged_data["page"] == 2 and paged_data["size"] == 2

    # isLocked：locked_until 在将来 → true（管理员账号手动置锁）
    with app.state.session_factory() as db:
        row = db.get(AdminUser, int(base_data["operator_id"]))
        assert row is not None
        row.locked_until = row.updated_at.replace(year=row.updated_at.year + 1)
        db.commit()
    locked_list = client.get(
        "/api/admins", params={"keyword": "operator"}, headers=_h(admin_token)
    ).json()["data"]["items"]
    assert locked_list[0]["isLocked"] is True
    assert locked_list[0]["lockedUntil"] is not None


# --------------------------------------------------------------------------- #
# AC-23 分页参数校验 → 422/1001
# --------------------------------------------------------------------------- #
def test_ac23_list_admins_pagination_validation(client, base_data, admin_token):
    for params in ({"page": 0}, {"size": 0}, {"size": 101}, {"page": "abc"}):
        resp = client.get("/api/admins", params=params, headers=_h(admin_token))
        assert resp.status_code == 422, params
        assert resp.json()["code"] == 1001
        assert resp.json()["data"]["errors"]


# --------------------------------------------------------------------------- #
# AC-24 新增管理员
# --------------------------------------------------------------------------- #
def test_ac24_create_admin(client, app, public_pem, base_data, admin_token):
    resp = client.post(
        "/api/admins",
        json={
            "username": "new-admin",
            "displayName": "新管理员",
            "passwordCipher": _create_cipher(public_pem, "Str0ngPass1!"),
            "roleId": int(base_data["default_role_id"]),
        },
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    item = resp.json()["data"]
    assert set(item.keys()) == ITEM_FIELDS
    assert item["username"] == "new-admin"
    assert item["status"] == "ACTIVE"
    assert item["role"]["name"] == "默认角色"
    assert item["totpBound"] is False
    assert item["createdAt"].endswith("Z")

    with app.state.session_factory() as db:
        row = db.scalar(select(AdminUser).where(AdminUser.username == "new-admin"))
        assert row is not None
        assert row.password_hash.startswith("$argon2id$")
        assert "Str0ngPass1!" not in row.password_hash

    # 用户名重复 → 409
    dup = client.post(
        "/api/admins",
        json={
            "username": "new-admin",
            "displayName": "重复账号",
            "passwordCipher": _create_cipher(public_pem, "Str0ngPass1!"),
        },
        headers=_h(admin_token),
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == 1005
    assert dup.json()["message"] == "用户名已存在"
    assert support.load_audits(app, "ADMIN_CREATE")[-1].result == "FAIL"

    # 用户名格式非法 → 422
    bad_name = client.post(
        "/api/admins",
        json={
            "username": "ab",
            "displayName": "太短",
            "passwordCipher": _create_cipher(public_pem, "Str0ngPass1!"),
        },
        headers=_h(admin_token),
    )
    assert bad_name.status_code == 422
    assert bad_name.json()["code"] == 1001

    # 角色不存在 → 404
    bad_role = client.post(
        "/api/admins",
        json={
            "username": "role-missing",
            "displayName": "角色不存在",
            "passwordCipher": _create_cipher(public_pem, "Str0ngPass1!"),
            "roleId": 999_999,
        },
        headers=_h(admin_token),
    )
    assert bad_role.status_code == 404
    assert bad_role.json()["code"] == 1004

    # 口令规则不通过 → 422
    weak = client.post(
        "/api/admins",
        json={
            "username": "weak-pwd-user",
            "displayName": "弱口令",
            "passwordCipher": _create_cipher(public_pem, "short1"),
        },
        headers=_h(admin_token),
    )
    assert weak.status_code == 422
    assert weak.json()["code"] == 1001


# --------------------------------------------------------------------------- #
# AC-25 修改显示名
# --------------------------------------------------------------------------- #
def test_ac25_update_admin_display_name(client, app, base_data, admin_token):
    operator_id = int(base_data["operator_id"])
    resp = client.put(
        f"/api/admins/{operator_id}",
        json={"displayName": "值班操作员"},
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["displayName"] == "值班操作员"
    assert support.get_admin(app, operator_id).display_name == "值班操作员"

    missing = client.put(
        "/api/admins/999999", json={"displayName": "不存在"}, headers=_h(admin_token)
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == 1004

    blank = client.put(
        f"/api/admins/{operator_id}", json={"displayName": ""}, headers=_h(admin_token)
    )
    assert blank.status_code == 422


# --------------------------------------------------------------------------- #
# AC-26 改绑角色：成功 / 即时生效 / 不可改自己 / 最后一个管理员保护
# --------------------------------------------------------------------------- #
def test_ac26_change_admin_role(client, app, public_pem, base_data, admin_token):
    operator_id = int(base_data["operator_id"])
    resp = client.put(
        f"/api/admins/{operator_id}/role",
        json={"roleId": int(base_data["admin_role_id"])},
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["role"]["name"] == "管理员"
    assert resp.json()["data"]["role"]["isAdmin"] is True
    assert support.get_admin(app, operator_id).auth_version == 0  # 改绑不吊销 token

    # 改回默认角色 → 权限即时失效（原 token 仍可用，但权限已被收走）
    op_login, _ = support.full_login(
        client, public_pem, "operator", TEST_PASSWORD, offset=1
    )
    op_token = op_login["accessToken"]
    assert client.get("/api/roles", headers=_h(op_token)).status_code == 200

    back = client.put(
        f"/api/admins/{operator_id}/role",
        json={"roleId": int(base_data["default_role_id"])},
        headers=_h(admin_token),
    )
    assert back.status_code == 200
    denied = client.get("/api/roles", headers=_h(op_token))
    assert denied.status_code == 403
    assert denied.json()["code"] == 1003

    # 不可改自己
    self_resp = client.put(
        f"/api/admins/{int(base_data['admin_id'])}/role",
        json={"roleId": int(base_data["default_role_id"])},
        headers=_h(admin_token),
    )
    assert self_resp.status_code == 400
    assert self_resp.json()["code"] == 1006

    # 角色不存在
    missing = client.put(
        f"/api/admins/{operator_id}/role", json={"roleId": 999_999}, headers=_h(admin_token)
    )
    assert missing.status_code == 404

    # 最后一个管理员角色账号不可被改绑（由非管理员角色的人事账号发起）
    mgr_token, _mgr_id = _make_user_manager(client, app, public_pem, base_data)
    last = client.put(
        f"/api/admins/{int(base_data['admin_id'])}/role",
        json={"roleId": int(base_data["default_role_id"])},
        headers=_h(mgr_token),
    )
    assert last.status_code == 400
    assert last.json()["code"] == 1006
    assert last.json()["message"] == "系统必须保留至少一个可用的管理员角色账号"


# --------------------------------------------------------------------------- #
# AC-28 启用（幂等）
# --------------------------------------------------------------------------- #
def test_ac28_enable_admin_idempotent(client, app, base_data, admin_token):
    operator_id = int(base_data["operator_id"])
    assert (
        client.post(
            f"/api/admins/{operator_id}/disable", headers=_h(admin_token)
        ).status_code
        == 200
    )
    first = client.post(f"/api/admins/{operator_id}/enable", headers=_h(admin_token))
    assert first.status_code == 200
    assert first.json()["data"]["status"] == "ACTIVE"
    second = client.post(f"/api/admins/{operator_id}/enable", headers=_h(admin_token))
    assert second.status_code == 200
    assert second.json()["data"]["status"] == "ACTIVE"
    assert support.get_admin(app, operator_id).status == "ACTIVE"
    assert len(support.load_audits(app, "ADMIN_ENABLE")) == 2

    missing = client.post("/api/admins/999999/enable", headers=_h(admin_token))
    assert missing.status_code == 404


# --------------------------------------------------------------------------- #
# AC-27 禁用：auth_version+1 / 旧 token 失效 / 不可禁自己 / 最后一个管理员
# --------------------------------------------------------------------------- #
def test_ac27_disable_admin(client, app, public_pem, base_data, admin_token):
    op_login, _ = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    op_token = op_login["accessToken"]
    operator_id = int(base_data["operator_id"])

    resp = client.post(f"/api/admins/{operator_id}/disable", headers=_h(admin_token))
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "DISABLED"
    assert support.get_admin(app, operator_id).auth_version == 1

    stale = client.get("/api/auth/me", headers=_h(op_token))
    assert stale.status_code == 401
    assert stale.json()["code"] == 1002

    self_disable = client.post(
        f"/api/admins/{int(base_data['admin_id'])}/disable", headers=_h(admin_token)
    )
    assert self_disable.status_code == 400
    assert self_disable.json()["code"] == 1006

    mgr_token, _ = _make_user_manager(client, app, public_pem, base_data)
    last_admin = client.post(
        f"/api/admins/{int(base_data['admin_id'])}/disable", headers=_h(mgr_token)
    )
    assert last_admin.status_code == 400
    assert last_admin.json()["message"] == "系统必须保留至少一个可用的管理员角色账号"
    assert support.load_audits(app, "ADMIN_DISABLE")[-1].result == "FAIL"


# --------------------------------------------------------------------------- #
# AC-30 重置密码（含解锁 / 不改 TOTP / auth_version+1）
# --------------------------------------------------------------------------- #
def test_ac30_reset_password(client, app, public_pem, base_data, admin_token, frozen_clock):
    operator_id = int(base_data["operator_id"])
    support.bind_totp(app, admin_id=operator_id, secret="JBSWY3DPEHPK3PXP")
    before = support.get_admin(app, operator_id)

    # 先制造锁定 + 失败计数
    for _ in range(5):
        support.post_login(client, public_pem, "operator", "WrongPass1!")
    locked = support.get_admin(app, operator_id)
    assert locked.locked_until is not None and locked.failed_login_count == 5

    resp = client.post(
        f"/api/admins/{operator_id}/reset-password",
        json={"newPasswordCipher": _reset_cipher(public_pem, "ResetPassw0rd1")},
        headers=_h(admin_token),
    )
    assert resp.status_code == 200
    after = support.get_admin(app, operator_id)
    assert after.password_hash != before.password_hash
    assert after.password_hash.startswith("$argon2id$")
    assert after.auth_version == before.auth_version + 1
    assert after.locked_until is None
    assert after.failed_login_count == 0
    assert after.totp_secret == before.totp_secret
    assert after.totp_bound_at == before.totp_bound_at

    # 新密码可登录、旧密码失效
    assert support.post_login(client, public_pem, "operator", TEST_PASSWORD).status_code == 401
    assert support.post_login(client, public_pem, "operator", "ResetPassw0rd1").status_code == 200

    # 规则不通过 → 422；purpose 不符 → 1007
    weak = client.post(
        f"/api/admins/{operator_id}/reset-password",
        json={"newPasswordCipher": _reset_cipher(public_pem, "short1")},
        headers=_h(admin_token),
    )
    assert weak.status_code == 422
    assert weak.json()["code"] == 1001

    wrong_purpose = client.post(
        f"/api/admins/{operator_id}/reset-password",
        json={"newPasswordCipher": _create_cipher(public_pem, "ResetPassw0rd1")},
        headers=_h(admin_token),
    )
    assert wrong_purpose.status_code == 400
    assert wrong_purpose.json()["code"] == 1007

    assert support.load_audits(app, "ADMIN_RESET_PASSWORD")[-1].result == "SUCCESS"


# --------------------------------------------------------------------------- #
# AC-31 解锁（幂等）
# --------------------------------------------------------------------------- #
def test_ac31_unlock_admin(client, app, public_pem, base_data, admin_token):
    operator_id = int(base_data["operator_id"])
    for _ in range(5):
        support.post_login(client, public_pem, "operator", "WrongPass1!")
    assert support.get_admin(app, operator_id).locked_until is not None

    resp = client.post(f"/api/admins/{operator_id}/unlock", headers=_h(admin_token))
    assert resp.status_code == 200
    item = resp.json()["data"]
    assert item["isLocked"] is False
    assert item["lockedUntil"] is None
    row = support.get_admin(app, operator_id)
    assert row.failed_login_count == 0 and row.locked_until is None

    again = client.post(f"/api/admins/{operator_id}/unlock", headers=_h(admin_token))
    assert again.status_code == 200
    assert support.post_login(client, public_pem, "operator", TEST_PASSWORD).status_code == 200
    assert len(support.load_audits(app, "ADMIN_UNLOCK")) == 2


# --------------------------------------------------------------------------- #
# AC-32 重置 TOTP → 下次登录回到 TOTP_SETUP
# --------------------------------------------------------------------------- #
def test_ac32_reset_totp(client, app, public_pem, base_data, admin_token):
    admin_id = int(base_data["admin_id"])
    assert support.get_admin(app, admin_id).totp_bound_at is not None

    resp = client.post(f"/api/admins/{admin_id}/reset-totp", headers=_h(admin_token))
    assert resp.status_code == 200
    assert resp.json()["data"]["totpBound"] is False
    row = support.get_admin(app, admin_id)
    assert row.totp_secret is None and row.totp_bound_at is None and row.last_totp_step is None

    login_resp = support.post_login(client, public_pem, "admin", ADMIN_PASSWORD)
    assert login_resp.status_code == 200
    data = login_resp.json()["data"]
    assert data["step"] == "TOTP_SETUP"
    assert data["secret"]
    assert support.load_audits(app, "ADMIN_RESET_TOTP")[-1].result == "SUCCESS"


# --------------------------------------------------------------------------- #
# AC-29 删除：成功 / 不可删自己 / 最后一个管理员 / 可重建同名 / 审计保留 actor
# --------------------------------------------------------------------------- #
def test_ac29_delete_admin(client, app, public_pem, base_data, admin_token):
    operator_id = int(base_data["operator_id"])
    resp = client.delete(f"/api/admins/{operator_id}", headers=_h(admin_token))
    assert resp.status_code == 200
    assert resp.json()["code"] == 0
    with app.state.session_factory() as db:
        assert db.get(AdminUser, operator_id) is None

    deleted_audit = support.load_audits(app, "ADMIN_DELETE")[-1]
    assert deleted_audit.result == "SUCCESS"
    assert deleted_audit.actor_username == "admin"
    assert deleted_audit.target_id == str(operator_id)
    assert "operator" in (deleted_audit.detail or "")

    # 同名可重建
    rebuilt = client.post(
        "/api/admins",
        json={
            "username": "operator",
            "displayName": "重建操作员",
            "passwordCipher": _create_cipher(public_pem, "Str0ngPass1!"),
        },
        headers=_h(admin_token),
    )
    assert rebuilt.status_code == 200

    self_delete = client.delete(
        f"/api/admins/{int(base_data['admin_id'])}", headers=_h(admin_token)
    )
    assert self_delete.status_code == 400
    assert self_delete.json()["code"] == 1006

    mgr_token, _ = _make_user_manager(client, app, public_pem, base_data)
    last_admin = client.delete(f"/api/admins/{int(base_data['admin_id'])}", headers=_h(mgr_token))
    assert last_admin.status_code == 400
    assert last_admin.json()["message"] == "系统必须保留至少一个可用的管理员角色账号"


# --------------------------------------------------------------------------- #
# AC-34 未认证 / 失效 / 无权限
# --------------------------------------------------------------------------- #
def test_ac34_unauthorized_cases(client, app, public_pem, base_data, admin_token):
    # 无凭证
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == "未认证或凭证无效"

    # 乱码 token
    garbled = client.get("/api/auth/me", headers=_h("not-a-jwt"))
    assert garbled.status_code == 401
    assert garbled.json()["message"] == "未认证或凭证无效"

    # 过期 token
    settings = app.state.settings
    expired = create_access_token(
        int(base_data["admin_id"]),
        0,
        settings,
        now_s=int(time.time()) - 10_000,
        expires_in=60,
    )
    expired_resp = client.get("/api/auth/me", headers=_h(expired))
    assert expired_resp.status_code == 401
    assert expired_resp.json()["message"] == "登录已失效，请重新登录"

    # auth_version 失配（模拟改密后旧 token）
    stale_version = create_access_token(int(base_data["admin_id"]), 99, settings)
    stale_resp = client.get("/api/auth/me", headers=_h(stale_version))
    assert stale_resp.status_code == 401
    assert stale_resp.json()["message"] == "登录已失效，请重新登录"

    # 无权限（operator 缺 GET /api/admins）→ 403/1003 + 审计 ACCESS_DENIED
    op_login, _ = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    denied = client.get("/api/admins", headers=_h(op_login["accessToken"]))
    assert denied.status_code == 403
    assert denied.json()["code"] == 1003
    assert denied.json()["message"] == "无权限"
    audits = support.load_audits(app, "ACCESS_DENIED")
    assert audits
    detail = audits[-1].detail or ""
    assert "operator" in detail and "操作员" in detail
    assert "GET" in detail and "/api/admins" in detail
    assert audits[-1].target_id == P_GET_ADMINS


# --------------------------------------------------------------------------- #
# AC-33 越权访问：403/1003「无权限」+ ACCESS_DENIED 审计（actor / 角色名 / method / path）
# --------------------------------------------------------------------------- #
def test_ac33_access_denied_audit(client, app, public_pem, base_data):
    op_login, _ = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    denied = client.get("/api/admins", headers=_h(op_login["accessToken"]))
    assert denied.status_code == 403
    assert denied.json()["code"] == 1003
    assert denied.json()["message"] == "无权限"

    audits = support.load_audits(app, "ACCESS_DENIED")
    assert audits
    row = audits[-1]
    assert row.result == "FAIL"
    assert row.actor_username == "operator"
    assert "operator" in (row.detail or "") and "操作员" in (row.detail or "")
    assert "GET" in (row.detail or "") and "/api/admins" in (row.detail or "")
    assert row.target_id == P_GET_ADMINS
