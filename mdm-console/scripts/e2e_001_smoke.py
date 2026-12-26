#!/usr/bin/env python
"""001 认证与角色权限 — 独立端到端冒烟（不 import backend/tests 的任何 helper）。

用法（在任意目录执行，解释器用 backend 的 venv）：
    backend/.venv/Scripts/python scripts/e2e_001_smoke.py            # 连已运行的服务（默认 127.0.0.1:8010）
    backend/.venv/Scripts/python scripts/e2e_001_smoke.py --spawn    # 自起 uvicorn + 独立临时库 e2e_qa.db
    ... --spawn --keep-db                                            # 保留临时库便于排查

说明：
- 用 httpx 直连真实 HTTP 服务；信封/验证码由本脚本自己实现（cryptography + pyotp）。
- 每条检查打印 PASS/FAIL，末尾打印汇总并设置 exit code（0 全过 / 1 有 FAIL）。
- --spawn 模式下：先删除旧的 e2e_qa.db → 起服务（8010 端口）→ 跑 → 杀掉 → 删库。
- 仅使用演示种子口令 Admin@12345（仓库本就公开写明），不含任何真实密钥。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pyotp
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
DEFAULT_DB = BACKEND_DIR / "e2e_qa.db"
DEFAULT_BASE_URL = "http://127.0.0.1:8010"
PORT = 8010

ADMIN_PASSWORD = "Admin@12345"
ADMIN_NEW_PASSWORD = "NewAdmin@12345"
LOGIN_FAILED_MSG = "用户名或密码错误"
MFA_INVALID_MSG = "验证已失效，请重新登录"
TOTP_FAILED_MSG = "验证码错误或已过期"
CRED_INVALID_MSG = "加密凭证无效或已过期"

EXPECTED_ACTIONS = {
    "AUTH_LOGIN_FAILED",
    "AUTH_LOGIN_LOCKED",
    "AUTH_TOTP_FAILED",
    "AUTH_TOTP_ENROLLED",
    "AUTH_LOGIN_SUCCESS",
    "AUTH_PASSWORD_CHANGE",
    "ADMIN_CREATE",
    "ADMIN_UPDATE",
    "ADMIN_ROLE_CHANGE",
    "ADMIN_ENABLE",
    "ADMIN_DISABLE",
    "ADMIN_DELETE",
    "ADMIN_RESET_PASSWORD",
    "ADMIN_UNLOCK",
    "ADMIN_RESET_TOTP",
    "ROLE_CREATE",
    "ROLE_UPDATE",
    "ROLE_DELETE",
    "ACCESS_DENIED",
}


# --------------------------------------------------------------------------- #
# 信封 / 验证码（自己实现，不复用 tests/support.py）
# --------------------------------------------------------------------------- #
def rsa_encrypt(public_pem: str, plaintext: bytes) -> str:
    key = serialization.load_pem_public_key(public_pem.encode("ascii"))
    ct = key.encrypt(
        plaintext,
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
    )
    return base64.b64encode(ct).decode("ascii")


def envelope(public_pem: str, purpose: str, password: str, *, ts_ms: int | None = None,
             nonce: str | None = None) -> str:
    payload = {
        "purpose": purpose,
        "password": password,
        "ts": int(time.time() * 1000) if ts_ms is None else int(ts_ms),
        "nonce": nonce if nonce is not None else secrets.token_urlsafe(16),
    }
    return rsa_encrypt(public_pem, json.dumps(payload, separators=(",", ":")).encode("utf-8"))


class Runner:
    def __init__(self, base_url: str, db_path: Path | None) -> None:
        self.http = httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0)
        self.db_path = db_path
        self.results: list[tuple[int, str, bool, str]] = []
        self.steps: dict[str, int] = {}
        self.pub: str = ""
        self.key_id: str = ""

    # ---- 断言记录 ------------------------------------------------------- #
    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        idx = len(self.results) + 1
        self.results.append((idx, name, bool(ok), str(detail)[:400]))
        flag = "PASS" if ok else "FAIL"
        line = f"[{idx:03d}] {flag} {name}"
        if detail and not ok:
            line += f"\n        <- {str(detail)[:400]}"
        print(line, flush=True)
        return bool(ok)

    # ---- DB（仅 --spawn 模式下可用） ------------------------------------ #
    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        assert self.db_path is not None
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def raw_db_bytes(self) -> bytes:
        assert self.db_path is not None
        return self.db_path.read_bytes()

    # ---- TOTP ----------------------------------------------------------- #
    def totp(self, secret: str) -> tuple[str, int]:
        """生成当前步长的验证码；若该 secret 已在本步长成功用过，则等到下一步长。"""
        last = self.steps.get(secret)
        while True:
            step = int(time.time()) // 30
            if last is None or step > last:
                self.steps[secret] = step
                return pyotp.TOTP(secret).at(step * 30), step
            time.sleep(1.0)

    # ---- 常用请求 ------------------------------------------------------- #
    def login(self, username: str, password: str, **kw) -> httpx.Response:
        cred = envelope(self.pub, "LOGIN", password, **kw)
        return self.http.post("/api/auth/login", json={"username": username, "credential": cred})

    def mfa(self, mfa_token: str, code: str) -> httpx.Response:
        return self.http.post("/api/auth/mfa/verify", json={"mfaToken": mfa_token, "code": code})

    def me(self, token: str) -> httpx.Response:
        return self.http.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    def get(self, token: str, path: str, **kw) -> httpx.Response:
        return self.http.get(path, headers={"Authorization": f"Bearer {token}"}, **kw)

    def post(self, token: str, path: str, **kw) -> httpx.Response:
        return self.http.post(path, headers={"Authorization": f"Bearer {token}"}, **kw)

    def put(self, token: str, path: str, **kw) -> httpx.Response:
        return self.http.put(path, headers={"Authorization": f"Bearer {token}"}, **kw)

    def delete(self, token: str, path: str) -> httpx.Response:
        return self.http.delete(path, headers={"Authorization": f"Bearer {token}"})

    def body(self, resp: httpx.Response) -> dict:
        try:
            return resp.json()
        except Exception:
            return {"_raw": resp.text[:300]}

    def code(self, resp: httpx.Response) -> int | None:
        return self.body(resp).get("code")

    def msg(self, resp: httpx.Response) -> str:
        return str(self.body(resp).get("message") or "")

    def data(self, resp: httpx.Response) -> dict:
        return self.body(resp).get("data") or {}


# --------------------------------------------------------------------------- #
# 服务进程管理（--spawn）
# --------------------------------------------------------------------------- #
def start_server(db_path: Path, log_path: Path) -> subprocess.Popen:
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["SEED_DEMO_ACCOUNTS"] = "true"
    for key in ("RSA_PRIVATE_KEY_PEM", "RSA_PUBLIC_KEY_PEM", "TOTP_ENC_KEY", "JWT_SECRET",
                "ARGON2_MEMORY_COST", "ARGON2_TIME_COST", "ARGON2_PARALLELISM"):
        env.pop(key, None)
    cmd = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning",
    ]
    log = open(log_path, "w", encoding="utf-8")
    return subprocess.Popen(cmd, cwd=str(BACKEND_DIR), env=env, stdout=log, stderr=subprocess.STDOUT)


def wait_health(base_url: str, timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{base_url}/api/health", timeout=3.0)
            if resp.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def stop_server(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=20)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# 各阶段
# --------------------------------------------------------------------------- #
def phase_basic(r: Runner) -> None:
    resp = r.http.get("/api/health")
    b = r.body(resp)
    r.check("health 200 且 code=0/status=ok", resp.status_code == 200 and b.get("code") == 0
            and (b.get("data") or {}).get("status") == "ok", f"{resp.status_code} {b}")

    resp = r.http.get("/api/auth/public-key")
    b = r.body(resp)
    d = b.get("data") or {}
    r.check("public-key 200 且 algorithm=RSA-OAEP-256", resp.status_code == 200 and d.get("algorithm") == "RSA-OAEP-256", f"{resp.status_code} {b}")
    r.check("public-key keyId 为 16 位 hex", bool(re.fullmatch(r"[0-9a-f]{16}", str(d.get("keyId", "")))), d.get("keyId"))
    pem = str(d.get("publicKey", ""))
    r.check("publicKey 为带首尾标记行的 PEM 文本",
            pem.startswith("-----BEGIN PUBLIC KEY-----") and "-----END PUBLIC KEY-----" in pem,
            pem[:80])
    r.check("public-key 响应不含私钥", "PRIVATE KEY" not in resp.text, resp.text[:200])
    r.check("public-key Cache-Control: no-store",
            resp.headers.get("cache-control") == "no-store", resp.headers.get("cache-control"))
    r.pub = pem
    r.key_id = str(d.get("keyId", ""))

    resp = r.http.get("/openapi.json")
    paths = (r.body(resp).get("paths") or {}) if resp.status_code == 200 else {}
    r.check("openapi.json 200 且含关键路径", resp.status_code == 200
            and {"/api/auth/public-key", "/api/admins", "/api/roles", "/api/permissions"} <= set(paths),
            f"{resp.status_code} {sorted(paths)[:5]}")
    resp = r.http.get("/docs")
    r.check("/docs 200", resp.status_code == 200, resp.status_code)


def phase_login_and_totp(r: Runner) -> dict:
    state: dict = {}
    resp = r.login("admin", ADMIN_PASSWORD)
    d = r.data(resp)
    r.check("登录(admin) → 200 且 step=TOTP_SETUP（未绑定）",
            resp.status_code == 200 and d.get("step") == "TOTP_SETUP", f"{resp.status_code} {r.body(resp)}")
    r.check("TOTP_SETUP 响应含 mfaToken/expiresIn=300/secret/otpauthUri 且无 accessToken",
            bool(d.get("mfaToken")) and d.get("expiresIn") == 300 and d.get("secret")
            and d.get("otpauthUri") and "accessToken" not in d, d)
    secret1 = str(d.get("secret") or "")
    uri = str(d.get("otpauthUri") or "")
    pattern = (r"^otpauth://totp/MDM%20Console:admin\?secret=[A-Z2-7]+&issuer=MDM%20Console"
               r"&algorithm=SHA1&digits=6&period=30$")
    r.check("otpauthUri 形态符合 AC-10", bool(re.fullmatch(pattern, uri)), uri)

    # SETUP 阶段提交错误码 → 401 验证码错误或已过期（不完成绑定）
    wrong = "000000" if pyotp.TOTP(secret1).now() != "000000" else "111111"
    bad = r.mfa(str(d.get("mfaToken") or ""), wrong)
    r.check("SETUP 阶段错误验证码 → 401/1002 验证码错误或已过期",
            bad.status_code == 401 and r.code(bad) == 1002 and r.msg(bad) == TOTP_FAILED_MSG,
            f"{bad.status_code} {r.body(bad)}")

    # 重新登录拿新 mfaToken（SETUP 态每次登录会重新生成密钥）
    resp = r.login("admin", ADMIN_PASSWORD)
    d = r.data(resp)
    secret2 = str(d.get("secret") or "")
    r.check("重新登录仍为 TOTP_SETUP 且发放新 secret",
            resp.status_code == 200 and d.get("step") == "TOTP_SETUP" and secret2 and secret2 != secret1,
            f"{resp.status_code} {d.get('step')}")
    code, step = r.totp(secret2)
    ok = r.mfa(str(d.get("mfaToken") or ""), code)
    od = r.data(ok)
    r.check("正确验证码 → 200 得 accessToken",
            ok.status_code == 200 and bool(od.get("accessToken")), f"{ok.status_code} {r.body(ok)}")
    r.check("mfa/verify 响应 tokenType=Bearer / expiresIn=28800 / user.totpBound=true",
            od.get("tokenType") == "Bearer" and od.get("expiresIn") == 28800
            and (od.get("user") or {}).get("totpBound") is True, od.get("tokenType"))
    token = str(od.get("accessToken") or "")
    user = od.get("user") or {}
    state.update(
        admin_token=token, admin_id=user.get("id"), admin_secret=secret2, admin_secret1=secret1,
        admin_step=step,
    )

    me = r.me(token)
    md = r.data(me)
    perms = md.get("permissions") or []
    # 002 spec AC-40 把权限目录由 15 扩至 25（设备管理 10 项）；001 原 15 项仍包含在内
    r.check("/api/auth/me 200 且 permissions 为 25 项（001 15 + 002 设备管理 10）", me.status_code == 200 and len(perms) == 25, len(perms))
    r.check("/me 返回 isAdmin=true 且无敏感字段",
            (md.get("user") or {}).get("role", {}).get("isAdmin") is True
            and all(x not in me.text for x in ("passwordHash", "password_hash", "totpSecret", "totp_secret", "$argon2")),
            me.text[:200])

    replay = r.mfa(str(d.get("mfaToken") or ""), code)
    r.check("同一 mfaToken 重放 → 401 验证已失效，请重新登录",
            replay.status_code == 401 and r.code(replay) == 1002 and r.msg(replay) == MFA_INVALID_MSG,
            f"{replay.status_code} {r.body(replay)}")

    anon = r.http.get("/api/auth/me")
    r.check("无 token 访问 /me → 401/1002", anon.status_code == 401 and r.code(anon) == 1002,
            f"{anon.status_code} {r.body(anon)}")
    return state


def phase_negative(r: Runner, st: dict) -> None:
    # 明文 password → 422/1001
    resp = r.http.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    r.check("明文 password 提交 → 422/1001", resp.status_code == 422 and r.code(resp) == 1001
            and ADMIN_PASSWORD not in resp.text, f"{resp.status_code} {r.body(resp)}")

    # 坏 base64
    resp = r.http.post("/api/auth/login", json={"username": "admin", "credential": "not-base64!!"})
    r.check("非 Base64 凭证 → 400/1007 + 统一文案",
            resp.status_code == 400 and r.code(resp) == 1007 and r.msg(resp) == CRED_INVALID_MSG,
            f"{resp.status_code} {r.body(resp)}")

    # 伪造密文（合法 base64 但非 RSA 密文）
    forged = base64.b64encode(secrets.token_bytes(256)).decode()
    resp = r.http.post("/api/auth/login", json={"username": "admin", "credential": forged})
    r.check("伪造密文 → 400/1007", resp.status_code == 400 and r.code(resp) == 1007, f"{resp.status_code} {r.body(resp)}")

    # purpose 错配（CREATE_ADMIN 信封用于 LOGIN）
    resp = r.http.post("/api/auth/login",
                       json={"username": "admin", "credential": envelope(r.pub, "CREATE_ADMIN", ADMIN_PASSWORD)})
    r.check("purpose 错配（CREATE_ADMIN→LOGIN）→ 400/1007",
            resp.status_code == 400 and r.code(resp) == 1007, f"{resp.status_code} {r.body(resp)}")

    # ts 超窗 ±121s
    now = int(time.time() * 1000)
    resp = r.http.post("/api/auth/login",
                       json={"username": "admin", "credential": envelope(r.pub, "LOGIN", ADMIN_PASSWORD, ts_ms=now - 121_000)})
    r.check("ts 早 121s → 400/1007", resp.status_code == 400 and r.code(resp) == 1007, f"{resp.status_code} {r.body(resp)}")
    resp = r.http.post("/api/auth/login",
                       json={"username": "admin", "credential": envelope(r.pub, "LOGIN", ADMIN_PASSWORD, ts_ms=now + 121_000)})
    r.check("ts 晚 121s → 400/1007", resp.status_code == 400 and r.code(resp) == 1007, f"{resp.status_code} {r.body(resp)}")

    # nonce 重放
    cipher = envelope(r.pub, "LOGIN", ADMIN_PASSWORD)
    first = r.http.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    second = r.http.post("/api/auth/login", json={"username": "admin", "credential": cipher})
    r.check("nonce 重放 → 第二次 400/1007",
            first.status_code == 200 and second.status_code == 400 and r.code(second) == 1007,
            f"{first.status_code} / {second.status_code} {r.body(second)}")

    # 跨接口重放：LOGIN 信封用于 reset-password
    resp = r.http.post(f"/api/admins/{st['admin_id']}/reset-password",
                       json={"newPasswordCipher": envelope(r.pub, "LOGIN", ADMIN_PASSWORD)},
                       headers={"Authorization": f"Bearer {st['admin_token']}"})
    r.check("LOGIN 信封用于 reset-password → 400/1007",
            resp.status_code == 400 and r.code(resp) == 1007, f"{resp.status_code} {r.body(resp)}")

    # 1007 不计失败次数
    if r.db_path is not None:
        rows = r.query("SELECT failed_login_count, locked_until FROM admin_user WHERE username='admin'")
        cnt = rows[0]["failed_login_count"] if rows else None
        locked = rows[0]["locked_until"] if rows else None
        r.check("1007 失败后 admin.failed_login_count 仍为 0 且未锁定", cnt == 0 and locked is None, f"{rows}")
    listing = r.get(st["admin_token"], "/api/admins", params={"keyword": "admin"})
    items = (r.data(listing).get("items") or [])
    admin_item = next((i for i in items if i.get("username") == "admin"), {})
    r.check("管理员列表 isLocked=false（1007 未触发锁定）", admin_item.get("isLocked") is False, admin_item)


def phase_lockout(r: Runner, st: dict) -> dict:
    pw = "LockMe@12345"
    resp = r.post(st["admin_token"], "/api/admins", json={
        "username": "lockme", "displayName": "锁定测试",
        "passwordCipher": envelope(r.pub, "CREATE_ADMIN", pw),
    })
    d = r.data(resp)
    r.check("新增管理员（不传 roleId）→ 200 且绑定默认角色",
            resp.status_code == 200 and (d.get("role") or {}).get("isDefault") is True,
            f"{resp.status_code} {r.body(resp)}")
    lock_id = d.get("id")

    statuses = [r.login("lockme", "WrongPass1!").status_code for _ in range(5)]
    r.check("连续 5 次错误密码均 401", statuses == [401] * 5, statuses)

    sixth = r.login("lockme", pw)
    r.check("第 6 次用正确密码仍 401 且文案与密码错一致",
            sixth.status_code == 401 and r.code(sixth) == 1002 and r.msg(sixth) == LOGIN_FAILED_MSG,
            f"{sixth.status_code} {r.body(sixth)}")
    items = (r.data(r.get(st["admin_token"], "/api/admins", params={"keyword": "lockme"})).get("items") or [])
    item = items[0] if items else {}
    r.check("列表 isLocked=true 且 lockedUntil 非空", item.get("isLocked") is True and item.get("lockedUntil"),
            item)
    if r.db_path is not None:
        rows = r.query("SELECT failed_login_count FROM admin_user WHERE username='lockme'")
        r.check("DB failed_login_count = 5", rows and rows[0]["failed_login_count"] == 5, rows)

    unlocked = r.post(st["admin_token"], f"/api/admins/{lock_id}/unlock")
    r.check("unlock → 200 且 isLocked=false",
            unlocked.status_code == 200 and r.data(unlocked).get("isLocked") is False,
            f"{unlocked.status_code} {r.body(unlocked)}")

    ok = r.login("lockme", pw)
    d = r.data(ok)
    r.check("解锁后正确密码可登录（TOTP_SETUP）",
            ok.status_code == 200 and d.get("step") == "TOTP_SETUP", f"{ok.status_code} {d.get('step')}")

    # 同一 mfaToken 连错 5 次 → 第 6 次作废
    secret = str(d.get("secret") or "")
    token = str(d.get("mfaToken") or "")
    good = pyotp.TOTP(secret).now()
    bad_code = "000000" if good != "000000" else "111111"
    wrongs = [r.mfa(token, bad_code) for _ in range(5)]
    r.check("同一 mfaToken 连续 5 次错 → 均 401 验证码错误或已过期",
            all(x.status_code == 401 and r.msg(x) == TOTP_FAILED_MSG for x in wrongs),
            [r.msg(x) for x in wrongs])
    burned = r.mfa(token, good)
    r.check("第 6 次即使验证码正确也 401 验证已失效（mfaToken 作废）",
            burned.status_code == 401 and r.msg(burned) == MFA_INVALID_MSG, f"{burned.status_code} {r.body(burned)}")
    return {"lock_id": lock_id, "lockme_secret": secret}


def phase_rbac(r: Runner, st: dict) -> dict:
    resp = r.post(st["admin_token"], "/api/roles", json={
        "name": "运营专员", "description": "只读管理员列表", "permissions": ["GET /api/admins"],
    })
    d = r.data(resp)
    role_id = d.get("id")
    r.check("新建角色「运营专员」绑 GET /api/admins → 200",
            resp.status_code == 200 and d.get("permissions") == ["GET /api/admins"], f"{resp.status_code} {r.body(resp)}")

    pw = "Member@12345"
    resp = r.post(st["admin_token"], "/api/admins", json={
        "username": "newacct", "displayName": "新同事",
        "passwordCipher": envelope(r.pub, "CREATE_ADMIN", pw),
    })
    acct = r.data(resp)
    acct_id = acct.get("id")
    role_before = acct.get("role") or {}
    r.check("新建账号未指定 roleId → 绑定「默认角色」",
            resp.status_code == 200 and role_before.get("isDefault") is True and role_before.get("name") == "默认角色",
            role_before)
    default_role_id = role_before.get("id")

    login = r.login("newacct", pw)
    d = r.data(login)
    secret = str(d.get("secret") or "")
    code, _ = r.totp(secret)
    verified = r.mfa(str(d.get("mfaToken") or ""), code)
    acct_token = str(r.data(verified).get("accessToken") or "")
    r.check("新账号完成首次 TOTP 绑定 → 得 accessToken",
            login.status_code == 200 and d.get("step") == "TOTP_SETUP" and verified.status_code == 200,
            f"{login.status_code}/{verified.status_code}")

    me = r.me(acct_token)
    r.check("默认角色账号 permissions 为空数组", r.data(me).get("permissions") == [], r.data(me).get("permissions"))

    denied = r.get(acct_token, "/api/admins")
    r.check("默认角色账号访问 GET /api/admins → 403/1003「无权限」",
            denied.status_code == 403 and r.code(denied) == 1003 and r.msg(denied) == "无权限",
            f"{denied.status_code} {r.body(denied)}")

    upd = r.put(st["admin_token"], f"/api/roles/{default_role_id}",
                json={"permissions": ["GET /api/admins"]})
    r.check("给默认角色加 GET /api/admins → 200", upd.status_code == 200, f"{upd.status_code} {r.body(upd)}")

    allowed = r.get(acct_token, "/api/admins")
    r.check("权限变更即时生效：同 token 无需重登 GET /api/admins → 200",
            allowed.status_code == 200, f"{allowed.status_code} {r.body(allowed)}")

    r.put(st["admin_token"], f"/api/roles/{default_role_id}", json={"permissions": []})
    denied2 = r.get(acct_token, "/api/admins")
    r.check("移除权限后同 token 下一次请求即 403/1003",
            denied2.status_code == 403 and r.code(denied2) == 1003, f"{denied2.status_code} {r.body(denied2)}")

    if r.db_path is not None:
        rows = r.query("SELECT COUNT(*) AS n FROM audit_log WHERE action='ACCESS_DENIED'")
        r.check("审计有 ACCESS_DENIED 记录（≥2 条）", rows and rows[0]["n"] >= 2, rows)

    rebind = r.put(st["admin_token"], f"/api/admins/{acct_id}/role", json={"roleId": role_id})
    r.check("改绑账号到「运营专员」→ 200", rebind.status_code == 200, f"{rebind.status_code} {r.body(rebind)}")

    ok = r.get(acct_token, "/api/admins")
    r.check("改绑后同 token GET /api/admins 200（不重登）", ok.status_code == 200, ok.status_code)
    no = r.get(acct_token, "/api/roles")
    r.check("运营专员访问 GET /api/roles → 403/1003",
            no.status_code == 403 and r.code(no) == 1003, f"{no.status_code} {r.body(no)}")

    return {"role_ops_id": role_id, "acct_id": acct_id, "acct_token": acct_token, "acct_secret": secret,
            "acct_password": pw, "default_role_id": default_role_id}


def phase_protection(r: Runner, st: dict, rb: dict) -> None:
    roles = r.data(r.get(st["admin_token"], "/api/roles"))
    admin_role = next((x for x in roles if x.get("isAdmin")), {})
    admin_role_id = admin_role.get("id")
    default_role_id = next((x.get("id") for x in roles if x.get("isDefault")), None)

    rm = r.put(st["admin_token"], f"/api/roles/{admin_role_id}", json={"name": "改名尝试"})
    r.check("修改内置「管理员」角色 → 400/1006「内置管理员角色不可修改」",
            rm.status_code == 400 and r.code(rm) == 1006 and r.msg(rm) == "内置管理员角色不可修改",
            f"{rm.status_code} {r.body(rm)}")

    rd = r.delete(st["admin_token"], f"/api/roles/{admin_role_id}")
    r.check("删除内置「管理员」角色 → 400/1006「内置角色不可删除」",
            rd.status_code == 400 and r.code(rd) == 1006 and r.msg(rd) == "内置角色不可删除",
            f"{rd.status_code} {r.body(rd)}")

    rd2 = r.delete(st["admin_token"], f"/api/roles/{default_role_id}")
    r.check("删除内置「默认角色」→ 400/1006", rd2.status_code == 400 and r.code(rd2) == 1006,
            f"{rd2.status_code} {r.body(rd2)}")

    ren = r.put(st["admin_token"], f"/api/roles/{default_role_id}", json={"name": "默认角色（改名验证）"})
    rd_ren = r.data(ren)
    r.check("内置默认角色可改名且 isDefault 仍为 true",
            ren.status_code == 200 and rd_ren.get("isDefault") is True
            and rd_ren.get("name") == "默认角色（改名验证）", f"{ren.status_code} {rd_ren}")
    back = r.put(st["admin_token"], f"/api/roles/{default_role_id}", json={"name": "默认角色"})
    r.check("默认角色改回原名 200", back.status_code == 200, f"{back.status_code} {r.body(back)}")

    in_use = r.delete(st["admin_token"], f"/api/roles/{rb['role_ops_id']}")
    r.check("删除仍有成员的自定义角色 → 400/1006「该角色下仍有账号，无法删除」",
            in_use.status_code == 400 and r.code(in_use) == 1006 and r.msg(in_use) == "该角色下仍有账号，无法删除",
            f"{in_use.status_code} {r.body(in_use)}")

    dup = r.post(st["admin_token"], "/api/roles", json={"name": "运营专员"})
    r.check("角色重名 → 409/1005", dup.status_code == 409 and r.code(dup) == 1005, f"{dup.status_code} {r.body(dup)}")

    unknown = r.post(st["admin_token"], "/api/roles",
                     json={"name": "坏权限角色", "permissions": ["GET /api/nope"]})
    r.check("未知权限键 → 422/1001", unknown.status_code == 422 and r.code(unknown) == 1001,
            f"{unknown.status_code} {r.body(unknown)}")

    self_del = r.delete(st["admin_token"], f"/api/admins/{st['admin_id']}")
    r.check("删除自己 → 400/1006", self_del.status_code == 400 and r.code(self_del) == 1006,
            f"{self_del.status_code} {r.body(self_del)}")
    self_dis = r.post(st["admin_token"], f"/api/admins/{st['admin_id']}/disable")
    r.check("禁用自己 → 400/1006", self_dis.status_code == 400 and r.code(self_dis) == 1006,
            f"{self_dis.status_code} {r.body(self_dis)}")
    self_role = r.put(st["admin_token"], f"/api/admins/{st['admin_id']}/role", json={"roleId": default_role_id})
    r.check("修改自己的角色 → 400/1006", self_role.status_code == 400 and r.code(self_role) == 1006,
            f"{self_role.status_code} {r.body(self_role)}")

    # 最后一个管理员保护：需要一个有权限但非管理员角色的账号来发起
    hrd = r.post(st["admin_token"], "/api/roles", json={
        "name": "人事管理", "permissions": [
            "PUT /api/admins/{id}/role", "POST /api/admins/{id}/disable", "DELETE /api/admins/{id}",
        ],
    })
    mgr_role_id = r.data(hrd).get("id")
    mgr_pw = "PeopleMgr@12345"
    crt = r.post(st["admin_token"], "/api/admins", json={
        "username": "peoplemgr", "displayName": "人事管理",
        "passwordCipher": envelope(r.pub, "CREATE_ADMIN", mgr_pw), "roleId": mgr_role_id,
    })
    r.check("创建带人事权限的非管理员账号 → 200", crt.status_code == 200, f"{crt.status_code} {r.body(crt)}")

    lg = r.login("peoplemgr", mgr_pw)
    d = r.data(lg)
    secret = str(d.get("secret") or "")
    code, _ = r.totp(secret)
    vf = r.mfa(str(d.get("mfaToken") or ""), code)
    mgr_token = str(r.data(vf).get("accessToken") or "")
    r.check("人事账号完成 TOTP 绑定并登录 → 200", vf.status_code == 200, f"{vf.status_code}")

    last_role = r.put(mgr_token, f"/api/admins/{st['admin_id']}/role", json={"roleId": default_role_id})
    r.check("最后一个管理员角色账号不可被改绑 → 400/1006",
            last_role.status_code == 400 and r.code(last_role) == 1006
            and "至少一个" in r.msg(last_role), f"{last_role.status_code} {r.body(last_role)}")
    last_dis = r.post(mgr_token, f"/api/admins/{st['admin_id']}/disable")
    r.check("最后一个管理员角色账号不可被禁用 → 400/1006",
            last_dis.status_code == 400 and r.code(last_dis) == 1006, f"{last_dis.status_code} {r.body(last_dis)}")
    last_del = r.delete(mgr_token, f"/api/admins/{st['admin_id']}")
    r.check("最后一个管理员角色账号不可被删除 → 400/1006",
            last_del.status_code == 400 and r.code(last_del) == 1006, f"{last_del.status_code} {r.body(last_del)}")

    # 为 ROLE_DELETE 审计与 ADMIN_DELETE 审计准备目标
    tmp = r.post(st["admin_token"], "/api/roles", json={"name": "临时角色", "permissions": []})
    tmp_id = r.data(tmp).get("id")
    r.check("创建并删除临时角色（触发 ROLE_DELETE 审计）",
            r.delete(st["admin_token"], f"/api/roles/{tmp_id}").status_code == 200, tmp_id)

    r.put(st["admin_token"], f"/api/admins/{rb['acct_id']}", json={"displayName": "新同事（改名）"})
    r.check("修改显示名 → 200（触发 ADMIN_UPDATE）",
            r.get(st["admin_token"], "/api/admins", params={"keyword": "newacct"}).status_code == 200, "")

    dis = r.post(st["admin_token"], f"/api/admins/{rb['acct_id']}/disable")
    en = r.post(st["admin_token"], f"/api/admins/{rb['acct_id']}/enable")
    r.check("禁用再启用 → 均 200", dis.status_code == 200 and en.status_code == 200,
            f"{dis.status_code}/{en.status_code}")

    # 删除一个一次性账号（触发 ADMIN_DELETE）
    gone_pw = "Gone@12345"
    g = r.post(st["admin_token"], "/api/admins", json={
        "username": "throwaway", "displayName": "一次性账号",
        "passwordCipher": envelope(r.pub, "CREATE_ADMIN", gone_pw),
    })
    gone_id = r.data(g).get("id")
    rm_admin = r.delete(st["admin_token"], f"/api/admins/{gone_id}")
    r.check("删除一次性账号 → 200（触发 ADMIN_DELETE）", rm_admin.status_code == 200,
            f"{rm_admin.status_code} {r.body(rm_admin)}")


def phase_password(r: Runner, st: dict, rb: dict) -> None:
    # 旧密码错误 → 400/1006
    def change(token: str, old: str, new: str, *, same_nonce: bool = False):
        nonce = "shared-nonce-0001" if same_nonce else None
        body = {
            "currentPasswordCipher": envelope(r.pub, "CHANGE_PASSWORD", old, nonce=nonce),
            "newPasswordCipher": envelope(r.pub, "CHANGE_PASSWORD", new, nonce=nonce),
        }
        return r.put(token, "/api/auth/me/password", json=body)

    wrong = change(st["admin_token"], "WrongOld1!", ADMIN_NEW_PASSWORD)
    r.check("改密旧密码错（信封合法）→ 400/1006「当前密码不正确」",
            wrong.status_code == 400 and r.code(wrong) == 1006 and r.msg(wrong) == "当前密码不正确",
            f"{wrong.status_code} {r.body(wrong)}")

    shared = change(st["admin_token"], ADMIN_PASSWORD, ADMIN_NEW_PASSWORD, same_nonce=True)
    r.check("改密两个信封共用同一 nonce → 400/1007",
            shared.status_code == 400 and r.code(shared) == 1007, f"{shared.status_code} {r.body(shared)}")

    ok = change(st["admin_token"], ADMIN_PASSWORD, ADMIN_NEW_PASSWORD)
    r.check("改密成功 → 200 且 changed=true",
            ok.status_code == 200 and r.data(ok).get("changed") is True, f"{ok.status_code} {r.body(ok)}")

    stale = r.me(st["admin_token"])
    r.check("旧 accessToken 调 /me → 401「登录已失效，请重新登录」",
            stale.status_code == 401 and r.msg(stale) == "登录已失效，请重新登录", f"{stale.status_code} {r.body(stale)}")

    login = r.login("admin", ADMIN_NEW_PASSWORD)
    d = r.data(login)
    r.check("用新密码登录 → 200 TOTP_REQUIRED（已绑定）",
            login.status_code == 200 and d.get("step") == "TOTP_REQUIRED", f"{login.status_code} {d.get('step')}")
    code, _ = r.totp(st["admin_secret"])
    vf = r.mfa(str(d.get("mfaToken") or ""), code)
    r.check("改密后 TOTP 校验通过 → 200 得新 accessToken", vf.status_code == 200, f"{vf.status_code} {r.body(vf)}")
    st["admin_token"] = str(r.data(vf).get("accessToken") or "")

    # 重置密码（目标：newacct）
    rp = r.post(st["admin_token"], f"/api/admins/{rb['acct_id']}/reset-password",
                json={"newPasswordCipher": envelope(r.pub, "RESET_PASSWORD", "Reset@12345")})
    r.check("重置密码 → 200", rp.status_code == 200, f"{rp.status_code} {r.body(rp)}")
    old_tok = r.me(rb["acct_token"])
    r.check("目标旧 token 立即失效 → 401", old_tok.status_code == 401, f"{old_tok.status_code} {r.body(old_tok)}")

    lg2 = r.login("newacct", "Reset@12345")
    d2 = r.data(lg2)
    r.check("目标用新密码登录 → 200 TOTP_REQUIRED（TOTP 绑定未被改动）",
            lg2.status_code == 200 and d2.get("step") == "TOTP_REQUIRED", f"{lg2.status_code} {d2.get('step')}")
    code2, _ = r.totp(rb["acct_secret"])
    vf2 = r.mfa(str(d2.get("mfaToken") or ""), code2)
    r.check("重置密码后目标 TOTP 仍可用 → 200", vf2.status_code == 200, f"{vf2.status_code} {r.body(vf2)}")

    rt = r.post(st["admin_token"], f"/api/admins/{rb['acct_id']}/reset-totp")
    r.check("重置 TOTP → 200 且 totpBound=false",
            rt.status_code == 200 and r.data(rt).get("totpBound") is False, f"{rt.status_code} {r.body(rt)}")
    if r.db_path is not None:
        rows = r.query("SELECT totp_secret, totp_bound_at FROM admin_user WHERE username='newacct'")
        r.check("DB: 重置 TOTP 后 totp_secret 为 NULL",
                rows and rows[0]["totp_secret"] is None and rows[0]["totp_bound_at"] is None, rows)
    lg3 = r.login("newacct", "Reset@12345")
    r.check("重置 TOTP 后登录回到 TOTP_SETUP（需重绑）",
            lg3.status_code == 200 and r.data(lg3).get("step") == "TOTP_SETUP",
            f"{lg3.status_code} {r.data(lg3).get('step')}")


def phase_audit(r: Runner, st: dict) -> None:
    if r.db_path is None:
        r.check("审计核对（需 --spawn 提供 --db 路径）", False, "no db path")
        return
    rows = r.query("SELECT action, result, detail, actor_type, actor_username FROM audit_log")
    seen = {row["action"] for row in rows}
    missing = sorted(EXPECTED_ACTIONS - seen)
    r.check(f"审计 action 覆盖 spec §10 全部 {len(EXPECTED_ACTIONS)} 种（缺失 {missing}）",
            not missing, f"missing={missing}")
    blob = " ".join(f"{row['detail'] or ''}|{row['actor_username'] or ''}" for row in rows)
    secrets_to_hide = [ADMIN_PASSWORD, ADMIN_NEW_PASSWORD, "Reset@12345", "LockMe@12345", "Member@12345"]
    leaked = [s for s in secrets_to_hide if s in blob]
    r.check("审计 detail 不含任何明文密码", not leaked, leaked)
    r.check("审计 detail 不含 TOTP secret / v1: 密文 / argon2 哈希",
            all(x not in blob for x in ("v1:", "$argon2", "otpauth://")), "")
    r.check("审计写入总量 > 30 且无空 action", len(rows) > 30 and all(row["action"] for row in rows), len(rows))
    print(f"        audit actions seen: {sorted(seen)}")


def phase_storage(r: Runner, st: dict, rb: dict) -> None:
    if r.db_path is None:
        r.check("存储核对（需 --spawn 提供 --db 路径）", False, "no db path")
        return
    rows = r.query("SELECT username, password_hash, totp_secret FROM admin_user")
    bad_hash = [x["username"] for x in rows
                if not str(x["password_hash"]).startswith("$argon2id$v=19$m=65536,t=3,p=4$")]
    r.check("所有账号 password_hash 以 $argon2id$v=19$m=65536,t=3,p=4$ 开头", not bad_hash, bad_hash)

    bound = [x for x in rows if x["totp_secret"]]
    bad_totp = [x["username"] for x in bound if not str(x["totp_secret"]).startswith("v1:")]
    r.check("已绑定账号 totp_secret 以 v1: 开头", bool(bound) and not bad_totp, bad_totp)

    raw = r.raw_db_bytes()
    for secret_word in (ADMIN_PASSWORD, ADMIN_NEW_PASSWORD, "Reset@12345", "LockMe@12345", "Member@12345"):
        r.check(f"DB 文件二进制中搜不到明文口令 {secret_word!r}",
                secret_word.encode() not in raw, "found in db file")

    totp_plain = [st.get("admin_secret"), rb.get("acct_secret")]
    leaked = [s for s in totp_plain if s and s.encode() in raw]
    r.check("DB 文件二进制中搜不到 TOTP 明文 Base32 密钥", not leaked, leaked)

    token = st["admin_token"]
    blobs = {
        "/me": r.me(token).text,
        "/admins": r.get(token, "/api/admins").text,
        "/roles": r.get(token, "/api/roles").text,
    }
    offenders = [name for name, text in blobs.items()
                 if any(x in text for x in ("passwordHash", "password_hash", "totpSecret", "totp_secret", "$argon2"))]
    r.check("API 响应整体不含 passwordHash / totpSecret / 密文", not offenders, offenders)


def phase_restart(r: Runner, st: dict, old_pub: str, old_key_id: str, proc: subprocess.Popen | None,
                  db_path: Path, log_path: Path) -> subprocess.Popen | None:
    old_envelope = envelope(old_pub, "LOGIN", ADMIN_NEW_PASSWORD)
    stop_server(proc)
    proc = start_server(db_path, log_path)
    r.check("重启服务（不配 RSA_PRIVATE_KEY_PEM）→ health 200", wait_health(r.http.base_url), "server not healthy")

    resp = r.http.get("/api/auth/public-key")
    d = r.data(resp)
    r.check("重启后 keyId 变化（密钥轮换）", d.get("keyId") != old_key_id, f"{old_key_id} -> {d.get('keyId')}")

    resp = r.http.post("/api/auth/login", json={"username": "admin", "credential": old_envelope})
    r.check("旧公钥加密的信封 → 400/1007",
            resp.status_code == 400 and r.code(resp) == 1007, f"{resp.status_code} {r.body(resp)}")

    r.pub = str(d.get("publicKey") or "")
    ok = r.login("admin", ADMIN_NEW_PASSWORD)
    r.check("新公钥可正常加密登录 → 200", ok.status_code == 200, f"{ok.status_code} {r.body(ok)}")
    return proc


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="001 auth/rbac 独立 E2E 冒烟")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    ap.add_argument("--spawn", action="store_true", help="自起 uvicorn(8010)+临时库")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--keep-db", action="store_true")
    ap.add_argument("--skip-restart", action="store_true")
    args = ap.parse_args()

    proc: subprocess.Popen | None = None
    db_path: Path | None = Path(args.db) if args.spawn else None
    log_path = BACKEND_DIR / "e2e_qa_uvicorn.log"
    base_url = args.base_url

    if args.spawn:
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(db_path) + suffix)
            if p.exists():
                p.unlink()
        proc = start_server(db_path, log_path)
        base_url = f"http://127.0.0.1:{PORT}"
        if not wait_health(base_url):
            print("ERROR: 服务未在 90s 内就绪，日志尾部：")
            try:
                print(log_path.read_text(encoding="utf-8", errors="ignore")[-2000:])
            except Exception:
                pass
            stop_server(proc)
            return 2

    r = Runner(base_url, db_path)
    st: dict = {}
    rb: dict = {}
    try:
        phase_basic(r)
        st = phase_login_and_totp(r)
        phase_negative(r, st)
        phase_lockout(r, st)
        rb = phase_rbac(r, st)
        phase_protection(r, st, rb)
        phase_password(r, st, rb)
        phase_audit(r, st)
        phase_storage(r, st, rb)
        if args.spawn and not args.skip_restart:
            proc = phase_restart(r, st, r.pub, r.key_id, proc, db_path, log_path)
    except Exception as exc:  # noqa: BLE001
        r.check(f"执行中断：{type(exc).__name__}", False, repr(exc))

    passed = sum(1 for _, _, ok, _ in r.results if ok)
    failed = len(r.results) - passed
    print("\n" + "=" * 72)
    print(f"SUMMARY: {passed} PASS / {failed} FAIL / total {len(r.results)}")
    if failed:
        print("FAILED CHECKS:")
        for idx, name, ok, detail in r.results:
            if not ok:
                print(f"  [{idx:03d}] {name}  <- {detail}")
    print("=" * 72)

    stop_server(proc)
    if args.spawn and not args.keep_db:
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(db_path) + suffix)
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass
        try:
            if log_path.exists():
                log_path.unlink()
        except Exception:
            pass
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
