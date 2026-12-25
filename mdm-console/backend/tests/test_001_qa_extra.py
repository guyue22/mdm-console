"""QA 独立验收补充用例：AC-48 缺密文字段、AC-34 禁用账号分支、AC-23 分页越界与检索。

只加断言不改实现；与既有用例同名冲突的 AC 用不同函数名后缀。
"""

from __future__ import annotations

from app.core.exceptions import MSG_SESSION_EXPIRED, MSG_UNAUTHENTICATED
from app.core.security import create_access_token
from tests import support
from tests.conftest import TEST_PASSWORD


def _h(token: str) -> dict[str, str]:
    return support.auth_header(token)


# --------------------------------------------------------------------------- #
# AC-48 后半段：缺少密文字段（4 个密码提交接口）→ 422/1001
# --------------------------------------------------------------------------- #
def test_ac48_missing_cipher_fields_rejected(client, base_data, admin_token):
    cases = [
        ("登录缺 credential", "/api/auth/login", {"username": "admin"}),
        (
            "新增管理员缺 passwordCipher",
            "/api/admins",
            {"username": "qa48user", "displayName": "缺密文"},
        ),
    ]
    for label, path, body in cases:
        resp = client.post(path, json=body, headers=_h(admin_token))
        assert resp.status_code == 422, label
        payload = resp.json()
        assert payload["code"] == 1001, label
        assert payload["data"]["errors"], label

    # 重置密码：空对象
    empty_reset = client.post(
        f"/api/admins/{int(base_data['operator_id'])}/reset-password",
        json={},
        headers=_h(admin_token),
    )
    assert empty_reset.status_code == 422
    assert empty_reset.json()["code"] == 1001

    # 自助改密：只给 currentPasswordCipher，缺 newPasswordCipher
    half = client.put(
        "/api/auth/me/password",
        json={"currentPasswordCipher": "AAAA"},
        headers=_h(admin_token),
    )
    assert half.status_code == 422
    assert half.json()["code"] == 1001
    assert half.json()["data"]["errors"]


# --------------------------------------------------------------------------- #
# AC-34 账号被禁用：旧 token 走「会话失效」，pv 一致仍走「未认证或凭证无效」
# --------------------------------------------------------------------------- #
def test_ac34_disabled_account_rejected_after_disable(client, app, base_data, admin_token):
    uid = support.create_admin(
        app,
        username="qa34user",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
    )
    settings = app.state.settings
    old_token = create_access_token(uid, 0, settings)
    assert client.get("/api/auth/me", headers=_h(old_token)).status_code == 200

    disabled = client.post(f"/api/admins/{uid}/disable", headers=_h(admin_token))
    assert disabled.status_code == 200
    assert support.get_admin(app, uid).auth_version == 1

    # ① 禁用使 auth_version+1 → 旧 token 命中「登录已失效，请重新登录」
    stale = client.get("/api/auth/me", headers=_h(old_token))
    assert stale.status_code == 401
    assert stale.json()["code"] == 1002
    assert stale.json()["message"] == MSG_SESSION_EXPIRED

    # ② 即使 pv 与当前 auth_version 一致，DISABLED 账号仍被拒（AC-34 的禁用量分支）
    pv_matched = create_access_token(uid, support.get_admin(app, uid).auth_version, settings)
    denied = client.get("/api/auth/me", headers=_h(pv_matched))
    assert denied.status_code == 401
    assert denied.json()["code"] == 1002
    assert denied.json()["message"] == MSG_UNAUTHENTICATED


# --------------------------------------------------------------------------- #
# AC-52 用户名不存在：仍执行一次 dummy 校验（防计时枚举）
# --------------------------------------------------------------------------- #
def test_ac52_unknown_username_runs_dummy_verify(
    client, app, public_pem, base_data, monkeypatch, frozen_clock
):
    hasher = app.state.crypto.hasher
    calls: list[str] = []
    original = hasher.dummy_verify

    def spy(password: str) -> None:
        calls.append(password)
        original(password)

    monkeypatch.setattr(hasher, "dummy_verify", spy)

    unknown = support.post_login(client, public_pem, "ghost-user-2", "Whatever1!")
    assert unknown.status_code == 401
    assert calls == ["Whatever1!"], "用户名不存在时必须走一次 dummy 校验"

    calls.clear()
    existing = support.post_login(client, public_pem, "admin", "WrongPass1!")
    assert existing.status_code == 401
    assert calls == [], "用户名存在时不得再走 dummy 校验"

    # 两种失败对外完全同构（状态码 / code / message / 字段集合）
    assert set(unknown.json().keys()) == set(existing.json().keys())
    assert unknown.json()["code"] == existing.json()["code"]
    assert unknown.json()["message"] == existing.json()["message"]


# --------------------------------------------------------------------------- #
# AC-23 列表边界：page 越界、keyword 无命中、注入型关键字不放大结果集
# --------------------------------------------------------------------------- #
def test_ac23_list_admins_paging_and_keyword_edges(client, admin_token):
    base = client.get("/api/admins", headers=_h(admin_token)).json()["data"]
    total = base["total"]
    assert total >= 2

    out = client.get("/api/admins", params={"page": 99, "size": 20}, headers=_h(admin_token))
    assert out.status_code == 200
    out_data = out.json()["data"]
    assert out_data["items"] == []
    assert out_data["total"] == total
    assert out_data["page"] == 99

    miss = client.get(
        "/api/admins", params={"keyword": "zzz-no-such-user"}, headers=_h(admin_token)
    )
    assert miss.status_code == 200
    assert miss.json()["data"]["total"] == 0

    injection = client.get(
        "/api/admins", params={"keyword": "' OR '1'='1"}, headers=_h(admin_token)
    )
    assert injection.status_code == 200
    inj_data = injection.json()["data"]
    assert inj_data["total"] == 0
    assert inj_data["items"] == []
    assert "$argon2" not in injection.text
