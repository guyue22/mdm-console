"""device groups: enrollment_token / device_group / device / enrollment_token_group / device_group_member

Revision ID: 0002_device_groups
Revises: 0001_init_auth_rbac
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_device_groups"
down_revision = "0001_init_auth_rbac"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enrollment_token",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("max_uses", sa.Integer(), nullable=False),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["admin_user.id"], name="fk_enrollment_token_created_by"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_enrollment_token"),
        sa.UniqueConstraint("name", name="uq_enrollment_token_name"),
        sa.UniqueConstraint("token_hash", name="uq_enrollment_token_token_hash"),
    )
    op.create_index("ix_enrollment_token_created_at", "enrollment_token", ["created_at"])

    op.create_table(
        "device_group",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=True),
        sa.Column("rule_json", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["admin_user.id"], name="fk_device_group_created_by"),
        sa.PrimaryKeyConstraint("id", name="pk_device_group"),
        sa.UniqueConstraint("name", name="uq_device_group_name"),
    )
    op.create_index("ix_device_group_created_at", "device_group", ["created_at"])

    op.create_table(
        "device",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.String(length=128), nullable=False),
        sa.Column("device_token_hash", sa.String(length=64), nullable=False),
        sa.Column("serial", sa.String(length=128), nullable=True),
        sa.Column("brand", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("android_version", sa.String(length=32), nullable=True),
        sa.Column("api_level", sa.Integer(), nullable=True),
        sa.Column("rom", sa.String(length=64), nullable=True),
        sa.Column("security_patch_level", sa.String(length=10), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
        sa.Column("department", sa.String(length=64), nullable=True),
        sa.Column("owner", sa.String(length=64), nullable=True),
        sa.Column("location", sa.String(length=128), nullable=True),
        sa.Column("asset_no", sa.String(length=64), nullable=True),
        sa.Column("registered_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_device"),
        sa.UniqueConstraint("device_id", name="uq_device_device_id"),
        sa.UniqueConstraint("device_token_hash", name="uq_device_device_token_hash"),
    )
    op.create_index("ix_device_status", "device", ["status"])
    op.create_index("ix_device_registered_at", "device", ["registered_at"])

    op.create_table(
        "enrollment_token_group",
        sa.Column("token_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["token_id"], ["enrollment_token.id"], name="fk_enrollment_token_group_token_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["device_group.id"], name="fk_enrollment_token_group_group_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_id", "group_id", name="pk_enrollment_token_group"),
    )

    op.create_table(
        "device_group_member",
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("joined_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["device.id"], name="fk_device_group_member_device_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["device_group.id"], name="fk_device_group_member_group_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("device_id", "group_id", name="pk_device_group_member"),
    )
    op.create_index("ix_device_group_member_group_id", "device_group_member", ["group_id"])


def downgrade() -> None:
    op.drop_index("ix_device_group_member_group_id", table_name="device_group_member")
    op.drop_table("device_group_member")
    op.drop_table("enrollment_token_group")

    op.drop_index("ix_device_registered_at", table_name="device")
    op.drop_index("ix_device_status", table_name="device")
    op.drop_table("device")

    op.drop_index("ix_device_group_created_at", table_name="device_group")
    op.drop_table("device_group")

    op.drop_index("ix_enrollment_token_created_at", table_name="enrollment_token")
    op.drop_table("enrollment_token")
