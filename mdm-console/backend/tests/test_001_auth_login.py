"""AC-01~AC-07、AC-09、AC-10、AC-45~AC-49（登录路径）。"""

from __future__ import annotations

import base64
from datetime import timedelta

import pytest

from app.models.enums import AdminStatus
from tests import support
from tests.conftest import ADMIN_PASSWORD, TEST_PASSWORD

LOGIN_FAILED_MSG = "用户名或密码错误"


def _login(client, public_pem, username, password, **kwargs):
    return support.post_login(client, public_pem, username, password, **kwargs)


# --------------------------------------------------------------------------- #
# AC-01 已绑定账号：密码正确 → TOTP_REQUIRED
# --------------------------------------------------------------------------- #
def test_ac01_login_totp_required(client, public_pem, base_data, frozen_clock):
    resp = _login(client, public_pem, "admin", ADMIN_PASSWORD)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["step"] == "TOTP_REQUIRED"
    assert data["expiresIn"] == 300
    assert data["mfaToken"]
    assert "secret" not in data and "otpauthUri" not in data
    assert "accessToken" not in data


# --------------------------------------------------------------------------- #
# AC-02 密码错误：统一文案 + 计数 +1 + 审计
# --------------------------------------------------------------------------- #
def test_ac02_login_wrong_password(client, app, public_pem, base_data, frozen_clock):
    resp = _login(client, public_pem, "admin", "WrongPass1!")
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == LOGIN_FAILED_MSG

    admin = support.get_admin(app, int(base_data["admin_id"]))
    assert admin.failed_login_count == 1
    assert admin.locked_until is None

    audits = support.load_audits(app, "AUTH_LOGIN_FAILED")
    assert len(audits) == 1
    assert audits[0].actor_username == "admin"
    assert "BAD_CREDENTIALS" in (audits[0].detail or "")
    assert audits[0].result == "FAIL"


# --------------------------------------------------------------------------- #
# AC-03 用户名不存在：同文案、不泄露存在性
# --------------------------------------------------------------------------- #
def test_ac03_login_unknown_username(client, app, public_pem, base_data, frozen_clock):
    resp = _login(client, public_pem, "ghost-user", "Whatever1!")
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == LOGIN_FAILED_MSG

    audits = support.load_audits(app, "AUTH_LOGIN_FAILED")
    assert len(audits) == 1
    assert audits[0].actor_type == "ANONYMOUS"
    assert audits[0].actor_id is None
    assert audits[0].actor_username == "ghost-user"


# --------------------------------------------------------------------------- #
# AC-04 连续 5 次失败 → 锁定 15 分钟
# --------------------------------------------------------------------------- #
def test_ac04_login_lockout_after_five_failures(client, app, public_pem, base_data, frozen_clock):
    for _ in range(4):
        assert _login(client, public_pem, "admin", "WrongPass1!").status_code == 401
    admin = support.get_admin(app, int(base_data["admin_id"]))
    assert admin.failed_login_count == 4
    assert admin.locked_until is None

    assert _login(client, public_pem, "admin", "WrongPass1!").status_code == 401
    admin = support.get_admin(app, int(base_data["admin_id"]))
    assert admin.failed_login_count == 5
    assert admin.locked_until is not None
    expected = admin.updated_at + timedelta(minutes=15)
    assert abs((admin.locked_until - expected).total_seconds()) < 1

    locked_audits = support.load_audits(app, "AUTH_LOGIN_LOCKED")
    assert len(locked_audits) == 1
    assert "lockedMinutes=15" in (locked_audits[0].detail or "")


# --------------------------------------------------------------------------- #
# AC-05 锁定期内即使密码正确：同文案 + 不累加/不延锁
# --------------------------------------------------------------------------- #
def test_ac05_login_locked_ignores_correct_password(
    client, app, public_pem, base_data, frozen_clock
):
    for _ in range(5):
        _login(client, public_pem, "admin", "WrongPass1!")
    locked_before = support.get_admin(app, int(base_data["admin_id"])).locked_until
    assert locked_before is not None

    frozen_clock["ms"] += 60_000  # 锁定期内过 1 分钟
    resp = _login(client, public_pem, "admin", ADMIN_PASSWORD)
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == LOGIN_FAILED_MSG

    admin = support.get_admin(app, int(base_data["admin_id"]))
    assert admin.failed_login_count == 5
    assert admin.locked_until == locked_before
    assert len(support.load_audits(app, "AUTH_LOGIN_LOCKED")) == 1
    assert "ACCOUNT_LOCKED" in (support.load_audits(app, "AUTH_LOGIN_FAILED")[-1].detail or "")


