"""add trading_freeze_state table

Revision ID: ff10gg22hh33
Revises: ee99ff11aa22
Create Date: 2026-12-29 00:00:00.000000

The trading freeze was a stub: ``freeze_trading()`` printed a line and
``is_trading_frozen()`` always answered False. This single-row table holds the
freeze so that it survives a restart and is seen by the process that trades and
the operator's process alike. The row with id='current' is created on the
first freeze; no row means trading was never frozen.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "ff10gg22hh33"
down_revision = "ee99ff11aa22"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trading_freeze_state",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("is_frozen", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("source", sa.String(), nullable=True),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleared_by", sa.String(), nullable=True),
        sa.Column("cleared_reason", sa.String(), nullable=True),
        sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_trading_freeze_state"),
    )


def downgrade() -> None:
    op.drop_table("trading_freeze_state")
