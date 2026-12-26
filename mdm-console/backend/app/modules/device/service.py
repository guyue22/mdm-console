"""002/003 设备域业务服务：注册令牌、设备注册（真实/模拟唯一共用）、主数据、分组与心跳。

事务边界：一个动作一个事务；注册事务原子完成「令牌校验→used_count+1→设备落库→预绑分组写入」。
审计沿用 `app.audit.record()` 独立 Session，detail 只记非敏感字段，绝不写明文令牌或哈希。
003 心跳：只写 `last_seen_at`（元数据有变更时才刷新 4 个元数据列与 `updated_at`），
在线状态一律由 `presence.is_online()` 派生，不落库、不缓存。
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import audit
from app.core import clock
from app.core.config import get_settings
from app.core.exceptions import (
    CODE_BUSINESS,
    CODE_CONFLICT,
    CODE_NOT_FOUND,
    CODE_VALIDATION,
    MSG_DEVICE_GROUP_MEMBER_NOT_FOUND,
    MSG_DEVICE_GROUP_NAME_EXISTS,
    MSG_DEVICE_GROUP_NOT_FOUND,
    MSG_DEVICE_ID_EXISTS,
    MSG_DEVICE_NOT_FOUND,
    MSG_DEVICE_NOT_HEARTBEATABLE,
    MSG_DEVICE_RETIRED,
    MSG_ENROLLMENT_TOKEN_INVALID,
    MSG_ENROLLMENT_TOKEN_NOT_FOUND,
    MSG_GROUP_HAS_DEVICES,
    MSG_INVALID_RULE_JSON,
    MSG_TOKEN_NAME_EXISTS,
    MSG_VALIDATION,
    AppError,
)
from app.models import (
    AdminUser,
    Device,
    DeviceGroup,
    DeviceGroupMember,
    EnrollmentToken,
    EnrollmentTokenGroup,
)
from app.models.enums import (
    ActorType,
    AuditAction,
    AuditTargetType,
    DeviceStatus,
    EnrollmentTokenStatus,
    PolicyTargetType,
)
from app.modules.device.device_auth import generate_token, hash_token
from app.modules.device.presence import is_online
from app.modules.device.schemas import (
    RULE_JSON_MAX_BYTES,
    DeviceGroupCreateRequest,
    DeviceGroupItem,
    DeviceGroupUpdateRequest,
    DeviceItem,
    DeviceMetadata,
    DevicePortalMeResponse,
    DeviceRegistrationResult,
    EnrollmentTokenCreateRequest,
    EnrollmentTokenCreateResult,
    EnrollmentTokenItem,
    HeartbeatRequest,
    HeartbeatResult,
    SimulateRegisterRequest,
    UpdateDeviceRequest,
)


# --------------------------------------------------------------------------- #
# 视图组装与派生状态
# --------------------------------------------------------------------------- #
def token_status(row: EnrollmentToken, now: datetime | None = None) -> EnrollmentTokenStatus:
    """派生状态：REVOKED > EXHAUSTED > EXPIRED > ACTIVE。"""
    current = now or clock.now()
    if row.revoked_at is not None:
        return EnrollmentTokenStatus.REVOKED
    if row.used_count >= row.max_uses:
        return EnrollmentTokenStatus.EXHAUSTED
    if current >= row.expires_at:
        return EnrollmentTokenStatus.EXPIRED
    return EnrollmentTokenStatus.ACTIVE


def _token_group_ids(db: Session, token_id: int) -> list[int]:
    return sorted(
        db.scalars(
            select(EnrollmentTokenGroup.group_id).where(EnrollmentTokenGroup.token_id == token_id)
        ).all()
    )


def _device_group_ids(db: Session, device_pk: int) -> list[int]:
    return sorted(
        db.scalars(
            select(DeviceGroupMember.group_id).where(DeviceGroupMember.device_id == device_pk)
        ).all()
    )


def token_item(db: Session, row: EnrollmentToken) -> EnrollmentTokenItem:
    return EnrollmentTokenItem(
        id=row.id,
        name=row.name,
        status=token_status(row),
        expires_at=clock.to_iso(row.expires_at) or "",
        max_uses=row.max_uses,
        used_count=row.used_count,
        revoked_at=clock.to_iso(row.revoked_at),
        group_ids=_token_group_ids(db, row.id),
        created_by=row.created_by,
        created_at=clock.to_iso(row.created_at) or "",
    )


def device_item(row: Device) -> DeviceItem:
    return DeviceItem(
        id=row.id,
        device_id=row.device_id,
        serial=row.serial,
        brand=row.brand,
        model=row.model,
        android_version=row.android_version,
        api_level=row.api_level,
        rom=row.rom,
        security_patch_level=row.security_patch_level,
        status=DeviceStatus(row.status),
        department=row.department,
        owner=row.owner,
        location=row.location,
        asset_no=row.asset_no,
        registered_at=clock.to_iso(row.registered_at) or "",
        last_seen_at=clock.to_iso(row.last_seen_at),
        online=is_online(row.last_seen_at),
        created_at=clock.to_iso(row.created_at) or "",
        updated_at=clock.to_iso(row.updated_at) or "",
    )


def portal_me(db: Session, row: Device) -> DevicePortalMeResponse:
    return DevicePortalMeResponse(
        device_id=row.device_id,
        serial=row.serial,
        brand=row.brand,
        model=row.model,
        android_version=row.android_version,
        api_level=row.api_level,
        rom=row.rom,
        security_patch_level=row.security_patch_level,
        status=DeviceStatus(row.status),
        department=row.department,
        owner=row.owner,
        location=row.location,
        asset_no=row.asset_no,
        registered_at=clock.to_iso(row.registered_at) or "",
        last_seen_at=clock.to_iso(row.last_seen_at),
        online=is_online(row.last_seen_at),
        created_at=clock.to_iso(row.created_at) or "",
        updated_at=clock.to_iso(row.updated_at) or "",
        group_ids=_device_group_ids(db, row.id),
    )


def _group_item(db: Session, row: DeviceGroup, member_count: int) -> DeviceGroupItem:
    return DeviceGroupItem(
        id=row.id,
        name=row.name,
        description=row.description,
        rule_json=row.rule_json,
        member_count=member_count,
        created_by=row.created_by,
        created_at=clock.to_iso(row.created_at) or "",
        updated_at=clock.to_iso(row.updated_at) or "",
    )


def _member_counts(db: Session, group_ids: list[int] | None = None) -> dict[int, int]:
    stmt = select(DeviceGroupMember.group_id, func.count(DeviceGroupMember.device_id)).group_by(
        DeviceGroupMember.group_id
    )
    if group_ids is not None:
        stmt = stmt.where(DeviceGroupMember.group_id.in_(group_ids))
    return {int(gid): int(count) for gid, count in db.execute(stmt).all()}


def _validate_group_ids(db: Session, group_ids: list[int]) -> list[int]:
    unique = sorted(set(group_ids))
    if not unique:
        return []
    found = set(db.scalars(select(DeviceGroup.id).where(DeviceGroup.id.in_(unique))).all())
    if len(found) != len(unique):
        raise AppError(
            CODE_VALIDATION,
            MSG_VALIDATION,
            422,
            {"errors": [{"field": "groupIds", "message": "分组不存在"}]},
        )
    return unique


def _validate_rule_json(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value.encode("utf-8")) > RULE_JSON_MAX_BYTES:
        raise AppError(
            CODE_VALIDATION,
            MSG_VALIDATION,
            422,
            {"errors": [{"field": "ruleJson", "message": MSG_INVALID_RULE_JSON}]},
        )
    try:
        json.loads(value)
    except (ValueError, TypeError):
        raise AppError(
            CODE_VALIDATION,
            MSG_VALIDATION,
            422,
            {"errors": [{"field": "ruleJson", "message": MSG_INVALID_RULE_JSON}]},
        ) from None
    return value


def _get_device(db: Session, device_pk: int) -> Device:
    row = db.get(Device, device_pk)
    if row is None:
        raise AppError(CODE_NOT_FOUND, MSG_DEVICE_NOT_FOUND, 404)
    return row


def _get_group(db: Session, group_id: int) -> DeviceGroup:
    row = db.get(DeviceGroup, group_id)
    if row is None:
        raise AppError(CODE_NOT_FOUND, MSG_DEVICE_GROUP_NOT_FOUND, 404)
    return row


def _get_token(db: Session, token_id: int) -> EnrollmentToken:
    row = db.get(EnrollmentToken, token_id)
    if row is None:
        raise AppError(CODE_NOT_FOUND, MSG_ENROLLMENT_TOKEN_NOT_FOUND, 404)
    return row


# --------------------------------------------------------------------------- #
# 注册令牌管理（AC-01~AC-10）
# --------------------------------------------------------------------------- #
def create_enrollment_token(
    db: Session,
    payload: EnrollmentTokenCreateRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> EnrollmentTokenCreateResult:
    dup = db.scalar(select(EnrollmentToken.id).where(EnrollmentToken.name == payload.name))
    if dup is not None:
        raise AppError(CODE_CONFLICT, MSG_TOKEN_NAME_EXISTS, 409)
    group_ids = _validate_group_ids(db, payload.group_ids or [])
    now = clock.now()
    plaintext = generate_token()
    row = EnrollmentToken(
        name=payload.name,
        token_hash=hash_token(plaintext),
        expires_at=now + timedelta(minutes=payload.expires_in_minutes),
        max_uses=payload.max_uses,
        used_count=0,
        revoked_at=None,
        created_by=actor.id,
        created_at=now,
    )
    db.add(row)
    db.flush()
    for gid in group_ids:
        db.add(EnrollmentTokenGroup(token_id=row.id, group_id=gid))
    db.commit()
    db.refresh(row)

    audit.record(
        session_factory,
        action=AuditAction.ENROLLMENT_TOKEN_CREATE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.ENROLLMENT_TOKEN,
        target_id=str(row.id),
        detail=audit.describe(
            name=row.name,
            expiresInMinutes=payload.expires_in_minutes,
            maxUses=row.max_uses,
            groupIds=group_ids,
        ),
        ip=ip,
    )
    return EnrollmentTokenCreateResult(
        **token_item(db, row).model_dump(),
        token=plaintext,
    )


def list_enrollment_tokens(db: Session) -> list[EnrollmentTokenItem]:
    rows = db.scalars(select(EnrollmentToken).order_by(EnrollmentToken.id.asc())).all()
    return [token_item(db, row) for row in rows]


def revoke_enrollment_token(
    db: Session,
    token_id: int,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> EnrollmentTokenItem:
    row = _get_token(db, token_id)
    if row.revoked_at is None:
        row.revoked_at = clock.now()
        db.commit()
        db.refresh(row)
        audit.record(
            session_factory,
            action=AuditAction.ENROLLMENT_TOKEN_REVOKE,
            actor_type=ActorType.ADMIN,
            actor_id=actor.id,
            actor_username=actor.username,
            target_type=AuditTargetType.ENROLLMENT_TOKEN,
            target_id=str(row.id),
            detail=audit.describe(name=row.name, status=EnrollmentTokenStatus.REVOKED),
            ip=ip,
        )
    return token_item(db, row)


# --------------------------------------------------------------------------- #
# 设备注册（真实与模拟唯一共用服务，AC-11~AC-20 / AC-37~AC-39）
# --------------------------------------------------------------------------- #
def register_device(
    db: Session,
    metadata: DeviceMetadata,
    *,
    enrollment_token: str | None = None,
    enrollment_token_id: int | None = None,
    session_factory: sessionmaker[Session],
    ip: str | None,
    actor: AdminUser | None = None,
) -> DeviceRegistrationResult:
    """真实注册传 `enrollment_token` 明文；模拟注册传 `enrollment_token_id`。

    两者共用同一事务：令牌状态校验 → used_count+1 → 设备落库/ACTIVE 设备换发令牌 →
    预绑分组幂等写入成员表。DISABLED/RETIRED 设备占用 deviceId，仍拒绝重复注册（409/1005）。
    """
    if (enrollment_token is None) == (enrollment_token_id is None):
        raise ValueError("必须且只能提供 enrollment_token 或 enrollment_token_id 之一")

    now = clock.now()
    if enrollment_token is not None:
        token_hash = hash_token(enrollment_token)
        row = db.scalar(select(EnrollmentToken).where(EnrollmentToken.token_hash == token_hash))
    else:
        row = db.get(EnrollmentToken, enrollment_token_id)
        if row is None:
            raise AppError(CODE_NOT_FOUND, MSG_ENROLLMENT_TOKEN_NOT_FOUND, 404)

    if row is None or token_status(row, now) != EnrollmentTokenStatus.ACTIVE:
        raise AppError(CODE_BUSINESS, MSG_ENROLLMENT_TOKEN_INVALID, 400)

    existing = db.scalar(select(Device).where(Device.device_id == metadata.device_id))
    if existing is not None and existing.status != DeviceStatus.ACTIVE:
        raise AppError(CODE_CONFLICT, MSG_DEVICE_ID_EXISTS, 409)

    device_token = generate_token()
    token_hash = hash_token(device_token)
    prebound_group_ids = _token_group_ids(db, row.id)
    re_enrolled = existing is not None
    row.used_count += 1

    try:
        if existing is not None:
            device = existing
            device.device_token_hash = token_hash
            device.registered_at = now
            device.updated_at = now
            # 仅按非空字段刷新元数据，省略的字段保留原值
            for field in (
                "serial",
                "brand",
                "model",
                "android_version",
                "api_level",
                "rom",
                "security_patch_level",
            ):
                value = getattr(metadata, field)
                if value is not None:
                    setattr(device, field, value)
            db.flush()
            current_groups = set(_device_group_ids(db, device.id))
        else:
            device = Device(
                device_id=metadata.device_id,
                device_token_hash=token_hash,
                serial=metadata.serial,
                brand=metadata.brand,
                model=metadata.model,
                android_version=metadata.android_version,
                api_level=metadata.api_level,
                rom=metadata.rom,
                security_patch_level=metadata.security_patch_level,
                status=DeviceStatus.ACTIVE,
                registered_at=now,
                created_at=now,
                updated_at=now,
            )
            db.add(device)
            db.flush()
            current_groups = set()
        for gid in prebound_group_ids:
            if gid not in current_groups:
                db.add(DeviceGroupMember(device_id=device.id, group_id=gid, joined_at=now))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(CODE_CONFLICT, MSG_DEVICE_ID_EXISTS, 409) from None
    except Exception:
        db.rollback()
        raise

    final_group_ids = _device_group_ids(db, device.id)
    # 审计独立会话：actor_type=DEVICE（真实）/ ADMIN（模拟）；actor_id 保持 001 的 Integer 列
    audit_actor_type = ActorType.DEVICE if actor is None else ActorType.ADMIN
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_REGISTER,
        actor_type=audit_actor_type,
        actor_id=device.id if actor is None else actor.id,
        actor_username=None if actor is None else actor.username,
        target_type=AuditTargetType.DEVICE,
        target_id=device.device_id[:64],
        detail=audit.describe(
            deviceId=device.device_id,
            groupIds=final_group_ids,
            tokenId=row.id,
            simulated=actor is not None,
            reEnrolled=re_enrolled,
        ),
        ip=ip,
    )
    return DeviceRegistrationResult(
        device_id=device.device_id,
        device_token=device_token,
        group_ids=final_group_ids,
        status=DeviceStatus.ACTIVE,
        registered_at=clock.to_iso(now) or "",
    )


def simulate_register(
    db: Session,
    token_id: int,
    payload: SimulateRegisterRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> DeviceRegistrationResult:
    """生成模拟 deviceId（未传时）并委托 `register_device()`，保证与真实注册完全一致。"""
    _get_token(db, token_id)
    resolved_id = payload.device_id
    if resolved_id is None:
        for _ in range(10):
            candidate = f"SIM-{secrets.token_hex(6).upper()}"
            if db.scalar(select(Device.id).where(Device.device_id == candidate)) is None:
                resolved_id = candidate
                break
        else:
            raise AppError(CODE_BUSINESS, MSG_DEVICE_ID_EXISTS, 400)
    metadata = DeviceMetadata(
        device_id=resolved_id,
        serial=None,
        brand=payload.brand,
        model=payload.model,
        android_version=payload.android_version,
        api_level=payload.api_level,
        rom=payload.rom,
        security_patch_level=payload.security_patch_level,
    )
    return register_device(
        db,
        metadata,
        enrollment_token_id=token_id,
        session_factory=session_factory,
        ip=ip,
        actor=actor,
    )


# --------------------------------------------------------------------------- #
# 设备主数据（AC-21~AC-28）
# --------------------------------------------------------------------------- #
def list_devices(
    db: Session,
    *,
    page: int,
    size: int,
    keyword: str | None,
    group_id: int | None,
    status: DeviceStatus | None,
    online: bool | None = None,
) -> dict[str, object]:
    conditions = []
    if keyword:
        pattern = keyword
        conditions.append(
            or_(
                Device.device_id.icontains(pattern, autoescape=True),
                Device.serial.icontains(pattern, autoescape=True),
                Device.brand.icontains(pattern, autoescape=True),
                Device.model.icontains(pattern, autoescape=True),
                Device.asset_no.icontains(pattern, autoescape=True),
            )
        )
    if status is not None:
        conditions.append(Device.status == str(status))
    if group_id is not None:
        conditions.append(
            Device.id.in_(
                select(DeviceGroupMember.device_id).where(DeviceGroupMember.group_id == group_id)
            )
        )
    if online is not None:
        # 与 presence.is_online() 同一口径（闭区间）：last_seen_at >= now - TTL 即在线
        cutoff = clock.now() - timedelta(seconds=get_settings().HEARTBEAT_ONLINE_TTL_SECONDS)
        if online:
            conditions.append(Device.last_seen_at.is_not(None))
            conditions.append(Device.last_seen_at >= cutoff)
        else:
            conditions.append(
                or_(Device.last_seen_at.is_(None), Device.last_seen_at < cutoff)
            )

    count_stmt = select(func.count()).select_from(Device)
    list_stmt = select(Device).order_by(Device.id.asc())
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        list_stmt = list_stmt.where(condition)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(list_stmt.offset((page - 1) * size).limit(size)).all()
    return {
        "items": [device_item(row) for row in rows],
        "total": total,
        "page": page,
        "size": size,
    }


def update_device(
    db: Session,
    device_pk: int,
    payload: UpdateDeviceRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> DeviceItem:
    row = _get_device(db, device_pk)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(row, key, value)
    row.updated_at = clock.now()
    db.commit()
    db.refresh(row)
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_UPDATE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE,
        target_id=row.device_id[:64],
        detail=audit.describe(deviceId=row.device_id, fields=sorted(changes)),
        ip=ip,
    )
    return device_item(row)


def set_device_status(
    db: Session,
    device_pk: int,
    target: DeviceStatus,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> DeviceItem:
    """禁用/启用/退役：禁用与退役立即吊销令牌；启用不恢复旧令牌；退役后不可再启用。"""
    row = _get_device(db, device_pk)
    current = DeviceStatus(row.status)
    if target == DeviceStatus.ACTIVE and current == DeviceStatus.RETIRED:
        raise AppError(CODE_BUSINESS, MSG_DEVICE_RETIRED, 400)
    if target == DeviceStatus.DISABLED and current == DeviceStatus.RETIRED:
        raise AppError(CODE_BUSINESS, MSG_DEVICE_RETIRED, 400)

    action = {
        DeviceStatus.ACTIVE: AuditAction.DEVICE_ENABLE,
        DeviceStatus.DISABLED: AuditAction.DEVICE_DISABLE,
        DeviceStatus.RETIRED: AuditAction.DEVICE_RETIRE,
    }[target]
    row.status = str(target)
    # 令牌轮换为未知哈希：禁用/退役即时吊销，启用同样不恢复旧令牌
    row.device_token_hash = hash_token(generate_token())
    row.updated_at = clock.now()
    db.commit()
    db.refresh(row)
    audit.record(
        session_factory,
        action=action,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE,
        target_id=row.device_id[:64],
        detail=audit.describe(deviceId=row.device_id, fromStatus=current, toStatus=target),
        ip=ip,
    )
    return device_item(row)


def delete_device(
    db: Session,
    device_pk: int,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> None:
    row = _get_device(db, device_pk)
    device_id = row.device_id
    db.execute(delete(DeviceGroupMember).where(DeviceGroupMember.device_id == row.id))
    # 004 AC-27：同一事务内清理指向该设备的策略分配（局部 import 避免模块级循环依赖）
    from app.modules.policy.service import cleanup_policy_assignments_for_targets

    cleanup_policy_assignments_for_targets(db, PolicyTargetType.DEVICE, [row.id])
    db.delete(row)
    db.commit()
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_DELETE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE,
        target_id=device_id[:64],
        detail=audit.describe(deviceId=device_id),
        ip=ip,
    )


# --------------------------------------------------------------------------- #
# 003 心跳与模拟心跳（AC-01~AC-10 / AC-17~AC-24 / AC-31~AC-34）
# --------------------------------------------------------------------------- #
#: 心跳可上报的元数据字段（模型属性名 → 审计 detail 中的 camelCase 字段名）
HEARTBEAT_FIELDS: tuple[tuple[str, str], ...] = (
    ("android_version", "androidVersion"),
    ("api_level", "apiLevel"),
    ("rom", "rom"),
    ("security_patch_level", "securityPatchLevel"),
)


def _metadata_audit_detail(
    device: Device, changes: dict[str, dict[str, object]], simulated: bool
) -> str:
    """构造 `DEVICE_METADATA_CHANGED` 的 detail（AC-21：始终合法 JSON 且 ≤ 列上限）。

    正常保留 `changes` 前后值；若序列化后超过 `audit.DETAIL_MAX_LEN`（001 `audit_log.detail`
    的 `VARCHAR(500)` 上限，不改列），退化为只含变更字段名的紧凑 JSON（`truncated=true`），
    仍只写 1 条审计；`audit.record()` 的截断仅作最后防线。
    """
    detail: dict[str, object] = {"deviceId": device.device_id, "changes": changes}
    if simulated:
        detail["simulated"] = True
    text = json.dumps(detail, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= audit.DETAIL_MAX_LEN:
        return text

    degraded: dict[str, object] = {
        "deviceId": device.device_id,
        "changed": sorted(changes),
    }
    if simulated:
        degraded["simulated"] = True
    degraded["truncated"] = True
    return json.dumps(degraded, ensure_ascii=False, separators=(",", ":"))


def heartbeat(
    db: Session,
    device: Device,
    payload: HeartbeatRequest | None,
    *,
    session_factory: sessionmaker[Session],
    ip: str | None,
    simulated: bool = False,
) -> HeartbeatResult:
    """真实心跳与模拟心跳唯一共用实现（AC-01~AC-24）。

    - 恒写 `last_seen_at = now`（高频写入，不刷新 `updated_at`）；
    - 仅 `payload.model_fields_set` 中出现且非 null 的字段参与比较（显式 null 等同未传）；
    - 至少一个字段变化才更新元数据列 + `updated_at = now`，并写 1 条 `DEVICE_METADATA_CHANGED`；
    - 心跳本身不逐条审计；detail 只含 deviceId / changes / simulated，绝不含令牌或哈希；
    - 审计 detail 恒为合法 JSON 且 ≤ `audit_log.detail` 列上限（超长退化为仅字段名，见 helper）。
    """
    now = clock.now()
    changes: dict[str, dict[str, object]] = {}
    if payload is not None:
        for field, camel in HEARTBEAT_FIELDS:
            if field not in payload.model_fields_set:
                continue
            new_value = getattr(payload, field)
            if new_value is None:
                continue
            old_value = getattr(device, field)
            if old_value == new_value:
                continue
            changes[camel] = {"from": old_value, "to": new_value}
            setattr(device, field, new_value)
    if changes:
        device.updated_at = now
    device.last_seen_at = now
    db.commit()
    db.refresh(device)

    if changes:
        audit.record(
            session_factory,
            action=AuditAction.DEVICE_METADATA_CHANGED,
            actor_type=ActorType.DEVICE,
            actor_id=device.id,
            target_type=AuditTargetType.DEVICE,
            target_id=device.device_id[:64],
            detail=_metadata_audit_detail(device, changes, simulated),
            ip=ip,
        )

    return HeartbeatResult(
        server_time=clock.to_iso(now) or "",
        next_heartbeat_seconds=get_settings().HEARTBEAT_INTERVAL_SECONDS,
        last_seen_at=clock.to_iso(device.last_seen_at) or "",
        metadata_changed=bool(changes),
    )


def simulate_heartbeat(
    db: Session,
    device_pk: int,
    payload: HeartbeatRequest | None,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> HeartbeatResult:
    """管理端模拟心跳（AC-31~AC-34）：仅 ACTIVE 设备可模拟，复用 `heartbeat()`。

    `actor` 仅作调用契约对称（权限已由路由 `PUT /api/devices` 校验）；
    审计主体按 003 spec §5 仍为 `actor_type=DEVICE`、`actor_id=device.id`，`detail.simulated=true`。
    """
    row = _get_device(db, device_pk)
    if DeviceStatus(row.status) != DeviceStatus.ACTIVE:
        raise AppError(CODE_BUSINESS, MSG_DEVICE_NOT_HEARTBEATABLE, 400)
    return heartbeat(
        db,
        row,
        payload,
        session_factory=session_factory,
        ip=ip,
        simulated=True,
    )


# --------------------------------------------------------------------------- #
# 分组与成员（AC-29~AC-36）
# --------------------------------------------------------------------------- #
def list_device_groups(db: Session, *, keyword: str | None) -> list[DeviceGroupItem]:
    stmt = select(DeviceGroup).order_by(DeviceGroup.id.asc())
    if keyword:
        stmt = stmt.where(
            or_(
                DeviceGroup.name.icontains(keyword, autoescape=True),
                DeviceGroup.description.icontains(keyword, autoescape=True),
            )
        )
    rows = db.scalars(stmt).all()
    counts = _member_counts(db, [row.id for row in rows])
    return [_group_item(db, row, counts.get(row.id, 0)) for row in rows]


def create_device_group(
    db: Session,
    payload: DeviceGroupCreateRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> DeviceGroupItem:
    if db.scalar(select(DeviceGroup.id).where(DeviceGroup.name == payload.name)) is not None:
        raise AppError(CODE_CONFLICT, MSG_DEVICE_GROUP_NAME_EXISTS, 409)
    rule_json = _validate_rule_json(payload.rule_json)
    now = clock.now()
    row = DeviceGroup(
        name=payload.name,
        description=payload.description,
        rule_json=rule_json,
        created_by=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_GROUP_CREATE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE_GROUP,
        target_id=str(row.id),
        detail=audit.describe(name=row.name, hasRuleJson=rule_json is not None),
        ip=ip,
    )
    return _group_item(db, row, 0)


def update_device_group(
    db: Session,
    group_id: int,
    payload: DeviceGroupUpdateRequest,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> DeviceGroupItem:
    row = _get_group(db, group_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        dup = db.scalar(
            select(DeviceGroup.id).where(
                DeviceGroup.name == changes["name"], DeviceGroup.id != row.id
            )
        )
        if dup is not None:
            raise AppError(CODE_CONFLICT, MSG_DEVICE_GROUP_NAME_EXISTS, 409)
    if "rule_json" in changes:
        changes["rule_json"] = _validate_rule_json(changes["rule_json"])
    for key, value in changes.items():
        setattr(row, key, value)
    row.updated_at = clock.now()
    db.commit()
    db.refresh(row)
    count = _member_counts(db, [row.id]).get(row.id, 0)
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_GROUP_UPDATE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE_GROUP,
        target_id=str(row.id),
        detail=audit.describe(name=row.name, fields=sorted(changes)),
        ip=ip,
    )
    return _group_item(db, row, count)


def delete_device_group(
    db: Session,
    group_id: int,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> None:
    row = _get_group(db, group_id)
    if _member_counts(db, [row.id]).get(row.id, 0) > 0:
        raise AppError(CODE_BUSINESS, MSG_GROUP_HAS_DEVICES, 400)
    name = row.name
    db.execute(delete(EnrollmentTokenGroup).where(EnrollmentTokenGroup.group_id == row.id))
    # 004 AC-27：同一事务内清理指向该分组的策略分配（局部 import 避免模块级循环依赖）
    from app.modules.policy.service import cleanup_policy_assignments_for_targets

    cleanup_policy_assignments_for_targets(db, PolicyTargetType.GROUP, [row.id])
    db.delete(row)
    db.commit()
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_GROUP_DELETE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE_GROUP,
        target_id=str(group_id),
        detail=audit.describe(name=name),
        ip=ip,
    )


def add_group_members(
    db: Session,
    group_id: int,
    device_ids: list[int],
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> dict[str, object]:
    _get_group(db, group_id)
    unique_ids = sorted(set(device_ids))
    if unique_ids:
        found = set(db.scalars(select(Device.id).where(Device.id.in_(unique_ids))).all())
        if len(found) != len(unique_ids):
            raise AppError(CODE_NOT_FOUND, MSG_DEVICE_NOT_FOUND, 404)
    existing = set(
        db.scalars(
            select(DeviceGroupMember.device_id).where(DeviceGroupMember.group_id == group_id)
        ).all()
    )
    now = clock.now()
    to_add = [did for did in unique_ids if did not in existing]
    for did in to_add:
        db.add(DeviceGroupMember(device_id=did, group_id=group_id, joined_at=now))
    db.commit()
    total = len(existing) + len(to_add)
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_GROUP_MEMBER_ADD,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE_GROUP,
        target_id=str(group_id),
        detail=audit.describe(groupId=group_id, added=len(to_add), total=total),
        ip=ip,
    )
    return {"groupId": group_id, "added": len(to_add), "memberCount": total}


def remove_group_member(
    db: Session,
    group_id: int,
    device_pk: int,
    *,
    actor: AdminUser,
    session_factory: sessionmaker[Session],
    ip: str | None,
) -> dict[str, object]:
    _get_group(db, group_id)
    member = db.get(DeviceGroupMember, (device_pk, group_id))
    if member is None:
        raise AppError(CODE_NOT_FOUND, MSG_DEVICE_GROUP_MEMBER_NOT_FOUND, 404)
    db.delete(member)
    db.commit()
    audit.record(
        session_factory,
        action=AuditAction.DEVICE_GROUP_MEMBER_REMOVE,
        actor_type=ActorType.ADMIN,
        actor_id=actor.id,
        actor_username=actor.username,
        target_type=AuditTargetType.DEVICE_GROUP,
        target_id=str(group_id),
        detail=audit.describe(groupId=group_id, deviceId=device_pk, removed=1),
        ip=ip,
    )
    return {"groupId": group_id, "deviceId": device_pk, "removed": True}
