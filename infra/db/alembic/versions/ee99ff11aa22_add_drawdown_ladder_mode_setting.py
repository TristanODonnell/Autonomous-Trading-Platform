"""add operator_settings.drawdown_ladder_mode

Revision ID: ee99ff11aa22
Revises: dd88ee99ff11
Create Date: 2026-12-29 00:00:01.000000

The per-strategy drawdown ladder read its mode from a setting that did not
exist and so always ran in "observe". The mode is now a stored operator
setting. Existing rows get "observe", which is what they ran as before, so
this migration changes no behaviour.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "ee99ff11aa22"
down_revision = "dd88ee99ff11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "operator_settings",
        sa.Column(
            "drawdown_ladder_mode",
            sa.String(16),
            nullable=False,
            server_default="observe",
        ),
    )


def downgrade() -> None:
    op.drop_column("operator_settings", "drawdown_ladder_mode")
