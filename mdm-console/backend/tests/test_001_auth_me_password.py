"""AC-18~AC-22、AC-50：/api/auth/me 与自助改密（双信封、规则、失效旧 token）。"""

from __future__ import annotations

from sqlalchemy import select

from app.core.exceptions import (
    MSG_CURRENT_PASSWORD_WRONG,
    MSG_PWD_CHARSET,
    MSG_PWD_EQUALS_USERNAME,
    MSG_PWD_LENGTH,
    MSG_PWD_SAME_AS_OLD,
)
from app.core.permissions import P_GET_ROLES, all_keys
from app.models import AuditLog
from tests import support
from tests.conftest import ADMIN_PASSWORD, TEST_PASSWORD


def _change(client, token, public_pem, current, new, *, current_purpose="CHANGE_PASSWORD",
            new_purpose="CHANGE_PASSWORD", nonce=None):
    current_cipher = support.make_envelope(
        public_pem, current_purpose, current, nonce=nonce if nonce else None
    )
    new_cipher = support.make_envelope(public_pem, new_purpose, new, nonce=nonce if nonce else None)
    return client.put(
        "/api/auth/me/password",
        json={"currentPasswordCipher": current_cipher, "newPasswordCipher": new_cipher},
        headers=support.auth_header(token),
    )


# --------------------------------------------------------------------------- #
# AC-18 当前密码不正确 → 400/1006
# --------------------------------------------------------------------------- #
def test_ac18_change_password_wrong_current(client, public_pem, base_data, admin_token):
    resp = _change(client, admin_token, public_pem, "WrongOld1!", "NewPassw0rd1")
    assert resp.status_code == 400
    assert resp.json()["code"] == 1006
    assert resp.json()["message"] == MSG_CURRENT_PASSWORD_WRONG


# --------------------------------------------------------------------------- #
# AC-19 新密码规则（长度 / 字符组成 / 与用户名相同 / 与旧密码相同）→ 422/1001
# --------------------------------------------------------------------------- #
def test_ac19_change_password_rule_violations(client, app, public_pem, base_data, admin_token):
    cases = [
        ("Ab1", MSG_PWD_LENGTH),
        ("short1", MSG_PWD_LENGTH),
        ("onlyletters", MSG_PWD_CHARSET),
        ("1234567890", MSG_PWD_CHARSET),
        (ADMIN_PASSWORD, MSG_PWD_SAME_AS_OLD),  # 与旧密码相同
        ("A" * 65 + "1", MSG_PWD_LENGTH),  # 超过 64 位
    ]
    for new_password, expected_message in cases:
        resp = _change(client, admin_token, public_pem, ADMIN_PASSWORD, new_password)
        assert resp.status_code == 422, new_password
        body = resp.json()
        assert body["code"] == 1001
        messages = [item["message"] for item in body["data"]["errors"]]
        assert expected_message in messages, (new_password, messages)
        assert new_password not in resp.text

    # 与用户名相同（忽略大小写）
    user_id = support.create_admin(
        app,
        username="zoe8user1",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
    )
    token, _ = support.full_login(client, public_pem, "zoe8user1", TEST_PASSWORD)
    resp = _change(client, token["accessToken"], public_pem, TEST_PASSWORD, "ZOE8USER1")
    assert resp.status_code == 422
    messages = [item["message"] for item in resp.json()["data"]["errors"]]
    assert MSG_PWD_EQUALS_USERNAME in messages
    assert user_id is not None


# --------------------------------------------------------------------------- #
# AC-20 改密成功：哈希更新 + auth_version+1 + 旧 token 失效 + 审计
# --------------------------------------------------------------------------- #
def test_ac20_change_password_success(client, app, public_pem, base_data, admin_token):
    before = support.get_admin(app, int(base_data["admin_id"]))
    old_hash = before.password_hash
    assert before.auth_version == 0

    resp = _change(client, admin_token, public_pem, ADMIN_PASSWORD, "NewPassw0rd1")
    assert resp.status_code == 200
    assert resp.json()["data"]["changed"] is True

    after = support.get_admin(app, int(base_data["admin_id"]))
    assert after.password_hash != old_hash
    assert after.password_hash.startswith("$argon2id$")
    assert after.auth_version == 1

    stale = client.get("/api/auth/me", headers=support.auth_header(admin_token))
    assert stale.status_code == 401
    assert stale.json()["message"] == "登录已失效，请重新登录"

    assert support.post_login(client, public_pem, "admin", ADMIN_PASSWORD).status_code == 401
    ok_login = support.post_login(client, public_pem, "admin", "NewPassw0rd1")
    assert ok_login.status_code == 200
    assert ok_login.json()["data"]["step"] == "TOTP_REQUIRED"

    audits = support.load_audits(app, "AUTH_PASSWORD_CHANGE")
    assert len(audits) == 1
    assert audits[0].actor_username == "admin"
    with app.state.session_factory() as db:
        rows = db.scalars(select(AuditLog)).all()
        for row in rows:
            blob = f"{row.detail or ''}"
            assert ADMIN_PASSWORD not in blob
            assert "NewPassw0rd1" not in blob


# --------------------------------------------------------------------------- #
# AC-21 /me 响应形状：无敏感字段
# --------------------------------------------------------------------------- #
def test_ac21_me_shape_no_secret(client, base_data, admin_token):
    resp = client.get("/api/auth/me", headers=support.auth_header(admin_token))
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert set(data.keys()) == {"user", "permissions"}
    assert set(data["user"].keys()) == {
        "id",
        "username",
        "displayName",
        "role",
        "totpBound",
        "lastLoginAt",
    }
    assert set(data["user"]["role"].keys()) == {"id", "name", "isAdmin", "isDefault"}
    lowered = resp.text.lower()
    for forbidden in (
        "password_hash",
        "passwordhash",
        "totpsecret",
        "totp_secret",
        "authversion",
        "auth_version",
        "$argon2",
    ):
        assert forbidden not in lowered


# --------------------------------------------------------------------------- #
# AC-22 /me 的 permissions：管理员角色全部 15 项；普通角色仅其权限
# --------------------------------------------------------------------------- #
def test_ac22_me_permissions(client, public_pem, base_data, admin_token):
    admin_me = client.get("/api/auth/me", headers=support.auth_header(admin_token)).json()["data"]
    assert admin_me["permissions"] == list(all_keys())
    assert len(admin_me["permissions"]) == 37  # 004：25 → 37（策略管理 12 项）
    assert admin_me["user"]["role"]["isAdmin"] is True

    operator_data, _ = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    operator_me = client.get(
        "/api/auth/me", headers=support.auth_header(operator_data["accessToken"])
    ).json()["data"]
    assert operator_me["permissions"] == [P_GET_ROLES]
    assert operator_me["user"]["role"]["isAdmin"] is False


# --------------------------------------------------------------------------- #
# AC-50 改密两个信封必须都是 CHANGE_PASSWORD 且各自独立 nonce
# --------------------------------------------------------------------------- #
def test_ac50_change_password_envelope_purpose_and_nonce(
    client, public_pem, base_data, admin_token
):
    resp = _change(
        client, admin_token, public_pem, ADMIN_PASSWORD, "NewPassw0rd1", current_purpose="LOGIN"
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1007

    resp = _change(
        client,
        admin_token,
        public_pem,
        ADMIN_PASSWORD,
        "NewPassw0rd1",
        new_purpose="RESET_PASSWORD",
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1007

    shared_nonce = "same-nonce-for-both-1"
    resp = _change(
        client, admin_token, public_pem, ADMIN_PASSWORD, "NewPassw0rd1", nonce=shared_nonce
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1007
