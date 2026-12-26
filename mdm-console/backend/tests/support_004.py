"""004 测试辅助：策略 CRUD、分配、冲突查询与设备/分组建构。"""

from __future__ import annotations

from typing import Any

from tests import support_002

_UNSET: Any = object()
DEFAULT_BODY: dict[str, Any] = {"cameraDisabled": True}


def h(token: str) -> dict[str, str]:
    return support_002.h(token)


# --------------------------------------------------------------------------- #
# 策略 CRUD
# --------------------------------------------------------------------------- #
def create_policy(
    client: Any,
    admin_token: str,
    *,
    name: str = "测试策略",
    body: Any = _UNSET,
    priority: Any = _UNSET,
    description: Any = _UNSET,
) -> dict[str, Any]:
    """创建合法策略并返回 `PolicyDetail`；负向用例直接调 client.post。"""
    payload: dict[str, Any] = {
        "name": name,
        "body": DEFAULT_BODY if body is _UNSET else body,
    }
    if priority is not _UNSET:
        payload["priority"] = priority
    if description is not _UNSET:
        payload["description"] = description
    resp = client.post("/api/policies", json=payload, headers=h(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def put_policy(client: Any, admin_token: str, policy_id: int, payload: dict[str, Any]):
    return client.put(f"/api/policies/{policy_id}", json=payload, headers=h(admin_token))


def put_policy_ok(
    client: Any, admin_token: str, policy_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    resp = put_policy(client, admin_token, policy_id, payload)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def enable_policy(client: Any, admin_token: str, policy_id: int):
    return client.post(f"/api/policies/{policy_id}/enable", headers=h(admin_token))


def disable_policy(client: Any, admin_token: str, policy_id: int):
    return client.post(f"/api/policies/{policy_id}/disable", headers=h(admin_token))


def get_policy(client: Any, admin_token: str, policy_id: int):
    return client.get(f"/api/policies/{policy_id}", headers=h(admin_token))


def detail(client: Any, admin_token: str, policy_id: int) -> dict[str, Any]:
    resp = get_policy(client, admin_token, policy_id)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def list_policies_ok(client: Any, admin_token: str, **params: Any) -> dict[str, Any]:
    resp = client.get("/api/policies", params=params, headers=h(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def versions(client: Any, admin_token: str, policy_id: int):
    return client.get(f"/api/policies/{policy_id}/versions", headers=h(admin_token))


def versions_ok(client: Any, admin_token: str, policy_id: int) -> dict[str, Any]:
    resp = versions(client, admin_token, policy_id)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


# --------------------------------------------------------------------------- #
# 分配
# --------------------------------------------------------------------------- #
def assign(
    client: Any, admin_token: str, policy_id: int, target_type: str, target_ids: list[Any]
):
    return client.post(
        f"/api/policies/{policy_id}/assignments",
        json={"targetType": target_type, "targetIds": target_ids},
        headers=h(admin_token),
    )


def assign_ok(
    client: Any, admin_token: str, policy_id: int, target_type: str, target_ids: list[Any]
) -> list[dict[str, Any]]:
    resp = assign(client, admin_token, policy_id, target_type, target_ids)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def unassign(client: Any, admin_token: str, policy_id: int, assignment_id: int):
    return client.delete(
        f"/api/policies/{policy_id}/assignments/{assignment_id}", headers=h(admin_token)
    )


# --------------------------------------------------------------------------- #
# 冲突清单
# --------------------------------------------------------------------------- #
def conflicts(client: Any, admin_token: str, *, policy_id: int | None = None):
    params = {} if policy_id is None else {"policyId": policy_id}
    return client.get("/api/policy-conflicts", params=params, headers=h(admin_token))


def conflicts_ok(client: Any, admin_token: str, *, policy_id: int | None = None) -> dict[str, Any]:
    resp = conflicts(client, admin_token, policy_id=policy_id)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


# --------------------------------------------------------------------------- #
# 设备 / 分组建构（复用 002 既有接口）
# --------------------------------------------------------------------------- #
def create_device(
    client: Any,
    admin_token: str,
    device_id: str,
    *,
    api_level: int | None = None,
    group_ids: list[int] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """注册一台设备（可带 apiLevel 与预绑分组），返回注册响应 data（含 deviceToken）。"""
    token = support_002.create_token(
        client, admin_token, name=f"令牌-{device_id}", max_uses=1, group_ids=group_ids
    )
    resp = support_002.register(
        client, token["token"], device_id, api_level=api_level, **kwargs
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def device_pk(client: Any, admin_token: str, device_id: str) -> int:
    items = list_policies_device_items(client, admin_token, device_id)
    return next(item["id"] for item in items if item["deviceId"] == device_id)


def list_policies_device_items(
    client: Any, admin_token: str, keyword: str
) -> list[dict[str, Any]]:
    resp = client.get("/api/devices", params={"keyword": keyword}, headers=h(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["items"]


def add_group_member(client: Any, admin_token: str, group_id: int, device_pks: list[int]):
    return client.post(
        f"/api/device-groups/{group_id}/members",
        json={"deviceIds": device_pks},
        headers=h(admin_token),
    )


def remove_group_member(client: Any, admin_token: str, group_id: int, device_pk_value: int):
    return client.delete(
        f"/api/device-groups/{group_id}/members/{device_pk_value}", headers=h(admin_token)
    )


def heartbeat(client: Any, device_token: str, body: dict[str, Any] | None = None):
    if body is None:
        return client.post("/api/device/v1/heartbeat", headers=h(device_token))
    return client.post("/api/device/v1/heartbeat", json=body, headers=h(device_token))
