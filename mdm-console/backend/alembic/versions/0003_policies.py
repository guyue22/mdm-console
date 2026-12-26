"""policies: policy / policy_version / policy_assignment

Revision ID: 0003_policies
Revises: 0002_device_groups
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_policies"
down_revision = "0002_device_groups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "policy",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("body_json", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["admin_user.id"], name="fk_policy_created_by"),
        sa.ForeignKeyConstraint(["updated_by"], ["admin_user.id"], name="fk_policy_updated_by"),
        sa.PrimaryKeyConstraint("id", name="pk_policy"),
        sa.UniqueConstraint("name", name="uq_policy_name"),
    )
    op.create_index("ix_policy_status", "policy", ["status"])

    op.create_table(
        "policy_version",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("policy_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("body_json", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["policy_id"], ["policy.id"], name="fk_policy_version_policy_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["admin_user.id"], name="fk_policy_version_created_by"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_policy_version"),
        sa.UniqueConstraint(
            "policy_id", "version", name="uq_policy_version_policy_id_version"
        ),
    )

    op.create_table(
        "policy_assignment",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("policy_id", sa.Integer(), nullable=False),
        sa.Column("target_type", sa.String(length=8), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("assigned_by", sa.Integer(), nullable=False),
        sa.Column("assigned_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["policy_id"], ["policy.id"], name="fk_policy_assignment_policy_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"], ["admin_user.id"], name="fk_policy_assignment_assigned_by"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_policy_assignment"),
        sa.UniqueConstraint(
            "policy_id",
            "target_type",
            "target_id",
            name="uq_policy_assignment_policy_id_target_type_target_id",
        ),
    )
    op.create_index(
        "ix_policy_assignment_target", "policy_assignment", ["target_type", "target_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_policy_assignment_target", table_name="policy_assignment")
    op.drop_table("policy_assignment")
    op.drop_table("policy_version")
    op.drop_index("ix_policy_status", table_name="policy")
    op.drop_table("policy")
