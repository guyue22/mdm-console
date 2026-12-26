"""设备域路由聚合器：设备端独立鉴权 router + 管理端 RBAC router 集合。

（放在 `api/__init__.py` 而非 `api.py`，避免与 `api/` 包同名被遮蔽。）
"""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.device.api import device_portal, devices, groups, tokens

device_portal_router: APIRouter = device_portal.router
management_routers: tuple[APIRouter, ...] = (devices.router, groups.router, tokens.router)

__all__ = ["device_portal_router", "management_routers"]
