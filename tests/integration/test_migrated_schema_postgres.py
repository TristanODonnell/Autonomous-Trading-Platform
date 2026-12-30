"""The migrated Postgres schema: what only a real Postgres can show.

1. ``market_bars.volume`` holds more than 2,147,483,647 (backlog [5.8 #8], migration
   ``dd10ee21ff32``). SQLite integers are 64-bit, so only Postgres shows the fault:
   before the migration a bar above the 32-bit limit is refused with "integer out of
   range".
2. ``alembic check`` at head reports nothing (backlog, found 2026-11-19): the models and
   the migrated schema agree, so ``alembic revision --autogenerate`` writes only what a
   change actually needs. There were 127 differences; 68 were fixed in the models and
   59 by migration ``ee21ff32aa43``.

Runs in a scratch database that it creates and drops. It never touches a database that
holds anything. This is the one test of model/schema agreement: the difference ceilings
that ``tests/storage/test_migrations_postgres.py`` held while the count was above zero are
gone, and the ``alembic check`` step in ``.github/workflows/ci.yml`` is enforced.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import (
    BarInterval,
    MarketSession,
    PriceBasis,
)
from autonomous_trading_platform.storage.sor.models.market_bars import MarketBar

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BEFORE = "cc77dd88ee99"
_AFTER = "dd10ee21ff32"
_THREE_BILLION = 3_000_000_000


def _postgres_url() -> str:
    for name in ("TEST_POSTGRES_URL", "DATABASE_URL"):
        value = os.environ.get(name, "")
        if value.startswith(("postgresql://", "postgresql+")):
            return value
    message = "set TEST_POSTGRES_URL or a PostgreSQL DATABASE_URL to run this test"
    if os.environ.get("CI"):
        pytest.fail(f"Postgres is required in CI: {message}", pytrace=False)
    pytest.skip(message)
    raise AssertionError("unreachable")


def _alembic(*args: str, database_url: str) -> subprocess.CompletedProcess[str]:
    """In a subprocess: env.py reconfigures logging and reads DATABASE_URL."""
    env = dict(os.environ, DATABASE_URL=database_url)
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(_REPO_ROOT / "src"), env.get("PYTHONPATH")])
    )
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", *args],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )


@pytest.fixture(scope="module")
def scratch() -> Iterator[tuple[str, Engine]]:
    base_url = make_url(_postgres_url())
    name = f"ratp_migrated_schema_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base_url, isolation_level="AUTOCOMMIT")
    try:
        try:
            with admin.connect() as connection:
                connection.execute(text(f'CREATE DATABASE "{name}"'))
        except OperationalError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"Postgres not reachable: {exc}")
        url = base_url.set(database=name).render_as_string(hide_password=False)
        engine = create_engine(url)
        try:
            yield url, engine
        finally:
            engine.dispose()
            with admin.connect() as connection:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        admin.dispose()


def _bar(bar_id: str, volume: int) -> MarketBar:
    start = datetime(2026, 1, 5, 14, 30, tzinfo=UTC)
    return MarketBar(
        bar_id=bar_id,
        timestamp=start,
        end_timestamp=start.replace(hour=21),
        interval=list(BarInterval)[0],
        symbol=bar_id.upper()[:32],
        open=Decimal("1.00"),
        high=Decimal("1.10"),
        low=Decimal("0.90"),
        close=Decimal("1.05"),
        volume=volume,
        vwap=None,
        trade_count=None,
        price_basis=list(PriceBasis)[0],
        adjustment_factor=1.0,
        source="test",
        ingested_at=start,
        quality_flags=[],
        session=list(MarketSession)[0],
    )


@pytest.mark.integration
def test_volume_above_the_32_bit_limit_is_stored_after_the_migration(
    scratch: tuple[str, Engine],
) -> None:
    url, engine = scratch

    # Before: the defect. Postgres refuses the bar.
    result = _alembic("upgrade", _BEFORE, database_url=url)
    assert result.returncode == 0, result.stderr[-2000:]
    with Session(engine) as session:
        session.add(_bar("ordinary", 1_000_000))
        session.commit()
        session.add(_bar("heavy", _THREE_BILLION))
        with pytest.raises(DataError, match="out of range"):
            session.commit()

    # After: stored, and the row written before the migration is unchanged.
    engine.dispose()
    result = _alembic("upgrade", _AFTER, database_url=url)
    assert result.returncode == 0, result.stderr[-2000:]
    with Session(engine) as session:
        session.add(_bar("heavy", _THREE_BILLION))
        session.commit()
    with Session(engine) as session:
        assert session.get(MarketBar, "heavy").volume == _THREE_BILLION
        assert session.get(MarketBar, "ordinary").volume == 1_000_000

    # Downgrade refuses while a value no longer fits, and changes nothing.
    engine.dispose()
    refused = _alembic("downgrade", _BEFORE, database_url=url)
    assert refused.returncode != 0
    assert "Cannot downgrade market_bars.volume" in refused.stderr
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            _AFTER
        )
        assert (
            connection.execute(
                text("SELECT volume FROM market_bars WHERE bar_id = 'heavy'")
            ).scalar_one()
            == _THREE_BILLION
        )

    # With the large value gone the downgrade works and keeps the rest.
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM market_bars WHERE bar_id = 'heavy'"))
    engine.dispose()
    result = _alembic("downgrade", _BEFORE, database_url=url)
    assert result.returncode == 0, result.stderr[-2000:]
    with engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT volume FROM market_bars WHERE bar_id = 'ordinary'")
            ).scalar_one()
            == 1_000_000
        )


@pytest.mark.integration
def test_alembic_check_finds_no_difference_between_models_and_migrations(
    scratch: tuple[str, Engine],
) -> None:
    url, engine = scratch
    engine.dispose()
    result = _alembic("upgrade", "head", database_url=url)
    assert result.returncode == 0, result.stderr[-2000:]

    check = _alembic("check", database_url=url)

    assert check.returncode == 0, (
        "The models and the migrated schema disagree. Either a model changed without its "
        "migration or a migration without its model; `alembic revision --autogenerate` "
        "would carry these operations:\n" + (check.stdout + check.stderr)[-6000:]
    )
    assert "No new upgrade operations detected" in check.stdout + check.stderr
