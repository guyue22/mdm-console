"""004 策略字段目录（单一事实来源）：字段元数据、`body` 严格校验与严格度排序。

- 字段顺序与 `specs/004-policy-conflicts/spec.md` §2.1 一致；`GET /api/policy-fields`
  输出与 `validate_policy_body()` 共用 `POLICY_FIELDS`，禁止在别处硬编码字段清单。
- 类型严格：bool 字段只接受 JSON boolean；int 字段拒绝 bool / float / str 且在范围内。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import (
    CODE_VALIDATION,
    MSG_POLICY_BODY_EMPTY,
    MSG_POLICY_BODY_UNKNOWN_FIELD,
    AppError,
)

POLICY_BODY_MAX_BYTES = 4096

#: 严格方向（导出给前端展示；裁定排序见 `strictness_rank()`）
STRICTNESS_TRUE = "trueStricter"  # bool：true 更严格
STRICTNESS_LARGER = "largerStricter"  # int：数值大更严格
STRICTNESS_SMALLER = "smallerStricter"  # int：数值小更严格


@dataclass(frozen=True)
class PolicyFieldMeta:
    key: str
    label: str
    type: str  # "bool" | "int"
    min_api_level: int
    strictness: str
    constraints: dict[str, Any]  # int: {min,max,unit}; bool: {}


POLICY_FIELDS: tuple[PolicyFieldMeta, ...] = (
    PolicyFieldMeta("cameraDisabled", "禁用相机", "bool", 21, STRICTNESS_TRUE, {}),
    PolicyFieldMeta("bluetoothDisabled", "禁用蓝牙", "bool", 21, STRICTNESS_TRUE, {}),
    PolicyFieldMeta("usbDebuggingDisabled", "禁用 USB 调试", "bool", 21, STRICTNESS_TRUE, {}),
    PolicyFieldMeta(
        "installUnknownSourcesDisabled", "禁止安装未知来源应用", "bool", 21, STRICTNESS_TRUE, {}
    ),
    PolicyFieldMeta("wifiDisabled", "禁用 Wi-Fi", "bool", 21, STRICTNESS_TRUE, {}),
    PolicyFieldMeta(
        "screenLockTimeoutSeconds",
        "锁屏超时（秒）",
        "int",
        23,
        STRICTNESS_SMALLER,
        {"min": 15, "max": 3600, "unit": "秒"},
    ),
    PolicyFieldMeta(
        "passwordMinLength",
        "密码最小长度",
        "int",
        21,
        STRICTNESS_LARGER,
        {"min": 4, "max": 16, "unit": "位"},
    ),
    PolicyFieldMeta("storageEncryptionRequired", "要求存储加密", "bool", 23, STRICTNESS_TRUE, {}),
    PolicyFieldMeta("screenCaptureDisabled", "禁止截屏", "bool", 21, STRICTNESS_TRUE, {}),
)

FIELDS_BY_KEY: dict[str, PolicyFieldMeta] = {meta.key: meta for meta in POLICY_FIELDS}
FIELD_ORDER: dict[str, int] = {meta.key: index for index, meta in enumerate(POLICY_FIELDS)}


def _body_error(message: str, field: str = "body") -> AppError:
    """422/1001：顶层 message 放具体原因（与 002 `MSG_INVALID_RULE_JSON` 口径一致），
    `data.errors` 保留同内容便于机读。"""
    return AppError(
        CODE_VALIDATION,
        message,
        422,
        {"errors": [{"field": field, "message": message}]},
    )


def fields_catalog() -> list[dict[str, Any]]:
    """`GET /api/policy-fields` 的 9 项元数据（顺序稳定，与 §2.1 一致）。"""
    return [
        {
            "key": meta.key,
            "label": meta.label,
            "type": meta.type,
            "min_api_level": meta.min_api_level,
            "strictness": meta.strictness,
            "constraints": dict(meta.constraints),
        }
        for meta in POLICY_FIELDS
    ]


def dump_body(body: dict[str, bool | int]) -> str:
    """规范化序列化（字段按元数据顺序重排、紧凑无空格、保留中文）。"""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def validate_policy_body(body: Any) -> dict[str, bool | int]:
    """严格白名单校验并返回按元数据顺序重排的规范 dict（AC-04~AC-06）。

    - 非对象 / `{}` / 未知 key / 类型错误 / 越界 / 序列化后 > 4096 字节 → 422/1001。
    - bool 字段只接受 `isinstance(v, bool)`；int 字段拒绝 bool、float、str。
    """
    if not isinstance(body, dict):
        raise _body_error("策略体必须为 JSON 对象")
    if not body:
        raise _body_error(MSG_POLICY_BODY_EMPTY)
    if any(not isinstance(key, str) or key not in FIELDS_BY_KEY for key in body):
        raise _body_error(MSG_POLICY_BODY_UNKNOWN_FIELD)

    cleaned: dict[str, bool | int] = {}
    for meta in POLICY_FIELDS:
        if meta.key not in body:
            continue
        value = body[meta.key]
        if meta.type == "bool":
            if not isinstance(value, bool):
                raise _body_error(f"{meta.key} 必须为布尔值", f"body.{meta.key}")
            cleaned[meta.key] = value
            continue
        if isinstance(value, bool) or not isinstance(value, int):
            raise _body_error(f"{meta.key} 必须为整数", f"body.{meta.key}")
        low, high = int(meta.constraints["min"]), int(meta.constraints["max"])
        if value < low or value > high:
            raise _body_error(f"{meta.key} 必须在 {low}~{high} 之间", f"body.{meta.key}")
        cleaned[meta.key] = value

    if len(dump_body(cleaned).encode("utf-8")) > POLICY_BODY_MAX_BYTES:
        raise _body_error(f"策略体序列化后不得超过 {POLICY_BODY_MAX_BYTES} 字节")
    return cleaned


def strictness_rank(field: str, value: bool | int) -> int:
    """严格度排序键（数值越大越严格）：bool → true 更严格；int 按方向单调。"""
    meta = FIELDS_BY_KEY[field]
    if meta.strictness == STRICTNESS_TRUE:
        return 1 if value else 0
    if meta.strictness == STRICTNESS_LARGER:
        return int(value)
    return -int(value)
