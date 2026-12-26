"""AC-08、AC-11~AC-17：mfa/verify 的 TOTP 校验、一次性与作用域。"""

from __future__ import annotations

import time

from app.core.exceptions import MSG_UNAUTHENTICATED
from app.core.security import SCOPE_MFA_VERIFY, create_mfa_token
from tests import support
from tests.conftest import TEST_PASSWORD

MFA_INVALID_MSG = "验证已失效，请重新登录"
TOTP_FAILED_MSG = "验证码错误或已过期"


def _start(client, public_pem, username, password):
    resp = support.post_login(client, public_pem, username, password)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


# --------------------------------------------------------------------------- #
# AC-08 验证通过 → 令牌 + 用户信息 + 审计 + last_login_at
# --------------------------------------------------------------------------- #
def test_ac08_mfa_verify_success(client, app, public_pem, base_data, frozen_clock):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    secret = start["secret"]
    resp = support.post_mfa(client, start["mfaToken"], support.totp_code(secret))
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tokenType"] == "Bearer"
    assert data["expiresIn"] == 28800
    assert len(data["accessToken"]) > 20
    user = data["user"]
    assert user["username"] == "operator"
    assert user["displayName"] == "operator"
    assert user["totpBound"] is True
    assert user["role"]["name"] == "操作员"
    assert user["role"]["isAdmin"] is False
    assert set(user.keys()) == {
        "id",
        "username",
        "displayName",
        "role",
        "totpBound",
        "lastLoginAt",
    }
    assert "password" not in resp.text.lower()

    admin = support.get_admin(app, int(base_data["operator_id"]))
    assert admin.last_login_at is not None
    audits = support.load_audits(app, "AUTH_LOGIN_SUCCESS")
    assert len(audits) == 1
    assert audits[0].actor_username == "operator"
    assert audits[0].result == "SUCCESS"


# --------------------------------------------------------------------------- #
# AC-11 SETUP 校验通过 → 绑定时间 + 步长 + 审计
# --------------------------------------------------------------------------- #
def test_ac11_mfa_setup_binds_totp(client, app, public_pem, base_data, frozen_clock):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    assert start["step"] == "TOTP_SETUP"
    secret = start["secret"]
    step = support.totp_step()
    resp = support.post_mfa(client, start["mfaToken"], support.totp_code(secret))
    assert resp.status_code == 200

    admin = support.get_admin(app, int(base_data["operator_id"]))
    assert admin.totp_bound_at is not None
    assert admin.last_totp_step == step
    enrolled = support.load_audits(app, "AUTH_TOTP_ENROLLED")
    assert len(enrolled) == 1
    assert enrolled[0].actor_username == "operator"
    assert f"step={step}" in (enrolled[0].detail or "")


# --------------------------------------------------------------------------- #
# AC-12 TOTP_SETUP 错误码 → 401/1002「验证码错误或已过期」+ AUTH_TOTP_FAILED 审计
# P2-4 口径：code 非 6 位数字归请求校验 → 422/1001，不按验证码错误处理
# --------------------------------------------------------------------------- #
def test_ac12_mfa_setup_wrong_code(client, app, public_pem, base_data, frozen_clock):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    good = support.totp_code(start["secret"])
    wrong = "000000" if good != "000000" else "111111"

    resp = support.post_mfa(client, start["mfaToken"], wrong)
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == TOTP_FAILED_MSG
    assert support.get_admin(app, int(base_data["operator_id"])).totp_bound_at is None
    audits = support.load_audits(app, "AUTH_TOTP_FAILED")
    assert len(audits) == 1 and audits[0].result == "FAIL"

    # P2-4 锁定口径：非 6 位数字属请求校验（422/1001），不是验证码错误（401/1002）
    bad_format = client.post(
        "/api/auth/mfa/verify", json={"mfaToken": start["mfaToken"], "code": "12345"}
    )
    assert bad_format.status_code == 422
    assert bad_format.json()["code"] == 1001
    assert bad_format.json()["message"] == "参数校验失败"


