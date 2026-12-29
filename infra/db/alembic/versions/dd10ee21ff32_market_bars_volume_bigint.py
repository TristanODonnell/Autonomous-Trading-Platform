"""market_bars.volume: integer -> bigint (backlog [5.8 #8])

A 32-bit integer holds at most 2,147,483,647. A bar with more shares than that is
refused by Postgres ("integer out of range") and the write of that bar fails. The
contract already types volume as an unbounded int.

Cost on a live database: ``ALTER COLUMN ... TYPE bigint`` REWRITES the whole
``market_bars`` table and rebuilds its two indexes (primary key, and the unique
symbol/interval/timestamp/price_basis constraint) while holding an ACCESS EXCLUSIVE
lock: nothing can read or write ``market_bars`` until it finishes. Time and extra disk
grow with the table (roughly the table's size again while it runs). Check before
deploying:

    SELECT count(*), pg_size_pretty(pg_total_relation_size('market_bars')) FROM market_bars;

The lock request gives up after 30 seconds (``lock_timeout``) instead of queueing behind
a long transaction and blocking every other reader of the table meanwhile. If it gives
up, the whole upgrade rolls back, nothing has changed, and it can be run again.

Existing values are unchanged: every int4 is a valid int8.

Downgrade rewrites the table again and refuses, before changing anything, if any stored
volume no longer fits in 32 bits.

Revision ID: dd10ee21ff32
Revises: cc77dd88ee99
Create Date: 2026-12-29

"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import sqlalchemy as sa
from alembic import context, op

revision = "dd10ee21ff32"
down_revision = "cc77dd88ee99"
branch_labels = None
depends_on = None

_LOCK_TIMEOUT = "30s"
_INT4_MAX = 2_147_483_647


@contextmanager
def _bounded_lock_wait() -> Iterator[None]:
    """Fail fast on a lock we cannot get; put the previous setting back afterwards
    (alembic runs every pending migration in one transaction)."""
    if context.is_offline_mode():
        op.execute(f"SET LOCAL lock_timeout = '{_LOCK_TIMEOUT}'")
        yield
        op.execute("SET LOCAL lock_timeout = DEFAULT")
        return
    bind = op.get_bind()
    previous = bind.exec_driver_sql("SHOW lock_timeout").scalar_one()
    bind.exec_driver_sql(f"SET LOCAL lock_timeout = '{_LOCK_TIMEOUT}'")
    yield
    bind.exec_driver_sql(f"SET LOCAL lock_timeout = '{previous}'")


def upgrade() -> None:
    with _bounded_lock_wait():
        op.alter_column(
            "market_bars",
            "volume",
            existing_type=sa.Integer(),
            type_=sa.BigInteger(),
            existing_nullable=False,
        )


def downgrade() -> None:
    if not context.is_offline_mode():
        too_large = (
            op.get_bind()
            .execute(
                sa.text("SELECT count(*) FROM market_bars WHERE volume > :int4_max"),
                {"int4_max": _INT4_MAX},
            )
            .scalar_one()
        )
        if too_large:
            raise RuntimeError(
                f"Cannot downgrade market_bars.volume to integer: {too_large} bar(s) have a "
                f"volume above {_INT4_MAX}. Nothing was changed."
            )
    with _bounded_lock_wait():
        op.alter_column(
            "market_bars",
            "volume",
            existing_type=sa.BigInteger(),
            type_=sa.Integer(),
            existing_nullable=False,
        )
