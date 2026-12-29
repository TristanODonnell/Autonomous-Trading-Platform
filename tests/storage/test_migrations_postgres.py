"""The migrations themselves, on a real Postgres ([2.3]).

- one head, so two branches cannot both add "the next" migration unnoticed;
- downgrade and upgrade again ends on the same schema, so a rollback is possible and a
  migration's downgrade is not left to rot;
- the differences between the models and the migrated schema do not grow.

The round trip runs in a scratch database that the test creates and drops: a downgrade never
touches a database that holds anything.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine

from autonomous_trading_platform.storage.sor.models import Base
from tests.utilities.postgres import ALEMBIC_INI, run_alembic, scratch_database

# What `alembic check` reports at head cc77dd88ee99 (2026-12-29): 127 differences between
# the models and the migrated schema, none of them a table or a column. They are being
# triaged (backlog, "found 2026-11-19, beside 5.8 #2"). Until they are gone `alembic check`
# cannot be a CI gate, so this holds the line instead: no kind of difference may grow.
# These numbers only go down. When they are all zero, delete this ceiling, assert the list is
# empty, and switch on the `alembic check` step in .github/workflows/ci.yml.
MODEL_SCHEMA_DIFFERENCE_CEILINGS: dict[str, int] = {
    "modify_type": 62,
    "remove_index": 50,
    "add_index": 6,
    "remove_fk": 5,
    "remove_constraint": 3,
    "add_constraint": 1,
}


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


@pytest.mark.integration
def test_model_schema_differences_do_not_grow(scratch_engine: tuple[str, Engine]) -> None:
    url, engine = scratch_engine
    run_alembic("upgrade", "head", database_url=url)
    engine.dispose()

    with engine.connect() as connection:
        raw = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    # Column changes arrive grouped in a list per column; flatten to one entry per change.
    differences = [d for entry in raw for d in (entry if isinstance(entry, list) else [entry])]
    counts = Counter(str(difference[0]) for difference in differences)

    table_or_column = sorted(
        kind for kind in counts if kind.endswith(("_table", "_column")) or kind == "modify_nullable"
    )
    assert not table_or_column, (
        f"the models and the migrations disagree on a table or column: {dict(counts)}. "
        "Write the migration (alembic revision --autogenerate) and read it line by line."
    )

    grown = {
        kind: (count, MODEL_SCHEMA_DIFFERENCE_CEILINGS.get(kind, 0))
        for kind, count in counts.items()
        if count > MODEL_SCHEMA_DIFFERENCE_CEILINGS.get(kind, 0)
    }
    assert not grown, (
        "new differences between the models and the migrated schema, as (now, ceiling): "
        f"{grown}. A model changed without its migration, or a migration without its model."
    )
