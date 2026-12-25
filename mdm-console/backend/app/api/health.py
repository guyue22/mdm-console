"""健康检查（公开端点，不进权限目录）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.core.response import ok

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health() -> dict[str, Any]:
    return ok({"status": "ok"})
