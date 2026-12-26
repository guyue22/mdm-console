"""004 管理端策略路由（11 个端点，权限键取自 core/permissions.py 常量）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db, require_perm
from app.core.permissions import (
    P_DELETE_POLICY,
    P_DELETE_POLICY_ASSIGNMENT,
    P_GET_POLICIES,
    P_GET_POLICY,
    P_GET_POLICY_FIELDS,
    P_GET_POLICY_VERSIONS,
    P_POST_POLICIES,
    P_POST_POLICY_ASSIGNMENTS,
    P_POST_POLICY_DISABLE,
    P_POST_POLICY_ENABLE,
    P_PUT_POLICY,
)
from app.core.response import ok
from app.models import AdminUser
from app.models.enums import PolicyStatus
from app.modules.policy import service
from app.modules.policy.schemas import (
    PolicyAssignmentItem,
    PolicyAssignmentsAddRequest,
    PolicyCreateRequest,
    PolicyDetail,
    PolicyFieldList,
    PolicyUpdateRequest,
    PolicyVersionList,
)

router = APIRouter(tags=["policies"])

_perm_fields = require_perm(P_GET_POLICY_FIELDS)
_perm_list = require_perm(P_GET_POLICIES)
_perm_post = require_perm(P_POST_POLICIES)
_perm_get = require_perm(P_GET_POLICY)
_perm_put = require_perm(P_PUT_POLICY)
_perm_delete = require_perm(P_DELETE_POLICY)
_perm_enable = require_perm(P_POST_POLICY_ENABLE)
_perm_disable = require_perm(P_POST_POLICY_DISABLE)
_perm_versions = require_perm(P_GET_POLICY_VERSIONS)
_perm_assign = require_perm(P_POST_POLICY_ASSIGNMENTS)
_perm_unassign = require_perm(P_DELETE_POLICY_ASSIGNMENT)


@router.get("/api/policy-fields", dependencies=[Depends(_perm_fields)])
def list_policy_fields() -> dict[str, Any]:
    """AC-01：策略字段目录（9 项，顺序同 spec §2.1）。"""
    result: PolicyFieldList = service.list_policy_fields()
    return ok(result)


@router.get("/api/policies", dependencies=[Depends(_perm_list)])
def list_policies(
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    keyword: Annotated[str | None, Query(max_length=50)] = None,
    status: PolicyStatus | None = None,
) -> dict[str, Any]:
    """AC-08：分页 + keyword（name/description）+ status 筛选。"""
    return ok(
        service.list_policies(db, page=page, size=size, keyword=keyword, status=status)
    )


@router.post("/api/policies")
def create_policy(
    request: Request,
    payload: PolicyCreateRequest,
    admin: Annotated[AdminUser, Depends(_perm_post)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-02~AC-07：创建策略（DRAFT、version=1、写 v1 快照）。"""
    detail: PolicyDetail = service.create_policy(
        db,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(detail)


@router.get("/api/policies/{policy_id}", dependencies=[Depends(_perm_get)])
def get_policy(
    db: Annotated[Session, Depends(get_db)],
    policy_id: int,
) -> dict[str, Any]:
    """AC-09：策略详情（body/assignments/fieldWarnings/conflictCount）。"""
    detail: PolicyDetail = service.get_policy_detail(db, policy_id)
    return ok(detail)


@router.put("/api/policies/{policy_id}")
def update_policy(
    request: Request,
    policy_id: int,
    payload: PolicyUpdateRequest,
    admin: Annotated[AdminUser, Depends(_perm_put)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-10~AC-12：部分更新；每次成功 PUT 都 version+1 并追加快照。"""
    detail: PolicyDetail = service.update_policy(
        db,
        policy_id,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(detail)


@router.delete("/api/policies/{policy_id}")
def delete_policy(
    request: Request,
    policy_id: int,
    admin: Annotated[AdminUser, Depends(_perm_delete)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """删除策略（级联清理分配与版本快照）。"""
    service.delete_policy(
        db,
        policy_id,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(None)


@router.post("/api/policies/{policy_id}/enable")
def enable_policy(
    request: Request,
    policy_id: int,
    admin: Annotated[AdminUser, Depends(_perm_enable)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-14/AC-15/AC-16：DRAFT/DISABLED → ACTIVE；同态幂等。"""
    detail: PolicyDetail = service.set_policy_status(
        db,
        policy_id,
        PolicyStatus.ACTIVE,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(detail)


@router.post("/api/policies/{policy_id}/disable")
def disable_policy(
    request: Request,
    policy_id: int,
    admin: Annotated[AdminUser, Depends(_perm_disable)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-14/AC-15/AC-16：ACTIVE → DISABLED；DRAFT 直接 disable → 400/1006。"""
    detail: PolicyDetail = service.set_policy_status(
        db,
        policy_id,
        PolicyStatus.DISABLED,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(detail)


@router.get("/api/policies/{policy_id}/versions", dependencies=[Depends(_perm_versions)])
def list_policy_versions(
    db: Annotated[Session, Depends(get_db)],
    policy_id: int,
) -> dict[str, Any]:
    """版本历史（倒序，含每个版本完整快照）。"""
    result: PolicyVersionList = service.list_versions(db, policy_id)
    return ok(result)


@router.post("/api/policies/{policy_id}/assignments")
def add_policy_assignments(
    request: Request,
    policy_id: int,
    payload: PolicyAssignmentsAddRequest,
    admin: Annotated[AdminUser, Depends(_perm_assign)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-21~AC-23：批量分配（GROUP/DEVICE，去重 + 幂等），返回完整 assignments 数组。"""
    items: list[PolicyAssignmentItem] = service.add_assignments(
        db,
        policy_id,
        payload,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(items)


@router.delete("/api/policies/{policy_id}/assignments/{assignment_id}")
def remove_policy_assignment(
    request: Request,
    policy_id: int,
    assignment_id: int,
    admin: Annotated[AdminUser, Depends(_perm_unassign)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """AC-24/AC-26：移除分配；不存在或不属于该策略 → 404/1004。"""
    service.remove_assignment(
        db,
        policy_id,
        assignment_id,
        actor=admin,
        session_factory=request.app.state.session_factory,
        ip=client_ip(request),
    )
    return ok(None)
