"""Every repository upsert copies every mapped column onto the existing row.

Backlog [5.8 #1]. The repositories used to update an existing row with::

    for column in Model.__table__.columns:
        setattr(existing, column.name, getattr(row, column.name))

``column.name`` is the database name. ``fills`` and ``order_intents`` map the column
``metadata`` to the attribute ``meta`` (``metadata`` is taken by SQLAlchemy on every
declarative class), so the loop read ``Model.metadata`` (the table registry) and set a
plain instance attribute: the JSONB column was never updated and nothing failed.

Three tests:

* the two affected tables round-trip ``metadata`` through ``upsert``;
* no repository file copies by column name any more (source check, so a new repository
  copied from an old one is caught before it is exercised);
* every repository method that takes an ORM row and updates an existing one is run
  against generated rows, and every mapped column of the stored row must equal the
  second write.
"""

from __future__ import annotations

import ast
import enum
import importlib
import inspect
import pkgutil
import typing
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import autonomous_trading_platform.storage.sor.repositories as repositories_package
from autonomous_trading_platform.contracts.common.enums import OrderType, Side, TimeInForce
from autonomous_trading_platform.storage.sor.models.base import Base
from autonomous_trading_platform.storage.sor.models.fills import Fill
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents
from autonomous_trading_platform.storage.sor.repositories.core.fill_repository import (
    FillRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.order_intent_repository import (
    OrderIntentRepository,
)

_REPOSITORIES_DIR = Path(repositories_package.__file__).parent
_NOW = datetime(2026, 1, 5, 15, 30, tzinfo=UTC)


# ---------------------------------------------------------------------------
# 1. The two affected tables
# ---------------------------------------------------------------------------


def _fill(fill_id: str, meta: dict[str, Any] | None) -> Fill:
    return Fill(
        fill_id=fill_id,
        broker_order_id="broker-order-1",
        intent_id=uuid.UUID(int=1),
        run_id=uuid.UUID(int=2),
        timestamp=_NOW,
        symbol="AAPL",
        side=Side.BUY,
        quantity=Decimal("3"),
        price=Decimal("101.5"),
        fees=None,
        liquidity=None,
        venue=None,
        meta=meta,
    )


def _intent(intent_id: uuid.UUID, meta: dict[str, Any] | None) -> OrderIntents:
    return OrderIntents(
        intent_id=intent_id,
        idempotency_key="key-1",
        run_id=uuid.UUID(int=2),
        strategy_id="strategy-1",
        timestamp=_NOW,
        bar_timestamp=_NOW,
        symbol="AAPL",
        side=Side.BUY,
        qty=Decimal("3"),
        notional=None,
        order_type=OrderType.MARKET,
        limit_price=None,
        stop_price=None,
        time_in_force=TimeInForce.DAY,
        extended_hours=False,
        client_order_id="client-order-1",
        meta=meta,
    )


def test_fill_upsert_updates_the_metadata_column(db_session: Session) -> None:
    repository = FillRepository(db_session)
    fill_id = f"fill-{uuid.uuid4().hex}"
    repository.upsert(_fill(fill_id, {"source": "submission", "attempt": 1}))
    db_session.flush()

    repository.upsert(_fill(fill_id, {"source": "reconciliation", "attempt": 2}))
    db_session.flush()
    db_session.expire_all()

    stored = repository.get_by_fill_id(fill_id)
    assert stored is not None
    assert stored.meta == {"source": "reconciliation", "attempt": 2}


def test_order_intent_upsert_updates_the_metadata_column(db_session: Session) -> None:
    repository = OrderIntentRepository(db_session)
    intent_id = uuid.uuid4()
    repository.upsert(_intent(intent_id, {"reason": "entry", "attempt": 1}))
    db_session.flush()

    repository.upsert(_intent(intent_id, {"reason": "entry", "attempt": 2, "retry": True}))
    db_session.flush()
    db_session.expire_all()

    stored = db_session.get(OrderIntents, intent_id)
    assert stored is not None
    assert stored.meta == {"reason": "entry", "attempt": 2, "retry": True}


def test_upsert_can_clear_metadata_and_leaves_no_stray_attribute(db_session: Session) -> None:
    """The old loop also planted ``Base.metadata`` on the instance as ``.metadata``."""
    repository = FillRepository(db_session)
    fill_id = f"fill-{uuid.uuid4().hex}"
    repository.upsert(_fill(fill_id, {"source": "submission"}))
    db_session.flush()

    existing = repository.upsert(_fill(fill_id, None))
    assert "metadata" not in vars(existing)
    db_session.flush()
    db_session.expire_all()

    stored = repository.get_by_fill_id(fill_id)
    assert stored is not None
    assert stored.meta is None


# ---------------------------------------------------------------------------
# 2. Source check: nobody copies by column name
# ---------------------------------------------------------------------------


def _repository_files() -> list[Path]:
    return sorted(path for path in _REPOSITORIES_DIR.rglob("*.py") if path.name != "__init__.py")


def _copies_by_column_name(tree: ast.AST) -> list[int]:
    """Lines of ``for x in <...>.columns: setattr(..., x.name, ...)`` loops."""
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.For) or not isinstance(node.target, ast.Name):
            continue
        iterated = ast.unparse(node.iter)
        if "columns" not in iterated:
            continue
        loop_var = node.target.id
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Attribute)
                and inner.attr == "name"
                and isinstance(inner.value, ast.Name)
                and inner.value.id == loop_var
            ):
                lines.append(node.lineno)
                break
    return lines


