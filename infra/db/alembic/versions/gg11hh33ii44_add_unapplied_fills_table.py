"""add unapplied_fills table

Revision ID: gg11hh33ii44
Revises: ff10gg22hh33
Create Date: 2026-12-29 00:00:01.000000

A fill was saved first and applied to positions and cash in a second step whose
failure was logged as one warning: the fill stayed out of the books for good. A
row in this table says "this fill is saved and not yet in the books". It is
written with the fill and deleted by the transaction that applies it, so every
fill is applied exactly once, and a row that is still there is a fill the books
are short of. Fills saved before this table existed have no row and are taken as
applied.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "gg11hh33ii44"
down_revision = "ff10gg22hh33"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "unapplied_fills",
        sa.Column("fill_id", sa.String(length=64), nullable=False),
        sa.Column("strategy_id", sa.String(), nullable=True),
        sa.Column("fill_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("fill_id", name="pk_unapplied_fills"),
    )


def downgrade() -> None:
    op.drop_table("unapplied_fills")