# --------------------------------------------------------------------------- #
# AC-13 mfaToken 过期（>5 分钟）→ 401/1002 验证已失效
# --------------------------------------------------------------------------- #
def test_ac13_mfa_token_expired(client, public_pem, base_data, frozen_clock):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    secret = start["secret"]
    settings = client.app.state.settings
    expired = create_mfa_token(
        int(base_data["operator_id"]),
        0,
        "mfa_setup",
        settings,
        now_s=int(time.time()) - 400,
        expires_in=300,
    )
    resp = support.post_mfa(client, expired, support.totp_code(secret))
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == MFA_INVALID_MSG


# --------------------------------------------------------------------------- #
# AC-14 mfaToken 一次性：成功后重复使用 → 401/1002
# --------------------------------------------------------------------------- #
def test_ac14_mfa_token_single_use(client, public_pem, base_data, frozen_clock):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    secret = start["secret"]
    first = support.post_mfa(client, start["mfaToken"], support.totp_code(secret))
    assert first.status_code == 200

    frozen_clock["ms"] += 30_000
    replay = support.post_mfa(client, start["mfaToken"], support.totp_code(secret))
    assert replay.status_code == 401
    assert replay.json()["code"] == 1002
    assert replay.json()["message"] == MFA_INVALID_MSG


# --------------------------------------------------------------------------- #
# AC-15 同一 mfaToken 连续 5 次错误 → 作废（第 6 次提示「验证已失效」）
# --------------------------------------------------------------------------- #
def test_ac15_mfa_token_burned_after_five_wrong_codes(
    client, app, public_pem, base_data, frozen_clock
):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    secret = start["secret"]
    good = support.totp_code(secret)
    wrong = "000000" if good != "000000" else "111111"

    resp = None
    for _ in range(5):
        resp = support.post_mfa(client, start["mfaToken"], wrong)
        assert resp.status_code == 401
        assert resp.json()["message"] == TOTP_FAILED_MSG

    after = support.post_mfa(client, start["mfaToken"], good)
    assert after.status_code == 401
    assert after.json()["code"] == 1002
    assert after.json()["message"] == MFA_INVALID_MSG

    audits = support.load_audits(app, "AUTH_TOTP_FAILED")
    assert len(audits) == 5
    assert all(item.actor_type == "ANONYMOUS" for item in audits)


# --------------------------------------------------------------------------- #
# AC-16 同一步长验证码重放被拒（last_totp_step 守卫）
# --------------------------------------------------------------------------- #
def test_ac16_totp_step_replay_rejected(client, public_pem, base_data, frozen_clock):
    first, secret = support.full_login(client, public_pem, "operator", TEST_PASSWORD)

    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    same_code = support.totp_code(secret)
    replay = support.post_mfa(client, start["mfaToken"], same_code)
    assert replay.status_code == 401
    assert replay.json()["message"] == TOTP_FAILED_MSG

    next_code = support.totp_code(secret, offset=1)
    fresh = support.post_mfa(client, start["mfaToken"], next_code)
    assert fresh.status_code == 200
    assert fresh.json()["data"]["user"]["username"] == "operator"
    assert first["user"]["username"] == "operator"


# --------------------------------------------------------------------------- #
# AC-17 scope 校验：access token 不能当 mfaToken；mfaToken 不能当 access token
# --------------------------------------------------------------------------- #
def test_ac17_scope_separation(client, app, public_pem, base_data, admin_token, frozen_clock):
    start = _start(client, public_pem, "operator", TEST_PASSWORD)
    resp = support.post_mfa(client, admin_token, "123456")
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == MFA_INVALID_MSG

    me = client.get("/api/auth/me", headers=support.auth_header(start["mfaToken"]))
    assert me.status_code == 401
    assert me.json()["code"] == 1002
    assert me.json()["message"] == MSG_UNAUTHENTICATED

    settings = app.state.settings
    wrong_scope = create_mfa_token(
        int(base_data["operator_id"]), 0, SCOPE_MFA_VERIFY, settings
    )
    me2 = client.get("/api/auth/me", headers=support.auth_header(wrong_scope))
    assert me2.status_code == 401
