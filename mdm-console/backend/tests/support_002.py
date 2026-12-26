"""002 测试辅助：构造注册令牌、分组、设备注册与管理员请求头。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_group(
    client: Any,
    admin_token: str,
    *,
    name: str = "测试分组",
    description: str | None = None,
    rule_json: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"name": name}
    if description is not None:
        body["description"] = description
    if rule_json is not None:
        body["ruleJson"] = rule_json
    resp = client.post("/api/device-groups", json=body, headers=h(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def create_token(
    client: Any,
    admin_token: str,
    *,
    name: str = "注册令牌",
    expires_in_minutes: int = 60,
    max_uses: int = 1,
    group_ids: list[int] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": name,
        "expiresInMinutes": expires_in_minutes,
        "maxUses": max_uses,
    }
    if group_ids is not None:
        body["groupIds"] = group_ids
    resp = client.post("/api/enrollment-tokens", json=body, headers=h(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def register(
    client: Any,
    enrollment_token: str,
    device_id: str = "dev-0001",
    *,
    serial: str | None = None,
    brand: str | None = None,
    model: str | None = None,
    android_version: str | None = None,
    api_level: int | None = None,
    rom: str | None = None,
    security_patch_level: str | None = None,
) -> Any:
    body: dict[str, Any] = {"enrollmentToken": enrollment_token, "deviceId": device_id}
    for key, value in (
        ("serial", serial),
        ("brand", brand),
        ("model", model),
        ("androidVersion", android_version),
        ("apiLevel", api_level),
        ("rom", rom),
        ("securityPatchLevel", security_patch_level),
    ):
        if value is not None:
            body[key] = value
    return client.post("/api/device/v1/register", json=body)


def simulate_register(
    client: Any,
    admin_token: str,
    token_id: int,
    *,
    device_id: str | None = None,
    **kwargs: Any,
) -> Any:
    body: dict[str, Any] = dict(kwargs)
    if device_id is not None:
        body["deviceId"] = device_id
    return client.post(
        f"/api/enrollment-tokens/{token_id}/simulate-register",
        json=body,
        headers=h(admin_token),
    )


def db_bytes(app: Any) -> bytes:
    """读取当前测试 SQLite 文件原始字节（用于明文令牌不落库断言）。"""
    return Path(app.state.settings.DATABASE_URL.removeprefix("sqlite:///")).read_bytes()
