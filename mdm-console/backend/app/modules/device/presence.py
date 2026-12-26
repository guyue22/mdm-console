"""003 在线状态派生（唯一入口）：纯函数，不落库、不缓存、不依赖后台任务。

口径（spec §4.1）：`online = last_seen_at is not None 且 now - last_seen_at <= TTL`（闭区间）。
所有读取点（`device_item()` / `portal_me()` / `list_devices()` 过滤 / `heartbeat()` 响应）
一律调用本模块，禁止在别处手写时间比较，也禁止把结果写回数据库或进程内缓存。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core import clock
from app.core.config import get_settings


def is_online(last_seen_at: datetime | None, now: datetime | None = None) -> bool:
    """AC-11~AC-13：从未心跳（NULL）恒为离线；`now - last_seen_at == TTL` 仍视为在线。"""
    if last_seen_at is None:
        return False
    current = now or clock.now()
    ttl = timedelta(seconds=get_settings().HEARTBEAT_ONLINE_TTL_SECONDS)
    return current - last_seen_at <= ttl