def test_no_repository_copies_by_database_column_name() -> None:
    offenders: list[str] = []
    for path in _repository_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        offenders.extend(
            f"{path.relative_to(_REPOSITORIES_DIR)}:{line}" for line in _copies_by_column_name(tree)
        )
    assert not offenders, (
        "These loops copy by database column name, which silently skips any column whose "
        "attribute is named differently (fills.metadata, order_intents.metadata). Use "
        "copy_column_values from repositories/base.py: " + ", ".join(offenders)
    )


# ---------------------------------------------------------------------------
# 3. Walk every repository method that upserts an ORM row
# ---------------------------------------------------------------------------

# Rows a repository finds by a fixed key rather than by the row's own.
_LOOKUP_VALUES: dict[str, dict[str, Any]] = {
    "RuntimeControlStateRepository.save": {"control_id": "global"},
}
# Lookup columns that are neither the primary key nor under a unique constraint.
_EXTRA_LOOKUP_COLUMNS: dict[str, set[str]] = {
    "FillQualityMetricsRepository.upsert_by_intent_id": {"intent_id"},
}

# Methods that take an ORM row but deliberately do not copy every column onto the
# existing row. Each needs a reason; anything else must copy everything.
_PARTIAL_BY_DESIGN: dict[str, str] = {
    "PositionSnapshotRepository.upsert": (
        "updates only `positions`: the snapshot's identity (run, timestamp, source) is fixed"
    ),
    "StrategyRuntimeStateRepository.upsert": (
        "callers mutate the attached row and pass it back; the method only flushes"
    ),
    "CorporateActionRepository.upsert": (
        "explicit column list (keeps action_id when the provider re-issues an event); "
        "covered by tests/storage/test_corporate_action_repository.py"
    ),
    "StrategyHealthStateRepository.upsert": "session.merge by primary key",
    "DrawdownGovernanceLadderStateRepository.upsert": "session.merge by primary key",
    "RawMarketPoolRepository.upsert_raw_market_symbol": "session.merge by primary key",
}


def _mapped_classes() -> dict[str, type]:
    return {mapper.class_.__name__: mapper.class_ for mapper in Base.registry.mappers}


def _row_upsert_methods() -> list[tuple[str, type, str, type]]:
    """(label, repository class, method name, model) for every repository method named
    ``upsert*`` or ``save`` whose single argument is annotated with a mapped class."""
    mapped = set(_mapped_classes().values())
    found: list[tuple[str, type, str, type]] = []
    for module_info in pkgutil.walk_packages(
        repositories_package.__path__, repositories_package.__name__ + "."
    ):
        module = importlib.import_module(module_info.name)
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__:
                continue
            for name, function in inspect.getmembers(cls, inspect.isfunction):
                if not (name.startswith("upsert") or name == "save"):
                    continue
                hints = typing.get_type_hints(function)
                hints.pop("return", None)
                if len(hints) != 1:
                    continue
                (annotation,) = hints.values()
                candidates = set(typing.get_args(annotation)) or {annotation}
                models = candidates & mapped
                if len(models) != 1:
                    continue
                found.append((f"{cls.__name__}.{name}", cls, name, models.pop()))
    return sorted(found, key=lambda item: item[0])


_ROW_UPSERTS = _row_upsert_methods()
_FULL_COPY_UPSERTS = [item for item in _ROW_UPSERTS if item[0] not in _PARTIAL_BY_DESIGN]


def _fixed_columns(model: type) -> set[str]:
    """Columns the two writes must share so the second one finds the first: the primary
    key and every column under a unique constraint or unique index."""
    table = sa.inspect(model).local_table
    fixed = {column.name for column in table.primary_key.columns}
    for constraint in table.constraints:
        if isinstance(constraint, sa.UniqueConstraint):
            fixed.update(column.name for column in constraint.columns)
    for index in table.indexes:
        if index.unique:
            fixed.update(column.name for column in index.columns)
    fixed.update(column.name for column in table.columns if column.unique)
    return fixed


