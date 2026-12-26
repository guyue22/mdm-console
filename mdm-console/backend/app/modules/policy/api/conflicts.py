"""004 管理端策略冲突清单路由（1 个端点，读时实时计算）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_perm
from app.core.permissions import P_GET_POLICY_CONFLICTS
from app.core.response import ok
from app.modules.policy import conflicts

router = APIRouter(tags=["policy-conflicts"])

_perm_conflicts = require_perm(P_GET_POLICY_CONFLICTS)


@router.get("/api/policy-conflicts", dependencies=[Depends(_perm_conflicts)])
def list_policy_conflicts(
    db: Annotated[Session, Depends(get_db)],
    policy_id: Annotated[int | None, Query(ge=1, alias="policyId")] = None,
) -> dict[str, Any]:
    """AC-28~AC-36：冲突清单（仅 ACTIVE 策略；可按 policyId 过滤；无分页）。"""
    return ok(conflicts.compute_conflicts(db, policy_id=policy_id))
