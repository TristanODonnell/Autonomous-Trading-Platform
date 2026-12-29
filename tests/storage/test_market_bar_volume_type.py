"""``market_bars.volume`` is a 64-bit column (backlog [5.8 #8]).

A 32-bit integer tops out at 2,147,483,647 shares. A bar above that (a daily bar on a
heavily traded low-priced name can be) is refused by Postgres with "integer out of
range", which fails the write of that bar. The Postgres side is covered by
``tests/integration/test_migrated_schema_postgres.py``; this is the fast half.
"""

from __future__ import annotations

from sqlalchemy import BigInteger

from autonomous_trading_platform.storage.sor.models.market_bars import MarketBar


def test_market_bar_volume_column_is_bigint() -> None:
    assert isinstance(MarketBar.__table__.c.volume.type, BigInteger)