def _value(column: sa.Column[Any], variant: int) -> Any:
    """A value of the column's Python type; ``variant`` 0 and 1 differ."""
    column_type = column.type
    if isinstance(column_type, sa.Enum):
        if column_type.enum_class is not None:
            members = list(column_type.enum_class)
            return members[variant % len(members)]
        return column_type.enums[variant % len(column_type.enums)]
    if isinstance(column_type, sa.TypeDecorator):
        if isinstance(column_type.impl_instance, sa.Text):
            return [f"flag-{variant}"]  # JSONStringListType
        column_type = column_type.impl_instance
    if isinstance(column_type, sa.Uuid):
        value = uuid.UUID(int=1000 + variant)
        return value if column_type.as_uuid else str(value)
    python_type = column_type.python_type
    if python_type is bool:
        return bool(variant)
    if python_type is int:
        return 10 + variant
    if python_type is float:
        return 1.5 + variant
    if python_type is Decimal:
        return Decimal(1 + variant)
    if python_type is datetime:
        return _NOW + timedelta(hours=variant)
    if python_type is date:
        return date(2026, 1, 5) + timedelta(days=variant)
    if python_type is dict:
        return {"variant": variant}
    if python_type is list:
        return [f"item-{variant}"]
    if python_type is str:
        return f"v{variant}"
    raise AssertionError(f"no test value for {column.table.name}.{column.name} ({column_type!r})")


def _build_row(model: type, variant: int, token: str, label: str) -> Any:
    """A row with every mapped column set. The key columns are the same for both
    variants (and unique per test through ``token``); every other column differs."""
    lookup = _LOOKUP_VALUES.get(label, {})
    fixed = _fixed_columns(model) | _EXTRA_LOOKUP_COLUMNS.get(label, set())
    values: dict[str, Any] = {}
    for attr in sa.inspect(model).column_attrs:
        (column,) = attr.columns
        if column.name in lookup:
            value = lookup[column.name]
        elif column.name in fixed:
            value = _value(column, 0)
            if isinstance(column.type, sa.Uuid):
                value = uuid.UUID(token) if column.type.as_uuid else str(uuid.UUID(token))
            elif isinstance(value, str):
                value = token[: getattr(column.type, "length", None) or 32]
        else:
            value = _value(column, variant)
        values[attr.key] = value
    return model(**values)


def _comparable(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, Decimal):
        return value.normalize()
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)  # SQLite returns plain DateTime(timezone=True) naive
    return value


def test_the_walk_finds_the_repositories_it_is_meant_to() -> None:
    labels = {label for label, *_ in _ROW_UPSERTS}
    assert {"FillRepository.upsert", "OrderIntentRepository.upsert"} <= labels
    assert len(_FULL_COPY_UPSERTS) >= 23
    stale = set(_PARTIAL_BY_DESIGN) - labels
    assert not stale, f"_PARTIAL_BY_DESIGN names methods the walk no longer finds: {stale}"


def test_every_mapped_column_has_exactly_one_attribute() -> None:
    """``copy_column_values`` walks mapped attributes; this is what makes that the same
    set as the table's columns (no column without an attribute, none mapped twice)."""
    for model in {item[3] for item in _ROW_UPSERTS}:
        mapper = sa.inspect(model)
        mapped_columns = [column.name for attr in mapper.column_attrs for column in attr.columns]
        assert sorted(mapped_columns) == sorted(
            column.name for column in mapper.local_table.columns
        )


@pytest.mark.parametrize(
    ("label", "repository_class", "method_name", "model"),
    [pytest.param(*item, id=item[0]) for item in _FULL_COPY_UPSERTS],
)
def test_upsert_onto_an_existing_row_writes_every_column(
    db_session: Session, label: str, repository_class: type, method_name: str, model: type
) -> None:
    repository = repository_class(db_session)
    upsert = getattr(repository, method_name)
    token = uuid.uuid4().hex

    first = _build_row(model, 0, token, label)
    upsert(first)
    db_session.flush()
    second = _build_row(model, 1, token, label)
    expected = {attr.key: getattr(second, attr.key) for attr in sa.inspect(model).column_attrs}

    upsert(second)
    assert second not in db_session, (
        "the second write did not find the first row and was added as a new one: put the "
        "lookup columns under a unique constraint or add them to _LOOKUP_VALUES"
    )
    db_session.flush()
    db_session.expire_all()

    stored = db_session.get(model, sa.inspect(model).identity_key_from_instance(first)[1])
    assert stored is not None
    differences = {
        key: (getattr(stored, key), wanted)
        for key, wanted in expected.items()
        if _comparable(getattr(stored, key)) != _comparable(wanted)
    }
    assert not differences, f"columns not updated by {method_name} (stored, wanted): {differences}"
