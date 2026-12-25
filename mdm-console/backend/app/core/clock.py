"""时间来源统一入口：业务代码一律通过 clock.now() / clock.now_ms() 取时间（测试可 monkeypatch）。

约定：DB 与内存中的 datetime 统一用 **naive UTC**（SQLite/PostgreSQL DATETIME 无时区），
对外输出统一格式化为 `YYYY-MM-DDTHH:MM:SSZ`（见 to_iso）。
"""

from __future__ import annotations

from datetime import UTC, datetime

ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def now() -> datetime:
    """当前 UTC 时间（naive）。"""
    return datetime.now(UTC).replace(tzinfo=None)


def now_ms() -> int:
    """当前 UTC 毫秒时间戳。"""
    return int(datetime.now(UTC).timestamp() * 1000)


def to_iso(value: datetime | None) -> str | None:
    """UTC datetime → `2026-12-25T10:00:00Z`；None 原样返回 None。"""
    if value is None:
        return None
    return value.strftime(ISO_FORMAT)
