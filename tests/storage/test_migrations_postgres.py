"""The migrations themselves, on a real Postgres ([2.3]).

- one head, so two branches cannot both add "the next" migration unnoticed;
- downgrade and upgrade again ends on the same schema, so a rollback is possible and a
  migration's downgrade is not left to rot.

That the models and the migrated schema agree (`alembic check` reports nothing) is tested in
tests/integration/test_migrated_schema_postgres.py and enforced by the `alembic check` step
in .github/workflows/ci.yml. The count was 127 differences at head cc77dd88ee99; it is zero
since migration ee21ff32aa43, so the ceiling that used to live here is gone.

The round trip runs in a scratch database that the test creates and drops: a downgrade never
touches a database that holds anything.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine

from autonomous_trading_platform.storage.sor.models import Base
from tests.utilities.postgres import ALEMBIC_INI, run_alembic, scratch_database

# How far down the round trip goes. Everything above this revision downgrades and upgrades
# again cleanly; the three revisions at and below it do not (see the xfail test). The floor
# only moves down, towards "base".
ROUND_TRIP_FLOOR = "fbc5d464a623"


def _script_directory() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))


def test_migrations_have_exactly_one_head() -> None:
    heads = _script_directory().get_heads()

    assert len(heads) == 1, (
        f"{len(heads)} migration heads: {sorted(heads)}. Two branches each added a migration "
        "on the same parent; rebase one onto the other (or add a merge revision)."
    )


def test_every_migration_has_a_downgrade() -> None:
    missing = [
        revision.revision
        for revision in _script_directory().walk_revisions()
        if not callable(getattr(revision.module, "downgrade", None))
    ]

    assert missing == []


def _schema_snapshot(engine: Engine) -> dict[str, Any]:
    """Everything the migrations create, in a form that compares with ==."""
    inspector = inspect(engine)
    snapshot: dict[str, Any] = {}
    for table in sorted(inspector.get_table_names()):
        if table == "alembic_version":
            continue
        snapshot[table] = {
            "columns": [
                (c["name"], str(c["type"]), bool(c["nullable"]), str(c.get("default")))
                for c in sorted(inspector.get_columns(table), key=lambda c: c["name"])
            ],
            "primary_key": sorted(inspector.get_pk_constraint(table)["constrained_columns"]),
            "indexes": sorted(
                (str(i["name"]), tuple(str(c) for c in i["column_names"]), bool(i["unique"]))
                for i in inspector.get_indexes(table)
            ),
            "unique": sorted(
                (str(u["name"]), tuple(u["column_names"]))
                for u in inspector.get_unique_constraints(table)
            ),
            "foreign_keys": sorted(
                (
                    str(f["name"]),
                    tuple(f["constrained_columns"]),
                    f["referred_table"],
                    tuple(f["referred_columns"]),
                )
                for f in inspector.get_foreign_keys(table)
            ),
            "checks": sorted(
                (str(c["name"]), str(c["sqltext"])) for c in inspector.get_check_constraints(table)
            ),
        }
    snapshot["__enums__"] = sorted((e["name"], tuple(e["labels"])) for e in inspector.get_enums())
    return snapshot


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[tuple[str, Engine]]:
    with scratch_database("ratp_migration_roundtrip") as url:
        engine = create_engine(url)
        try:
            yield url, engine
        finally:
            engine.dispose()


@pytest.mark.integration
def test_downgrade_then_upgrade_ends_on_the_same_schema(
    scratch_engine: tuple[str, Engine],
) -> None:
    """Down from head to the floor (100 of the 103 revisions) and back up: same schema."""
    url, engine = scratch_engine

    run_alembic("upgrade", "head", database_url=url)
    at_head = _schema_snapshot(engine)
    assert set(at_head) - {"__enums__"} == set(Base.metadata.tables)

    run_alembic("downgrade", ROUND_TRIP_FLOOR, database_url=url)
    engine.dispose()
    at_floor = _schema_snapshot(engine)
    assert at_floor != at_head, "the downgrade changed nothing"
    assert len(at_floor) < len(at_head) / 2, "most tables are created above the floor"

    run_alembic("upgrade", "head", database_url=url)
    engine.dispose()
    again = _schema_snapshot(engine)

    changed = sorted(table for table in at_head if at_head[table] != again.get(table))
    assert again == at_head, f"schema differs after the round trip in: {changed}"


@pytest.mark.integration
@pytest.mark.xfail(
    strict=True,
    reason=(
        "The first three revisions cannot be downgraded: fbc5d464a623's generated downgrade "
        "recreates tracked_orders and its enum, which a later revision owns. When this "
        "passes, set ROUND_TRIP_FLOOR to 'base' and delete this test."
    ),
)
def test_downgrade_all_the_way_to_base() -> None:
    with scratch_database("ratp_migration_to_base") as url:
        run_alembic("upgrade", "head", database_url=url)
        run_alembic("downgrade", "base", database_url=url)
