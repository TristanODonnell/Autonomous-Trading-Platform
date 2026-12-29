"""add runtime_gate_state table

Revision ID: dd88ee99ff11
Revises: cc77dd88ee99
Create Date: 2026-12-29 00:00:00.000000

Adds the runtime_gate_state singleton table so the live-trading runtime arm
written by ``atp safety arm-live`` reaches the process that trades. The table
starts empty; no row and a disarmed row both read as "not armed".
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "dd88ee99ff11"
down_revision = "cc77dd88ee99"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_gate_state",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("is_armed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("armed_by", sa.String(), nullable=True),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("armed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disarmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_runtime_gate_state"),
    )


def downgrade() -> None:
    op.drop_table("runtime_gate_state")
