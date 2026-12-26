"""接口权限目录（37 项，4 个模块）：权限键 = `METHOD 路径模板`（见 001/002/004 spec §3.2）。

- 受保护端点必须登记在此；路由注册时从常量取键，禁止散落字符串。
- 公开端点（/api/health、/api/auth/public-key、/api/auth/login、/api/auth/mfa/verify）
  与「登录即可」基础端点（/api/auth/me、/api/auth/me/password）不进入本目录。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MODULE_ROLE = "角色与权限"
MODULE_ADMIN = "管理员管理"
MODULE_DEVICE = "设备管理"
MODULE_POLICY = "策略管理"

# ---- 权限键常量（角色与权限 5 项） ----
P_GET_PERMISSIONS = "GET /api/permissions"
P_GET_ROLES = "GET /api/roles"
P_POST_ROLES = "POST /api/roles"
P_PUT_ROLE = "PUT /api/roles/{id}"
P_DELETE_ROLE = "DELETE /api/roles/{id}"

# ---- 权限键常量（管理员管理 10 项） ----
P_GET_ADMINS = "GET /api/admins"
P_POST_ADMINS = "POST /api/admins"
P_PUT_ADMIN = "PUT /api/admins/{id}"
P_PUT_ADMIN_ROLE = "PUT /api/admins/{id}/role"
P_POST_ADMIN_ENABLE = "POST /api/admins/{id}/enable"
P_POST_ADMIN_DISABLE = "POST /api/admins/{id}/disable"
P_DELETE_ADMIN = "DELETE /api/admins/{id}"
P_POST_ADMIN_RESET_PASSWORD = "POST /api/admins/{id}/reset-password"
P_POST_ADMIN_UNLOCK = "POST /api/admins/{id}/unlock"
P_POST_ADMIN_RESET_TOTP = "POST /api/admins/{id}/reset-totp"

# ---- 权限键常量（设备管理 10 项，见 002 spec §3.2） ----
P_GET_DEVICES = "GET /api/devices"
P_PUT_DEVICES = "PUT /api/devices"
P_DELETE_DEVICES = "DELETE /api/devices"
P_GET_DEVICE_GROUPS = "GET /api/device-groups"
P_POST_DEVICE_GROUPS = "POST /api/device-groups"
P_PUT_DEVICE_GROUPS = "PUT /api/device-groups"
P_DELETE_DEVICE_GROUPS = "DELETE /api/device-groups"
P_GET_ENROLLMENT_TOKENS = "GET /api/enrollment-tokens"
P_POST_ENROLLMENT_TOKENS = "POST /api/enrollment-tokens"
P_PUT_ENROLLMENT_TOKENS = "PUT /api/enrollment-tokens"

# ---- 权限键常量（策略管理 12 项，见 004 spec §3.1） ----
P_GET_POLICY_FIELDS = "GET /api/policy-fields"
P_GET_POLICIES = "GET /api/policies"
P_POST_POLICIES = "POST /api/policies"
P_GET_POLICY = "GET /api/policies/{policy_id}"
P_PUT_POLICY = "PUT /api/policies/{policy_id}"
P_DELETE_POLICY = "DELETE /api/policies/{policy_id}"
P_POST_POLICY_ENABLE = "POST /api/policies/{policy_id}/enable"
P_POST_POLICY_DISABLE = "POST /api/policies/{policy_id}/disable"
P_GET_POLICY_VERSIONS = "GET /api/policies/{policy_id}/versions"
P_POST_POLICY_ASSIGNMENTS = "POST /api/policies/{policy_id}/assignments"
P_DELETE_POLICY_ASSIGNMENT = "DELETE /api/policies/{policy_id}/assignments/{assignment_id}"
P_GET_POLICY_CONFLICTS = "GET /api/policy-conflicts"


@dataclass(frozen=True)
class InterfaceDef:
    key: str
    method: str
    path: str
    description: str
    module: str
    sort: int


PERMISSION_CATALOG: tuple[InterfaceDef, ...] = (
    InterfaceDef(
        P_GET_PERMISSIONS, "GET", "/api/permissions", "查看接口权限清单", MODULE_ROLE, 101
    ),
    InterfaceDef(P_GET_ROLES, "GET", "/api/roles", "查看角色列表", MODULE_ROLE, 102),
    InterfaceDef(P_POST_ROLES, "POST", "/api/roles", "新增角色", MODULE_ROLE, 103),
    InterfaceDef(
        P_PUT_ROLE, "PUT", "/api/roles/{id}", "修改角色（名称/描述/接口权限）", MODULE_ROLE, 104
    ),
    InterfaceDef(P_DELETE_ROLE, "DELETE", "/api/roles/{id}", "删除角色", MODULE_ROLE, 105),
    InterfaceDef(P_GET_ADMINS, "GET", "/api/admins", "查看管理员列表", MODULE_ADMIN, 201),
    InterfaceDef(P_POST_ADMINS, "POST", "/api/admins", "新增管理员", MODULE_ADMIN, 202),
    InterfaceDef(P_PUT_ADMIN, "PUT", "/api/admins/{id}", "修改管理员（显示名）", MODULE_ADMIN, 203),
    InterfaceDef(
        P_PUT_ADMIN_ROLE, "PUT", "/api/admins/{id}/role", "改绑管理员角色", MODULE_ADMIN, 204
    ),
    InterfaceDef(
        P_POST_ADMIN_ENABLE, "POST", "/api/admins/{id}/enable", "启用管理员", MODULE_ADMIN, 205
    ),
    InterfaceDef(
        P_POST_ADMIN_DISABLE, "POST", "/api/admins/{id}/disable", "禁用管理员", MODULE_ADMIN, 206
    ),
    InterfaceDef(
        P_DELETE_ADMIN, "DELETE", "/api/admins/{id}", "删除管理员", MODULE_ADMIN, 207
    ),
    InterfaceDef(
        P_POST_ADMIN_RESET_PASSWORD,
        "POST",
        "/api/admins/{id}/reset-password",
        "重置管理员密码",
        MODULE_ADMIN,
        208,
    ),
    InterfaceDef(
        P_POST_ADMIN_UNLOCK, "POST", "/api/admins/{id}/unlock", "解锁管理员", MODULE_ADMIN, 209
    ),
    InterfaceDef(
        P_POST_ADMIN_RESET_TOTP,
        "POST",
        "/api/admins/{id}/reset-totp",
        "重置管理员 TOTP 绑定",
        MODULE_ADMIN,
        210,
    ),
    InterfaceDef(P_GET_DEVICES, "GET", "/api/devices", "查看设备列表", MODULE_DEVICE, 301),
    InterfaceDef(P_PUT_DEVICES, "PUT", "/api/devices", "修改设备信息与状态", MODULE_DEVICE, 302),
    InterfaceDef(P_DELETE_DEVICES, "DELETE", "/api/devices", "删除设备", MODULE_DEVICE, 303),
    InterfaceDef(
        P_GET_DEVICE_GROUPS, "GET", "/api/device-groups", "查看设备分组列表", MODULE_DEVICE, 304
    ),
    InterfaceDef(
        P_POST_DEVICE_GROUPS, "POST", "/api/device-groups", "新建设备分组", MODULE_DEVICE, 305
    ),
    InterfaceDef(
        P_PUT_DEVICE_GROUPS, "PUT", "/api/device-groups", "修改设备分组与成员", MODULE_DEVICE, 306
    ),
    InterfaceDef(
        P_DELETE_DEVICE_GROUPS, "DELETE", "/api/device-groups", "删除设备分组", MODULE_DEVICE, 307
    ),
    InterfaceDef(
        P_GET_ENROLLMENT_TOKENS,
        "GET",
        "/api/enrollment-tokens",
        "查看注册令牌列表",
        MODULE_DEVICE,
        308,
    ),
    InterfaceDef(
        P_POST_ENROLLMENT_TOKENS,
        "POST",
        "/api/enrollment-tokens",
        "创建注册令牌与模拟注册",
        MODULE_DEVICE,
        309,
    ),
    InterfaceDef(
        P_PUT_ENROLLMENT_TOKENS,
        "PUT",
        "/api/enrollment-tokens",
        "吊销注册令牌",
        MODULE_DEVICE,
        310,
    ),
    InterfaceDef(
        P_GET_POLICY_FIELDS,
        "GET",
        "/api/policy-fields",
        "查看策略字段目录",
        MODULE_POLICY,
        401,
    ),
    InterfaceDef(P_GET_POLICIES, "GET", "/api/policies", "查看策略列表", MODULE_POLICY, 402),
    InterfaceDef(P_POST_POLICIES, "POST", "/api/policies", "新建策略", MODULE_POLICY, 403),
    InterfaceDef(
        P_GET_POLICY, "GET", "/api/policies/{policy_id}", "查看策略详情", MODULE_POLICY, 404
    ),
    InterfaceDef(
        P_PUT_POLICY, "PUT", "/api/policies/{policy_id}", "修改策略", MODULE_POLICY, 405
    ),
    InterfaceDef(
        P_DELETE_POLICY, "DELETE", "/api/policies/{policy_id}", "删除策略", MODULE_POLICY, 406
    ),
    InterfaceDef(
        P_POST_POLICY_ENABLE,
        "POST",
        "/api/policies/{policy_id}/enable",
        "启用策略",
        MODULE_POLICY,
        407,
    ),
    InterfaceDef(
        P_POST_POLICY_DISABLE,
        "POST",
        "/api/policies/{policy_id}/disable",
        "停用策略",
        MODULE_POLICY,
        408,
    ),
    InterfaceDef(
        P_GET_POLICY_VERSIONS,
        "GET",
        "/api/policies/{policy_id}/versions",
        "查看策略版本历史",
        MODULE_POLICY,
        409,
    ),
    InterfaceDef(
        P_POST_POLICY_ASSIGNMENTS,
        "POST",
        "/api/policies/{policy_id}/assignments",
        "批量分配策略",
        MODULE_POLICY,
        410,
    ),
    InterfaceDef(
        P_DELETE_POLICY_ASSIGNMENT,
        "DELETE",
        "/api/policies/{policy_id}/assignments/{assignment_id}",
        "移除策略分配",
        MODULE_POLICY,
        411,
    ),
    InterfaceDef(
        P_GET_POLICY_CONFLICTS,
        "GET",
        "/api/policy-conflicts",
        "查看策略冲突清单",
        MODULE_POLICY,
        412,
    ),
)

_CATALOG_BY_KEY: dict[str, InterfaceDef] = {item.key: item for item in PERMISSION_CATALOG}


def all_keys() -> tuple[str, ...]:
    """全部权限键（按目录顺序）。"""
    return tuple(item.key for item in PERMISSION_CATALOG)


def ordered_keys(keys: set[str] | list[str]) -> list[str]:
    """把权限键按目录顺序排序（用于响应输出，保证顺序稳定）。"""
    key_set = set(keys)
    return [item.key for item in PERMISSION_CATALOG if item.key in key_set]


def is_known_key(key: str) -> bool:
    return key in _CATALOG_BY_KEY


def grouped() -> list[dict[str, Any]]:
    """按模块分组：`[{module, interfaces: [{key, method, path, description}]}]`。"""
    modules: list[tuple[str, list[InterfaceDef]]] = []
    for item in PERMISSION_CATALOG:
        for module_name, bucket in modules:
            if module_name == item.module:
                bucket.append(item)
                break
        else:
            modules.append((item.module, [item]))
    return [
        {
            "module": module_name,
            "interfaces": [
                {
                    "key": entry.key,
                    "method": entry.method,
                    "path": entry.path,
                    "description": entry.description,
                }
                for entry in bucket
            ],
        }
        for module_name, bucket in modules
    ]