# --------------------------------------------------------------------------- #
# AC-06 锁定到期自动解除：计数清零后正常登录
# --------------------------------------------------------------------------- #
def test_ac06_login_lock_expires_and_resets_counter(
    client, app, public_pem, base_data, frozen_clock
):
    for _ in range(5):
        _login(client, public_pem, "admin", "WrongPass1!")
    frozen_clock["ms"] += 16 * 60 * 1000

    resp = _login(client, public_pem, "admin", ADMIN_PASSWORD)
    assert resp.status_code == 200
    assert resp.json()["data"]["step"] == "TOTP_REQUIRED"
    admin = support.get_admin(app, int(base_data["admin_id"]))
    assert admin.failed_login_count == 0
    assert admin.locked_until is None


# --------------------------------------------------------------------------- #
# AC-07 禁用账号：明确文案 + 审计
# --------------------------------------------------------------------------- #
def test_ac07_login_disabled_account(client, app, public_pem, base_data, frozen_clock):
    disabled_id = support.create_admin(
        app,
        username="disabled-user",
        password=TEST_PASSWORD,
        role_id=int(base_data["default_role_id"]),
        status=AdminStatus.DISABLED,
    )
    resp = _login(client, public_pem, "disabled-user", TEST_PASSWORD)
    assert resp.status_code == 401
    assert resp.json()["code"] == 1002
    assert resp.json()["message"] == "账号已被禁用"

    audits = support.load_audits(app, "AUTH_LOGIN_FAILED")
    assert audits and "ACCOUNT_DISABLED" in (audits[-1].detail or "")
    assert audits[-1].actor_id == disabled_id


# --------------------------------------------------------------------------- #
# AC-09 未绑定 TOTP：TOTP_SETUP + 新密钥密文落库、bound_at 仍为 NULL
# --------------------------------------------------------------------------- #
def test_ac09_login_totp_setup(client, app, public_pem, base_data, frozen_clock):
    resp = _login(client, public_pem, "operator", TEST_PASSWORD)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["step"] == "TOTP_SETUP"
    assert data["expiresIn"] == 300
    assert data["mfaToken"]
    secret = data["secret"]
    assert secret and secret.isupper() and len(secret) == 32

    admin = support.get_admin(app, int(base_data["operator_id"]))
    assert admin.totp_bound_at is None
    assert admin.totp_secret is not None and admin.totp_secret.startswith("v1:")
    assert secret not in admin.totp_secret


# --------------------------------------------------------------------------- #
# AC-10 otpauthUri 结构
# --------------------------------------------------------------------------- #
def test_ac10_otpauth_uri_format(client, public_pem, base_data, frozen_clock):
    data = _login(client, public_pem, "operator", TEST_PASSWORD).json()["data"]
    secret = data["secret"]
    assert data["otpauthUri"] == (
        f"otpauth://totp/MDM%20Console:operator?secret={secret}&issuer=MDM%20Console"
        "&algorithm=SHA1&digits=6&period=30"
    )


# --------------------------------------------------------------------------- #
# AC-01 绑定后再登录：TOTP_REQUIRED（不再发 secret）
# --------------------------------------------------------------------------- #
def test_ac01_login_after_bind_returns_totp_required(client, public_pem, base_data, frozen_clock):
    data, _secret = support.full_login(client, public_pem, "operator", TEST_PASSWORD)
    assert data["user"]["totpBound"] is True

    frozen_clock["ms"] += 30_000
    resp = _login(client, public_pem, "operator", TEST_PASSWORD)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["step"] == "TOTP_REQUIRED"
    assert "secret" not in body


# --------------------------------------------------------------------------- #
# AC-45 登录路径：非法信封 → 400/1007
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "credential",
    ["not-base64!!", base64.b64encode(b"garbage-not-rsa").decode("ascii"), "AAAA"],
)
def test_ac45_login_invalid_envelope_returns_1007(client, public_pem, base_data, credential):
    resp = client.post("/api/auth/login", json={"username": "admin", "credential": credential})
    assert resp.status_code == 400
    assert resp.json()["code"] == 1007
    assert resp.json()["message"] == "加密凭证无效或已过期"


# --------------------------------------------------------------------------- #
# AC-45 1007 不计入失败次数，但留痕 reason=INVALID_CREDENTIAL
# --------------------------------------------------------------------------- #
def test_ac45_invalid_credential_no_failure_count(client, app, public_pem, base_data, frozen_clock):
    for _ in range(3):
        client.post("/api/auth/login", json={"username": "admin", "credential": "bad!!"})
    admin = support.get_admin(app, int(base_data["admin_id"]))
    assert admin.failed_login_count == 0
    assert admin.locked_until is None
    audits = support.load_audits(app, "AUTH_LOGIN_FAILED")
    assert len(audits) == 3
    assert all("INVALID_CREDENTIAL" in (item.detail or "") for item in audits)
    assert all(item.actor_type == "ANONYMOUS" for item in audits)


