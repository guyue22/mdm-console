"""004 冲突检测：读时实时计算，不落冲突表、不缓存（每次请求按当前策略/分配/设备/成员实时求值）。

口径（spec §4.5~§4.8 / plan §1.4）：
1. 仅 `ACTIVE` 策略参与；设备命中 = GROUP 分配经 `device_group_member` 展开 ∪ DEVICE 直挂，
   按 `(device_pk, policy_id)` 去重（同策略多路径命中只计一次）。
2. 对每台设备 × 每个字段收集命中策略的取值；不同取值 ≥2 才构成冲突。
3. 字段级聚合：`values` 列出参与该字段冲突的全部策略与取值，按 `priority` 降序、
   同 `priority` 按严格度降序（`policy_fields.strictness_rank`），`preferredPolicyId` = 首位。
4. `policyId` 过滤：仍基于全量 ACTIVE 命中计算字段冲突（`values` 保持完整），
   只保留涉及该策略的字段项（该策略为字段取值方且在该设备上有冲突），
   设备计数与设备列表 = 命中该策略且在该字段上与其他策略取值不同的设备。
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import CODE_NOT_FOUND, MSG_POLICY_NOT_FOUND, AppError
from app.models import Device, DeviceGroupMember, Policy, PolicyAssignment
from app.models.enums import PolicyStatus, PolicyTargetType
from app.modules.policy.policy_fields import FIELD_ORDER, strictness_rank
from app.modules.policy.schemas import ConflictItem, ConflictValue

#: `affectedDevices` 最多返回的设备数（超出截断并置 `devicesTruncated=true`）
AFFECTED_DEVICES_LIMIT = 50


def compute_conflicts(db: Session, policy_id: int | None = None) -> dict[str, Any]:
    """返回 `{items: [ConflictItem...], total}`（`total == len(items)`）。"""
    if policy_id is not None and db.get(Policy, policy_id) is None:
        raise AppError(CODE_NOT_FOUND, MSG_POLICY_NOT_FOUND, 404)

    active = list(
        db.scalars(
            select(Policy)
            .where(Policy.status == str(PolicyStatus.ACTIVE))
            .order_by(Policy.id.asc())
        ).all()
    )
    if len(active) < 2:
        return {"items": [], "total": 0}

    active_by_id = {policy.id: policy for policy in active}
    bodies: dict[int, dict[str, Any]] = {
        policy.id: json.loads(policy.body_json) for policy in active
    }

    assignments = db.execute(
        select(
            PolicyAssignment.policy_id,
            PolicyAssignment.target_type,
            PolicyAssignment.target_id,
        ).where(PolicyAssignment.policy_id.in_(list(active_by_id)))
    ).all()

    group_to_policies: dict[int, set[int]] = {}
    device_hits: dict[int, set[int]] = {}
    for assigned_policy_id, target_type, target_id in assignments:
        if target_type == str(PolicyTargetType.GROUP):
            group_to_policies.setdefault(int(target_id), set()).add(int(assigned_policy_id))
        else:
            device_hits.setdefault(int(target_id), set()).add(int(assigned_policy_id))

    if group_to_policies:
        member_rows = db.execute(
            select(DeviceGroupMember.group_id, DeviceGroupMember.device_id).where(
                DeviceGroupMember.group_id.in_(list(group_to_policies))
            )
        ).all()
        for group_id, device_pk in member_rows:
            device_hits.setdefault(int(device_pk), set()).update(group_to_policies[int(group_id)])

    if not device_hits:
        return {"items": [], "total": 0}

    device_names: dict[int, str] = {
        int(row.id): row.device_id
        for row in db.execute(
            select(Device.id, Device.device_id).where(Device.id.in_(list(device_hits)))
        ).all()
    }

    # field -> {device_pk: {policy_id: value}}（仅收录该设备上取值 ≥2 的字段）
    conflicts_by_field: dict[str, dict[int, dict[int, bool | int]]] = {}
    involved_policies: dict[str, set[int]] = {}
    for device_pk, hit_policies in device_hits.items():
        if device_pk not in device_names:
            continue
        per_field: dict[str, dict[int, bool | int]] = {}
        for pid in hit_policies:
            for field_key, value in bodies[pid].items():
                per_field.setdefault(field_key, {})[pid] = value
        for field_key, mapping in per_field.items():
            if len(set(mapping.values())) < 2:
                continue
            conflicts_by_field.setdefault(field_key, {})[device_pk] = mapping
            involved_policies.setdefault(field_key, set()).update(mapping)

    items: list[ConflictItem] = []
    for field_key, device_map in conflicts_by_field.items():
        if field_key not in FIELD_ORDER:
            continue
        involved = involved_policies[field_key]
        if policy_id is not None and policy_id not in involved:
            continue

        ordered = sorted(
            involved,
            key=lambda pid: (
                -active_by_id[pid].priority,
                -strictness_rank(field_key, bodies[pid][field_key]),
                pid,
            ),
        )
        if policy_id is not None:
            affected_pks = [pk for pk, mapping in device_map.items() if policy_id in mapping]
        else:
            affected_pks = list(device_map)
        if not affected_pks:
            continue

        affected_names = sorted(device_names[pk] for pk in affected_pks)
        items.append(
            ConflictItem(
                field=field_key,
                values=[
                    ConflictValue(
                        policy_id=pid,
                        policy_name=active_by_id[pid].name,
                        priority=active_by_id[pid].priority,
                        value=bodies[pid][field_key],
                    )
                    for pid in ordered
                ],
                preferred_policy_id=ordered[0],
                affected_device_count=len(affected_names),
                affected_devices=affected_names[:AFFECTED_DEVICES_LIMIT],
                devices_truncated=len(affected_names) > AFFECTED_DEVICES_LIMIT,
            )
        )

    items.sort(key=lambda item: (-item.affected_device_count, FIELD_ORDER[item.field]))
    return {"items": items, "total": len(items)}
