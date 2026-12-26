"""策略域路由聚合器：策略字段/CRUD/版本/分配 + 冲突清单（`api/__init__.py` 而非 `api.py`）。"""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.policy.api import conflicts, policies

routers: tuple[APIRouter, ...] = (policies.router, conflicts.router)

__all__ = ["routers"]