# --------------------------------------------------------------------------- #
# AC-49 purpose 不匹配 → 1007（且不回显明文）
# --------------------------------------------------------------------------- #
def test_ac49_purpose_mismatch_rejected(client, app, public_pem, base_data, admin_token):
    cipher = support.make_envelope(public_pem, "CREATE_ADMIN", "Str0ngPass1!")
    resp = client.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    assert resp.status_code == 400
    assert resp.json()["code"] == 1007
    assert "Str0ngPass1!" not in resp.text

    # 反向：LOGIN 信封提交到需要 CREATE_ADMIN 的接口
    login_cipher = support.make_envelope(public_pem, "LOGIN", "Str0ngPass1!")
    resp2 = client.post(
        "/api/admins",
        json={
            "username": "purpose-user",
            "displayName": "用途校验",
            "passwordCipher": login_cipher,
        },
        headers=support.auth_header(admin_token),
    )
    assert resp2.status_code == 400
    assert resp2.json()["code"] == 1007
    assert "Str0ngPass1!" not in resp2.text


# --------------------------------------------------------------------------- #
# AC-47 nonce 一次性（同一信封重放 → 1007）
# --------------------------------------------------------------------------- #
def test_ac47_nonce_replay_rejected(client, public_pem, base_data, frozen_clock):
    cipher = support.make_envelope(public_pem, "LOGIN", ADMIN_PASSWORD)
    first = client.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    assert first.status_code == 200
    replay = client.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    assert replay.status_code == 400
    assert replay.json()["code"] == 1007


# --------------------------------------------------------------------------- #
# AC-48 明文密码字段被 422 拦下（4 个密码提交接口都测）
# --------------------------------------------------------------------------- #
def test_ac48_plaintext_password_fields_rejected(client, base_data, admin_token, public_pem):
    # 1) 登录
    resp = client.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert resp.status_code == 422
    assert resp.json()["code"] == 1001

    # 2) 新增管理员
    resp = client.post(
        "/api/admins",
        json={
            "username": "new-admin",
            "displayName": "新管理员",
            "password": "Str0ngPass1!",
            "roleId": int(base_data["default_role_id"]),
        },
        headers=support.auth_header(admin_token),
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == 1001
    assert "Str0ngPass1!" not in resp.text

    # 3) 重置密码
    resp = client.post(
        f"/api/admins/{int(base_data['operator_id'])}/reset-password",
        json={"newPassword": "Str0ngPass1!"},
        headers=support.auth_header(admin_token),
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == 1001

    # 4) 自助改密
    resp = client.put(
        "/api/auth/me/password",
        json={"currentPassword": ADMIN_PASSWORD, "newPassword": "Str0ngPass1!"},
        headers=support.auth_header(admin_token),
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == 1001


# --------------------------------------------------------------------------- #
# AC-46 信封 ts 超出 ±120 秒 → 400/1007，不计失败次数
# --------------------------------------------------------------------------- #
def test_ac46_ts_skew_rejected(client, app, public_pem, base_data, frozen_clock):
    now_ms = frozen_clock["ms"]
    for skew_ms in (-121_000, 121_000):
        cipher = support.make_envelope(
            public_pem, "LOGIN", ADMIN_PASSWORD, ts_ms=now_ms + skew_ms
        )
        resp = client.post("/api/auth/login", json={"username": "admin", "credential": cipher})
        assert resp.status_code == 400
        assert resp.json()["code"] == 1007
        assert resp.json()["message"] == "加密凭证无效或已过期"
    assert support.get_admin(app, int(base_data["admin_id"])).failed_login_count == 0


# --------------------------------------------------------------------------- #
# AC-47 反例：信封合法但密码错误也消费 nonce（无论密码校验是否通过，首次使用即消费）
# --------------------------------------------------------------------------- #
def test_ac47_nonce_consumed_even_on_wrong_password(
    client, app, public_pem, base_data, frozen_clock
):
    cipher = support.make_envelope(public_pem, "LOGIN", "WrongPass1!")
    first = client.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    assert first.status_code == 401
    assert first.json()["code"] == 1002
    assert first.json()["message"] == LOGIN_FAILED_MSG
    assert support.get_admin(app, int(base_data["admin_id"])).failed_login_count == 1

    replay = client.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    assert replay.status_code == 400
    assert replay.json()["code"] == 1007
    assert replay.json()["message"] == "加密凭证无效或已过期"
    assert support.get_admin(app, int(base_data["admin_id"])).failed_login_count == 1
