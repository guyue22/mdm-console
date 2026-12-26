"""SQLAlchemy 2.0 模型：001 认证/RBAC + 002 设备注册与分组 + 004 策略（见各 spec 数据模型章）。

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
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.models.enums import AdminStatus, DeviceStatus, PolicyStatus

__all__ = [
    "AdminStatus",
    "AdminUser",
    "AuditLog",
    "Base",
    "Device",
    "DeviceGroup",
    "DeviceGroupMember",
    "DeviceStatus",
    "EnrollmentToken",
    "EnrollmentTokenGroup",
    "Policy",
    "PolicyAssignment",
    "PolicyStatus",
    "PolicyVersion",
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


class EnrollmentToken(Base):
    """注册令牌：只存 sha256(明文)，明文仅创建响应返回一次（见 002 spec §2.1）。"""

    __tablename__ = "enrollment_token"
    __table_args__ = (
        UniqueConstraint("name", name="uq_enrollment_token_name"),
        UniqueConstraint("token_hash", name="uq_enrollment_token_token_hash"),
        Index("ix_enrollment_token_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_user.id", name="fk_enrollment_token_created_by"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class DeviceGroup(Base):
    """设备分组：rule_json 仅保存合法 JSON，本轮只存不解释（见 002 spec §2.2）。"""

    __tablename__ = "device_group"
    __table_args__ = (
        UniqueConstraint("name", name="uq_device_group_name"),
        Index("ix_device_group_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    rule_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_user.id", name="fk_device_group_created_by"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Device(Base):
    """设备主数据：只存 sha256(deviceToken)，last_seen_at 由 003 写入（见 002 spec §2.3）。"""

    __tablename__ = "device"
    __table_args__ = (
        UniqueConstraint("device_id", name="uq_device_device_id"),
        UniqueConstraint("device_token_hash", name="uq_device_device_token_hash"),
        Index("ix_device_status", "status"),
        Index("ix_device_registered_at", "registered_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(128), nullable=False)
    device_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    serial: Mapped[str | None] = mapped_column(String(128), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    android_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    api_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rom: Mapped[str | None] = mapped_column(String(64), nullable=True)
    security_patch_level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=DeviceStatus.ACTIVE)
    department: Mapped[str | None] = mapped_column(String(64), nullable=True)
    owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)
    asset_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class EnrollmentTokenGroup(Base):
    """注册令牌 ↔ 预绑分组（复合主键）。"""

    __tablename__ = "enrollment_token_group"
    __table_args__ = ()

    token_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "enrollment_token.id", ondelete="CASCADE", name="fk_enrollment_token_group_token_id"
        ),
        primary_key=True,
    )
    group_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "device_group.id", ondelete="CASCADE", name="fk_enrollment_token_group_group_id"
        ),
        primary_key=True,
    )


class DeviceGroupMember(Base):
    """设备 ↔ 分组多对多成员（复合主键）。"""

    __tablename__ = "device_group_member"
    __table_args__ = (Index("ix_device_group_member_group_id", "group_id"),)

    device_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("device.id", ondelete="CASCADE", name="fk_device_group_member_device_id"),
        primary_key=True,
    )
    group_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("device_group.id", ondelete="CASCADE", name="fk_device_group_member_group_id"),
        primary_key=True,
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Policy(Base):
    """004 策略：body_json 为白名单字段 JSON（≤4096 字节），每次修改 version+1（004 spec §2.2）。"""

    __tablename__ = "policy"
    __table_args__ = (
        UniqueConstraint("name", name="uq_policy_name"),
        Index("ix_policy_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=PolicyStatus.DRAFT)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    body_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_user.id", name="fk_policy_created_by"), nullable=False
    )
    updated_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_user.id", name="fk_policy_updated_by"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class PolicyVersion(Base):
    """004 策略版本快照（只追加；UNIQUE(policy_id, version)，004 spec §2.3）。"""

    __tablename__ = "policy_version"
    __table_args__ = (
        UniqueConstraint("policy_id", "version", name="uq_policy_version_policy_id_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("policy.id", ondelete="CASCADE", name="fk_policy_version_policy_id"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    body_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(
        Integer, ForeignKey("admin_user.id", name="fk_policy_version_created_by"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class PolicyAssignment(Base):
    """004 策略分配：GROUP / DEVICE 多对多（UNIQUE(policy_id, target_type, target_id)）。"""

    __tablename__ = "policy_assignment"
    __table_args__ = (
        UniqueConstraint(
            "policy_id",
            "target_type",
            "target_id",
            name="uq_policy_assignment_policy_id_target_type_target_id",
        ),
        Index("ix_policy_assignment_target", "target_type", "target_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("policy.id", ondelete="CASCADE", name="fk_policy_assignment_policy_id"),
        nullable=False,
    )
    target_type: Mapped[str] = mapped_column(String(8), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False)
    assigned_by: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("admin_user.id", name="fk_policy_assignment_assigned_by"),
        nullable=False,
    )
    assigned_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
