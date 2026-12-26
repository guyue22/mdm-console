"""接口权限目录路由（受保护，权限键 `GET /api/permissions`）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.core.deps import require_perm
from app.core.permissions import P_GET_PERMISSIONS, grouped
from app.core.response import ok
from app.modules.system.schemas.role import PermissionGroup, PermissionInterface

router = APIRouter(tags=["permissions"])


@router.get("/api/permissions", dependencies=[Depends(require_perm(P_GET_PERMISSIONS))])
def list_permissions() -> dict[str, Any]:
    """AC-35：15 项接口权限，按模块分组（不含公开端点与基础端点）。"""
    groups = [
        PermissionGroup(
            module=entry["module"],
            interfaces=[PermissionInterface(**item) for item in entry["interfaces"]],
        )
        for entry in grouped()
    ]
    return ok(groups)
