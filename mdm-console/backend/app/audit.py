"""审计写入（唯一入口）：独立 Session、独立事务，任何异常只记日志、绝不阻断主流程。

安全红线：`detail` 只写简短原因码/说明（如 `reason=BAD_CREDENTIALS`），
禁止写入密码、信封原文、解密后密码、验证码、TOTP 密钥、token、私钥。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core import clock
from app.models import AuditLog
from app.models.enums import ActorType, AuditAction, AuditResult

logger = logging.getLogger(__name__)

DETAIL_MAX_LEN = 500


def record(
    session_factory: sessionmaker[Session],
    *,
    action: str | AuditAction,
    actor_type: str | ActorType,
    actor_id: int | None = None,
    actor_username: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    result: str | AuditResult = AuditResult.SUCCESS,
    detail: str | None = None,
    ip: str | None = None,
) -> None:
    """写入一条审计记录；失败只记日志（不抛、不回滚业务事务）。"""
    try:
        safe_detail = detail[:DETAIL_MAX_LEN] if detail else None
        with session_factory() as session:
            session.add(
                AuditLog(
                    actor_type=str(actor_type),
                    actor_id=actor_id,
                    actor_username=actor_username,
                    action=str(action),
                    target_type=target_type,
                    target_id=target_id,
                    result=str(result),
                    detail=safe_detail,
                    ip=ip,
                    created_at=clock.now(),
                )
            )
            session.commit()
    except Exception:
        logger.exception("audit write failed: action=%s", action)


def describe(**fields: Any) -> str:
    """把 kv 拼成 `k=v; k=v` 的 detail 文本（值中不允许包含敏感内容，调用方保证）。"""
    return "; ".join(f"{key}={value}" for key, value in fields.items() if value is not None)
