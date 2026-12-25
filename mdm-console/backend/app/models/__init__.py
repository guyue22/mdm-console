"""SQLAlchemy 2.0 模型：Role / RolePermission / AdminUser / AuditLog（见 spec §7）。

约定：时间列一律 naive UTC，由应用写入（clock.now()），不用数据库方言函数。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.models.enums import AdminStatus

__all__ = [
    "AdminStatus",
    "AdminUser",
    "AuditLog",
    "Base",
    "Role",
    "RolePermission",
]


class Base(DeclarativeBase):
    pass


class Role(Base):
    """角色：内置标志位识别（is_builtin/is_admin/is_default），不依赖名称。"""

    __tablename__ = "role"
    __table_args__ = (UniqueConstraint("name", name="uq_role_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class RolePermission(Base):
    """角色 ↔ 接口权限键（多对多；复合主键 role_id + permission_key）。"""

    __tablename__ = "role_permission"
    __table_args__ = (
        Index("ix_role_permission_permission_key", "permission_key"),
    )

    role_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("role.id", ondelete="CASCADE", name="fk_role_permission_role_id"),
        primary_key=True,
    )
    permission_key: Mapped[str] = mapped_column(String(80), primary_key=True)


class AdminUser(Base):
    """管理员账号：单角色（role_id），口令 Argon2id 哈希，TOTP 密钥 AES-GCM 密文。"""

    __tablename__ = "admin_user"
    __table_args__ = (
        UniqueConstraint("username", name="uq_admin_user_username"),
        Index("ix_admin_user_role_id", "role_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(50), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("role.id", name="fk_admin_user_role_id"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default=AdminStatus.ACTIVE)
    totp_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_bound_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_totp_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    auth_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AuditLog(Base):
    """审计日志（仅追加；detail 只写原因码，绝不写密码/信封/密钥/验证码）。"""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_created_at", "created_at"),
        Index("ix_audit_log_actor_username", "actor_username"),
        Index("ix_audit_log_action", "action"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_type: Mapped[str] = mapped_column(String(10), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_username: Mapped[str | None] = mapped_column(String(50), nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result: Mapped[str] = mapped_column(String(10), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
