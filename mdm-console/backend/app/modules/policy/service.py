"""004 策略域业务服务：字段目录、策略 CRUD、版本快照、状态机、分配、兼容提示与清理联动。

事务边界：一个动作一个事务；创建与每次成功 PUT 都在同一事务内写 `policy_version` 快照。
审计沿用 `app.audit.record()` 独立会话（`actor_type=ADMIN`、`target_type=POLICY`、
`target_id=str(policy.id)`），
detail 只记策略 id/name/version/字段名/目标摘要，绝不写敏感内容。
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.core import clock
from app.core.exceptions import (
    CODE_BUSINESS,
    CODE_CONFLICT,
    CODE_NOT_FOUND,
    CODE_VALIDATION,
    MSG_DEVICE_GROUP_NOT_FOUND,
    MSG_DEVICE_NOT_FOUND,
    MSG_POLICY_ASSIGNMENT_NOT_FOUND,
    MSG_POLICY_BAD_TRANSITION,
    MSG_POLICY_NAME_EXISTS,
    MSG_POLICY_NOT_FOUND,
    AppError,
)
from app.models import (
    AdminUser,
    Device,
    DeviceGroup,
    DeviceGroupMember,
    Policy,
    PolicyAssignment,
    PolicyVersion,
)
from app.models.enums import (
    ActorType,
    AuditAction,
    AuditTargetType,
    PolicyStatus,
    PolicyTargetType,
)
from app.modules.policy import conflicts
from app.modules.policy.policy_fields import (
    POLICY_FIELDS,
    dump_body,
    fields_catalog,
    validate_policy_body,
)
from app.modules.policy.schemas import (
    PolicyAssignmentItem,
    PolicyAssignmentsAddRequest,
    PolicyCreateRequest,
    PolicyDetail,
    PolicyFieldItem,
    PolicyFieldList,
    PolicyFieldWarningItem,
    PolicyListItem,
    PolicyUpdateRequest,
    PolicyVersionItem,
    PolicyVersionList,
)

WARNING_SAMPLE_LIMIT = 5
AUDIT_TARGET_ID_LIMIT = 10


# --------------------------------------------------------------------------- #
# 查询与视图组装
# --------------------------------------------------------------------------- #
def _get_policy(db: Session, policy_id: int) -> Policy:
    row = db.get(Policy, policy_id)
    if row is None:
        raise AppError(CODE_NOT_FOUND, MSG_POLICY_NOT_FOUND, 404)
    return row


def _usernames(db: Session, admin_ids: set[int]) -> dict[int, str]:
    if not admin_ids:
        return {}
    rows = db.execute(
        select(AdminUser.id, AdminUser.username).where(AdminUser.id.in_(sorted(admin_ids)))
    ).all()
    return {int(row.id): row.username for row in rows}


def list_policy_fields() -> PolicyFieldList:
    """AC-01：9 个字段元数据（顺序同 spec §2.1）。"""
    return PolicyFieldList(items=[PolicyFieldItem(**item) for item in fields_catalog()])


def _assignment_rows(db: Session, policy_id: int) -> list[PolicyAssignment]:
    return list(
        db.scalars(
            select(PolicyAssignment)
            .where(PolicyAssignment.policy_id == policy_id)
            .order_by(PolicyAssignment.id.asc())
        ).all()
    )


def _assignment_items(
    db: Session, rows: list[PolicyAssignment]
) -> list[PolicyAssignmentItem]:
    group_ids = sorted(
        {row.target_id for row in rows if row.target_type == str(PolicyTargetType.GROUP)}
    )
    device_pks = sorted(
        {row.target_id for row in rows if row.target_type == str(PolicyTargetType.DEVICE)}
    )
    group_names = (
        {
            int(row.id): row.name
            for row in db.execute(
                select(DeviceGroup.id, DeviceGroup.name).where(DeviceGroup.id.in_(group_ids))
            ).all()
        }
        if group_ids
        else {}
    )
    device_names = (
        {
            int(row.id): row.device_id
            for row in db.execute(
                select(Device.id, Device.device_id).where(Device.id.in_(device_pks))
            ).all()
        }
        if device_pks
        else {}
    )
    items: list[PolicyAssignmentItem] = []
    for row in rows:
        target_type = PolicyTargetType(row.target_type)
        names = group_names if target_type == PolicyTargetType.GROUP else device_names
        items.append(
            PolicyAssignmentItem(
                id=row.id,
                target_type=target_type,
                target_id=row.target_id,
                target_name=names.get(row.target_id, ""),
            )
        )
    return items


def field_warnings(
    db: Session, policy: Policy, assignment_rows: list[PolicyAssignment]
) -> list[PolicyFieldWarningItem]:
    """AC-37~AC-40：命中设备中 `api_level` 非空且 `< 字段.minApiLevel` 的兼容提示（不阻断）。"""
    body: dict[str, Any] = json.loads(policy.body_json)
    if not body or not assignment_rows:
        return []

    group_ids = sorted(
        {
            row.target_id
            for row in assignment_rows
            if row.target_type == str(PolicyTargetType.GROUP)
        }
    )
    device_pks = {
        row.target_id
        for row in assignment_rows
        if row.target_type == str(PolicyTargetType.DEVICE)
    }
    if group_ids:
        device_pks |= set(
            db.scalars(
                select(DeviceGroupMember.device_id).where(
                    DeviceGroupMember.group_id.in_(group_ids)
                )
            ).all()
        )
    if not device_pks:
        return []

    rows = db.execute(
        select(Device.id, Device.device_id, Device.api_level).where(
            Device.id.in_(sorted(device_pks))
        )
    ).all()
    warnings: list[PolicyFieldWarningItem] = []
    for meta in POLICY_FIELDS:
        if meta.key not in body:
            continue
        low_devices = sorted(
            row.device_id
            for row in rows
            if row.api_level is not None and int(row.api_level) < meta.min_api_level
        )
        if not low_devices:
            continue
        warnings.append(
            PolicyFieldWarningItem(
                field=meta.key,
                min_api_level=meta.min_api_level,
                affected_device_count=len(low_devices),
                sample_devices=low_devices[:WARNING_SAMPLE_LIMIT],
            )
        )
    return warnings


def _detail(db: Session, row: Policy) -> PolicyDetail:
    assignment_rows = _assignment_rows(db, row.id)
    return PolicyDetail(
        id=row.id,
        name=row.name,
        description=row.description,
        priority=row.priority,
        status=PolicyStatus(row.status),
        version=row.version,
        body=json.loads(row.body_json),
        assignments=_assignment_items(db, assignment_rows),
        field_warnings=field_warnings(db, row, assignment_rows),
        conflict_count=int(conflicts.compute_conflicts(db, policy_id=row.id)["total"]),
        created_by_username=_usernames(db, {row.created_by}).get(row.created_by),
        created_at=clock.to_iso(row.created_at) or "",
        updated_at=clock.to_iso(row.updated_at) or "",
    )


def get_policy_detail(db: Session, policy_id: int) -> PolicyDetail:
    """AC-09：详情（含 body、assignments、fieldWarnings、conflictCount）。"""
    return _detail(db, _get_policy(db, policy_id))


def list_policies(
    db: Session,
    *,
    page: int,
    size: int,
    keyword: str | None,
    status: PolicyStatus | None,
) -> dict[str, Any]:
    """AC-08：分页 + keyword（name/description）+ status 筛选。"""
    conditions = []
    if keyword:
        conditions.append(
            or_(
                Policy.name.icontains(keyword, autoescape=True),
                Policy.description.icontains(keyword, autoescape=True),
            )
        )
    if status is not None:
        conditions.append(Policy.status == str(status))

    count_stmt = select(func.count()).select_from(Policy)
    list_stmt = select(Policy).order_by(Policy.id.asc())
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        list_stmt = list_stmt.where(condition)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(list_stmt.offset((page - 1) * size).limit(size)).all()
    ids = [row.id for row in rows]
    counts: dict[int, int] = {}
    if ids:
        counts = {
            int(policy_id): int(count)
            for policy_id, count in db.execute(
                select(PolicyAssignment.policy_id, func.count(PolicyAssignment.id))
                .where(PolicyAssignment.policy_id.in_(ids))
                .group_by(PolicyAssignment.policy_id)
            ).all()
        }
    items = [
        PolicyListItem(
            id=row.id,
            name=row.name,
            description=row.description,
            priority=row.priority,
            status=PolicyStatus(row.status),
            version=row.version,
            field_count=len(json.loads(row.body_json)),
            assignment_count=counts.get(row.id, 0),
            updated_at=clock.to_iso(row.updated_at) or "",
        )
        for row in rows
    ]
    return {"items": items, "total": total, "page": page, "size": size}


def list_versions(db: Session, policy_id: int) -> PolicyVersionList:
    """版本历史（倒序）：每项含该版本完整快照。"""
    row = _get_policy(db, policy_id)
    rows = db.scalars(
        select(PolicyVersion)
        .where(PolicyVersion.policy_id == row.id)
        .order_by(PolicyVersion.version.desc())
    ).all()
    usernames = _usernames(db, {item.created_by for item in rows})
    return PolicyVersionList(
        items=[
            PolicyVersionItem(
                version=item.version,
                name=item.name,
                description=item.description,
                priority=item.priority,
                body=json.loads(item.body_json),
                created_by_username=usernames.get(item.created_by),
                created_at=clock.to_iso(item.created_at) or "",
            )
            for item in rows
        ]
    )


# --------------------------------------------------------------------------- #
# 策略 CRUD 与版本快照（AC-02~AC-13）
# --------------------------------------------------------------------------- #
def create_policy(
    db: Session,
    payload: PolicyCreateRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> PolicyDetail:
    """AC-02/AC-03/AC-07：创建即写 `version=1` 快照，初始状态 DRAFT。"""
    if db.scalar(select(Policy.id).where(Policy.name == payload.name)) is not None:
        raise AppError(CODE_CONFLICT, MSG_POLICY_NAME_EXISTS, 409)
    body_json = dump_body(validate_policy_body(payload.body))
    now = clock.now()
    row = Policy(
        name=payload.name,
        description=payload.description,
        priority=payload.priority,
        status=str(PolicyStatus.DRAFT),
        version=1,
        body_json=body_json,
        created_by=actor.id,
        updated_by=actor.id,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(row)
        db.flush()
        db.add(
            PolicyVersion(
                policy_id=row.id,
                version=1,
                name=row.name,
                description=row.description,
                priority=row.priority,
                body_json=body_json,
                created_by=actor.id,
                created_at=now,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(CODE_CONFLICT, MSG_POLICY_NAME_EXISTS, 409) from None
    db.refresh(row)
    audit.record(
        session_factory,
        action=AuditAction.POLICY_CREATE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.POLICY,
        target_id=str(row.id),
        detail=audit.describe(name=row.name, priority=row.priority, version=row.version),
        ip=ip,
    )
    return _detail(db, row)


def update_policy(
    db: Session,
    policy_id: int,
    payload: PolicyUpdateRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> PolicyDetail:
    """AC-10~AC-12：部分更新；每次成功调用（含 `{}` / 值未变）都 `version+1` 并追加快照。"""
    row = _get_policy(db, policy_id)
    changes: dict[str, Any] = payload.model_dump(exclude_unset=True)
    for field in ("name", "priority", "body"):
        if field in changes and changes[field] is None:
            changes.pop(field)
    if "name" in changes:
        dup = db.scalar(
            select(Policy.id).where(Policy.name == changes["name"], Policy.id != row.id)
        )
        if dup is not None:
            raise AppError(CODE_CONFLICT, MSG_POLICY_NAME_EXISTS, 409)

    changed_fields = sorted(changes)
    if "body" in changes:
        changes["body_json"] = dump_body(validate_policy_body(changes.pop("body")))

    now = clock.now()
    for key, value in changes.items():
        setattr(row, key, value)
    row.version += 1
    row.updated_by = actor.id
    row.updated_at = now
    try:
        db.flush()
        db.add(
            PolicyVersion(
                policy_id=row.id,
                version=row.version,
                name=row.name,
                description=row.description,
                priority=row.priority,
                body_json=row.body_json,
                created_by=actor.id,
                created_at=now,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(CODE_CONFLICT, MSG_POLICY_NAME_EXISTS, 409) from None
    db.refresh(row)
    audit.record(
        session_factory,
        action=AuditAction.POLICY_UPDATE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.POLICY,
        target_id=str(row.id),
        detail=audit.describe(
            name=row.name,
            version=row.version,
            fields=",".join(changed_fields),
        ),
        ip=ip,
    )
    return _detail(db, row)


def delete_policy(
    db: Session,
    policy_id: int,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> None:
    """删除策略：同事务级联清理分配与版本快照。"""
    row = _get_policy(db, policy_id)
    name, version = row.name, row.version
    db.execute(delete(PolicyAssignment).where(PolicyAssignment.policy_id == row.id))
    db.execute(delete(PolicyVersion).where(PolicyVersion.policy_id == row.id))
    db.delete(row)
    db.commit()
    audit.record(
        session_factory,
        action=AuditAction.POLICY_DELETE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.POLICY,
        target_id=str(policy_id),
        detail=audit.describe(name=name, version=version),
        ip=ip,
    )


# --------------------------------------------------------------------------- #
# 状态机（AC-14~AC-16、AC-19~AC-20）
# --------------------------------------------------------------------------- #
def set_policy_status(
    db: Session,
    policy_id: int,
    target: PolicyStatus,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> PolicyDetail:
    """DRAFT→ACTIVE / ACTIVE→DISABLED / DISABLED→ACTIVE；同态幂等（不审计不升版本）。"""
    row = _get_policy(db, policy_id)
    current = PolicyStatus(row.status)
    if current == target:
        return _detail(db, row)

    allowed: dict[PolicyStatus, tuple[PolicyStatus, ...]] = {
        PolicyStatus.ACTIVE: (PolicyStatus.DRAFT, PolicyStatus.DISABLED),
        PolicyStatus.DISABLED: (PolicyStatus.ACTIVE,),
    }
    if current not in allowed.get(target, ()):
        raise AppError(CODE_BUSINESS, MSG_POLICY_BAD_TRANSITION, 400)

    row.status = str(target)
    row.updated_by = actor.id
    row.updated_at = clock.now()
    db.commit()
    db.refresh(row)
    action = (
        AuditAction.POLICY_ENABLE
        if target == PolicyStatus.ACTIVE
        else AuditAction.POLICY_DISABLE
    )
    audit.record(
        session_factory,
        action=action,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.POLICY,
        target_id=str(row.id),
        detail=audit.describe(name=row.name, fromStatus=current, toStatus=target),
        ip=ip,
    )
    return _detail(db, row)


# --------------------------------------------------------------------------- #
# 分配（AC-21~AC-26）
# --------------------------------------------------------------------------- #
def _resolve_target_type(value: str) -> PolicyTargetType:
    try:
        return PolicyTargetType(value)
    except ValueError:
        message = "targetType 必须为 GROUP 或 DEVICE"
        raise AppError(
            CODE_VALIDATION,
            message,
            422,
            {"errors": [{"field": "targetType", "message": message}]},
        ) from None


def add_assignments(
    db: Session,
    policy_id: int,
    payload: PolicyAssignmentsAddRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> list[PolicyAssignmentItem]:
    """AC-21~AC-23：批量分配（去重 + 幂等）；有新增才写 1 条 `POLICY_ASSIGN` 审计。"""
    row = _get_policy(db, policy_id)
    target_type = _resolve_target_type(payload.target_type)
    target_ids = sorted(set(int(item) for item in payload.target_ids))
    if not target_ids:
        message = "targetIds 不能为空"
        raise AppError(
            CODE_VALIDATION,
            message,
            422,
            {"errors": [{"field": "targetIds", "message": message}]},
        )

    if target_type == PolicyTargetType.GROUP:
        found = set(
            db.scalars(select(DeviceGroup.id).where(DeviceGroup.id.in_(target_ids))).all()
        )
        if len(found) != len(target_ids):
            raise AppError(CODE_NOT_FOUND, MSG_DEVICE_GROUP_NOT_FOUND, 404)
    else:
        found = set(db.scalars(select(Device.id).where(Device.id.in_(target_ids))).all())
        if len(found) != len(target_ids):
            raise AppError(CODE_NOT_FOUND, MSG_DEVICE_NOT_FOUND, 404)

    already = set(
        db.scalars(
            select(PolicyAssignment.target_id).where(
                PolicyAssignment.policy_id == row.id,
                PolicyAssignment.target_type == str(target_type),
            )
        ).all()
    )
    new_ids = [target_id for target_id in target_ids if target_id not in already]
    now = clock.now()
    for target_id in new_ids:
        db.add(
            PolicyAssignment(
                policy_id=row.id,
                target_type=str(target_type),
                target_id=target_id,
                assigned_by=actor.id,
                assigned_at=now,
            )
        )
    db.commit()
    if new_ids:
        preview = ",".join(str(item) for item in new_ids[:AUDIT_TARGET_ID_LIMIT])
        audit.record(
            session_factory,
            action=AuditAction.POLICY_ASSIGN,
            actor_type=ActorType.ADMIN,
            actor_id=actor.id,
            actor_username=actor.username,
            target_type=AuditTargetType.POLICY,
            target_id=str(row.id),
            detail=audit.describe(
                policyId=row.id,
                name=row.name,
                targetType=str(target_type),
                targetIds=preview,
                count=len(new_ids),
            ),
            ip=ip,
        )
    return _assignment_items(db, _assignment_rows(db, row.id))


def remove_assignment(
    db: Session,
    policy_id: int,
    assignment_id: int,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> None:
    """AC-24/AC-26：移除分配；不存在或不属于该策略 → 404/1004。"""
    row = _get_policy(db, policy_id)
    assignment = db.get(PolicyAssignment, assignment_id)
    if assignment is None or assignment.policy_id != row.id:
        raise AppError(CODE_NOT_FOUND, MSG_POLICY_ASSIGNMENT_NOT_FOUND, 404)
    target_type, target_id = assignment.target_type, assignment.target_id
    db.delete(assignment)
    db.commit()
    audit.record(
        session_factory,
        action=AuditAction.POLICY_UNASSIGN,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.POLICY,
        target_id=str(row.id),
        detail=audit.describe(
            policyId=row.id,
            name=row.name,
            targetType=target_type,
            targetId=target_id,
        ),
        ip=ip,
    )


# --------------------------------------------------------------------------- #
# 002 删除联动清理（AC-27）
# --------------------------------------------------------------------------- #
def cleanup_policy_assignments_for_targets(
    db: Session, target_type: str | PolicyTargetType, target_ids: list[int]
) -> int:
    """删除分组/设备时在同一事务内清理指向该目标的分配（由 002 删除逻辑调用）。"""
    ids = sorted({int(item) for item in target_ids})
    if not ids:
        return 0
    result = db.execute(
        delete(PolicyAssignment).where(
            PolicyAssignment.target_type == str(target_type),
            PolicyAssignment.target_id.in_(ids),
        )
    )
    return int(result.rowcount or 0)
