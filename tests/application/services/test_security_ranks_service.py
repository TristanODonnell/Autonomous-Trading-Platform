"""The build of the security ranks. Its securities are the five of the securities tests'
second world, built here from the same stand-ins, and the ranks the build stores are
held against ranks worked out again here, slowly and a security at a time. Hand-made
tables stand in for the securities' files where one bar decides the answer. No request
leaves a test."""

from __future__ import annotations

import statistics
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import (
    security_ranks_service as module,
)
from autonomous_trading_platform.application.services.securities_loader import Securities
from autonomous_trading_platform.application.services.security_ranks_service import (
    SecurityRanksService,
    security_ranks_content_hash,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.runtime.securities import (
    SecuritiesManifest,
    SecuritiesSettings,
    Security,
)
from autonomous_trading_platform.contracts.runtime.security_ranks import (
    SECURITY_RANKS_LIFECYCLE,
)
from autonomous_trading_platform.storage.parquet.datasets import SECURITY_RANKS_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_ranks_repository import (
    ParquetSecurityRanksRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import (
    SECURITIES_SCHEMA,
    SECURITY_RANKS_SCHEMA,
)
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from tests.application.services import test_securities_service as world

NOW = world.NOW
Row = tuple[date, int, int, float, int, int, int]


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def made(db_session: Session, base_path: Path) -> tuple[str, SecuritiesManifest, list[dict]]:
    """The second world's securities, on disk and registered: their version, their
    manifest and their rows."""
    lookups = world._lookups(
        db_session,
        base_path,
        sec=world._Sec(rows=world.ROWS_2019, today=world.TODAY_2019),
        answers=world._answers_2019(),
        quarters=("2019q2", "2019q4"),
    )
    built = world._build(db_session, base_path, lookups)
    assert built.status == "created" and built.dataset_version_id is not None, built.errors
    version = built.dataset_version_id
    return version, world._manifest(base_path, version), world._rows(base_path, version)


def _by_hand(rows: list[dict[str, Any]], months_before: int = 3) -> list[Row]:
    """The ranks, a security at a time: rank day, security, rank, its middle day's
    trading, the window's sessions, its bars among them and its bars with volume."""
    sessions = sorted({row["session"] for row in rows})
    months = sorted({(day.year, day.month) for day in sessions})
    ids = sorted({row["security_id"] for row in rows})
    dollars = {(row["security_id"], row["session"]): row["close"] * row["volume"] for row in rows}
    traded = {(row["security_id"], row["session"]) for row in rows if row["volume"] > 0}
    found: list[Row] = []
    for at in range(months_before, len(months)):
        rank_day = min(day for day in sessions if (day.year, day.month) == months[at])
        window = [
            day
            for day in sessions
            if months[at - months_before] <= (day.year, day.month) < months[at]
        ]
        middle = {
            one: statistics.median([dollars.get((one, day), 0.0) for day in window]) for one in ids
        }
        placed = sorted(
            (one for one in ids if middle[one] > 0), key=lambda one: (-middle[one], one)
        )
        for rank, one in enumerate(placed, start=1):
            found.append(
                (
                    rank_day,
                    one,
                    rank,
                    middle[one],
                    len(window),
                    sum(1 for day in window if (one, day) in dollars),
                    sum(1 for day in window if (one, day) in traded),
                )
            )
    return found


def _stored(base_path: Path, version_id: str) -> list[Row]:
    table = ParquetSecurityRanksRepository(base_path=base_path).read_table(version_id)
    return [tuple(row.values()) for row in table.to_pylist()]  # type: ignore[misc]


def _build(session: Session, base_path: Path, securities: str, **options: Any):
    plan_only = options.pop("plan_only", False)
    return SecurityRanksService(session, base_path=base_path, **options).build(
        securities=securities, now_utc=NOW, plan_only=plan_only
    )


def _registered(session: Session) -> list[DatasetVersions]:
    rows = session.query(DatasetVersions).filter(
        DatasetVersions.dataset_name == SECURITY_RANKS_DATASET.dataset_key
    )
    return list(rows)


# ------------------------------------------------------------------ the ranks stored


def test_the_ranks_stored_are_the_ranks_worked_out_by_hand(
    db_session: Session, base_path: Path, made
) -> None:
    securities, manifest, rows = made

    result = _build(db_session, base_path, securities)

    assert result.status == "created" and result.dataset_version_id is not None, result.errors
    stored = _stored(base_path, result.dataset_version_id)
    by_hand = _by_hand(rows)
    assert [row[:3] for row in stored] == [row[:3] for row in by_hand]
    assert [row[3] for row in stored] == pytest.approx([row[3] for row in by_hand])
    assert [row[4:] for row in stored] == [row[4:] for row in by_hand]

    # June to December 2019: four months have three months of sessions before them.
    days = sorted({row[0] for row in stored})
    assert days == [date(2019, 9, 2), date(2019, 10, 1), date(2019, 11, 1), date(2019, 12, 2)]
    company = {security.security_id: security.ciks[0] for security in manifest.securities}
    on = {day: [company[row[1]] for row in stored if row[0] == day] for day in days}
    # June to August: company 10 trades the most a day, 14 next. Company 11 began in
    # July and has a bar on 44 of the 65 sessions: more than half, so it has a rank.
    # Company 12 traded in June only: its middle day traded nothing, and it has none.
    assert on[date(2019, 9, 2)] == [10, 14, 11]
    # September to November: 10 has stopped, 13 began in October (44 of 65 sessions).
    assert on[date(2019, 12, 2)] == [13, 14, 11]


def test_the_report_counts_what_was_ranked(db_session: Session, base_path: Path, made) -> None:
    securities, manifest, rows = made

    result = _build(db_session, base_path, securities)

    report = result.report
    assert report is not None and result.months_before == 3
    by_hand = _by_hand(rows)
    assert (report.securities, report.bars_read) == (len(manifest.securities), len(rows))
    assert report.sessions == len({row["session"] for row in rows})
    assert (report.first_session, report.last_session) == (date(2019, 6, 3), date(2019, 12, 31))
    assert (report.rank_days, report.rows) == (4, len(by_hand))
    assert (report.first_rank_day, report.last_rank_day) == (date(2019, 9, 2), date(2019, 12, 2))
    a_day = [sum(1 for row in by_hand if row[0] == day) for day in sorted({r[0] for r in by_hand})]
    assert (report.ranked_fewest, report.ranked_most) == (min(a_day), max(a_day))
    windows = {row[4] for row in by_hand}
    assert (report.window_sessions_fewest, report.window_sessions_most) == (
        min(windows),
        max(windows),
    )
    ever = {row[1] for row in by_hand}
    assert report.securities_ever_ranked == len(ever) == 4
    # Company 12's security traded for one month: it never has a rank.
    assert report.securities_never_ranked == 1


def test_the_version_is_registered_with_what_it_is_made_of(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made

    result = _build(db_session, base_path, securities)

    (row,) = _registered(db_session)
    assert row.dataset_version_id == result.dataset_version_id
    assert (row.validation_status, row.price_basis) == ("validated", "raw")
    assert row.schema_version == SECURITY_RANKS_DATASET.schema_version
    assert (row.date_coverage_start, row.date_coverage_end) == (
        date(2019, 9, 2),
        date(2019, 12, 2),
    )
    assert row.symbol_coverage == 4
    assert row.source_manifest == {"pipeline": "security_ranks_build", "securities": securities}
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == SECURITY_RANKS_LIFECYCLE
    assert metadata["content_hash"] == result.content_hash and len(result.content_hash) == 64
    assert metadata["securities"] == securities and len(metadata["securities_content_hash"]) == 64
    assert (metadata["months_before"], metadata["rows"]) == (3, result.report.rows)
    assert metadata["report"]["rank_days"] == 4
    assert metadata["registry_stand_ins"] == ["interval"]
    # A reset of the worker's state keeps it, as it keeps the securities it is made of.
    assert SECURITY_RANKS_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


def test_a_plan_works_the_ranks_out_and_writes_nothing(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, rows = made

    result = _build(db_session, base_path, securities, plan_only=True)

    assert result.status == "planned" and result.dataset_version_id is None
    assert result.report is not None and result.report.rows == len(_by_hand(rows))
    assert result.content_hash is not None
    assert _registered(db_session) == []
    assert not (base_path / "security_ranks").exists()


def test_a_second_build_of_the_same_securities_writes_nothing(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made
    first = _build(db_session, base_path, securities)

    second = _build(db_session, base_path, securities)

    assert second.status == "up_to_date"
    assert second.dataset_version_id == first.dataset_version_id
    assert second.content_hash == first.content_hash
    assert len(_registered(db_session)) == 1

    # Ranks that read another number of months are other ranks: they are written.
    other = _build(db_session, base_path, securities, months_before=1)
    assert other.status == "created" and other.content_hash != first.content_hash
    assert other.report is not None and other.report.rank_days == 6


# ------------------------------------------------------------------ what is refused


def test_what_is_not_a_registered_securities_version_is_refused(
    db_session: Session, base_path: Path, made
) -> None:
    _, manifest, _ = made

    unknown = _build(db_session, base_path, "securities_none")
    other = _build(db_session, base_path, manifest.bar_lookups)

    assert unknown.status == "refused" and "is not registered" in unknown.errors[0]
    assert other.status == "refused" and "not securities" in other.errors[0]
    assert _registered(db_session) == []


def test_securities_too_short_for_one_window_are_refused(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made

    result = _build(db_session, base_path, securities, months_before=7)

    assert result.status == "refused" and result.dataset_version_id is None
    assert "7 calendar month(s) of sessions before it" in result.errors[0]
    assert _registered(db_session) == []


def test_securities_that_reach_the_holdout_are_refused(
    db_session: Session, base_path: Path, made, monkeypatch: pytest.MonkeyPatch
) -> None:
    securities, manifest, _ = made
    monkeypatch.setattr(module, "HOLDOUT_START", manifest.end)

    result = _build(db_session, base_path, securities)

    assert result.status == "refused" and "the holdout" in result.errors[0]
    assert _registered(db_session) == []


def test_files_that_do_not_hold_what_the_manifest_says_are_not_ranked(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made
    repository = ParquetSecuritiesRepository(base_path=base_path)
    name = repository.part_names(securities)[0]
    part = repository.read_part(securities, name)
    pq.write_table(part.slice(1), repository.part_path(securities, name))

    with pytest.raises(ValueError, match="the parts hold .* bars, the manifest"):
        _build(db_session, base_path, securities)

    assert _registered(db_session) == []


def test_what_does_not_read_back_as_worked_out_is_not_registered(
    db_session: Session, base_path: Path, made, monkeypatch: pytest.MonkeyPatch
) -> None:
    securities, _, _ = made
    read = ParquetSecurityRanksRepository.read_table

    def one_row_short(self: ParquetSecurityRanksRepository, version: str) -> pa.Table:
        return read(self, version).slice(1)

    monkeypatch.setattr(ParquetSecurityRanksRepository, "read_table", one_row_short)

    with pytest.raises(ValueError, match="does not read back"):
        _build(db_session, base_path, securities)

    assert _registered(db_session) == []
    root = base_path / "security_ranks"
    assert not root.exists() or not any(root.rglob("*.parquet"))


# ------------------------------------------------------------------ hand-made tables

DAYS = [day for day in world._sessions(date(2021, 1, 4), date(2021, 3, 31))]
SPRING = date(2021, 3, 1)


def _bars(rows: list[tuple[int, date, float, float]]) -> pa.Table:
    return pa.table(
        {
            "security_id": [row[0] for row in rows],
            "symbol": ["X"] * len(rows),
            "asof": [date(2021, 3, 31)] * len(rows),
            "session": [row[1] for row in rows],
            "close": [row[2] for row in rows],
            "volume": [row[3] for row in rows],
            "trade_count": [5] * len(rows),
        },
        schema=SECURITIES_SCHEMA,
    )


class _Files:
    """Stands in for the securities' files: hand-made parts."""

    def __init__(self, parts: list[pa.Table]) -> None:
        self.parts = {f"securities-{number:05d}": part for number, part in enumerate(parts, 1)}

    def part_names(self, version: str) -> list[str]:
        return sorted(self.parts)

    def read_part(self, version: str, name: str) -> pa.Table:
        return self.parts[name]


def _work_out(
    session: Session, parts: list[pa.Table], *, named: dict[int, int] | None = None
) -> tuple[list[Row], Any]:
    """Ranks a month's first sessions on one month before, from hand-made parts. The
    manifest names each security with the bars the parts hold, or with ``named``."""
    held: dict[int, int] = {}
    for part in parts:
        for security_id in part["security_id"].to_pylist():
            held[security_id] = held.get(security_id, 0) + 1
    manifest = SecuritiesManifest(
        bar_lookups="bar_lookups_x",
        bar_lookups_content_hash="0" * 64,
        listed_companies="listed_companies_x",
        index_name="test500",
        start=DAYS[0],
        end=DAYS[-1],
        settings=SecuritiesSettings(),
        securities=[
            Security(
                security_id=security_id,
                first_session=DAYS[0],
                last_session=DAYS[-1],
                bars=bars,
                traded_bars=bars,
            )
            for security_id, bars in sorted((held if named is None else named).items())
        ],
    )
    service = SecurityRanksService(session, base_path="unused", months_before=1)
    service._securities = _Files(parts)  # type: ignore[assignment]
    table, report = service.work_out(
        Securities(dataset_version_id="securities_x", content_hash="1" * 64, manifest=manifest)
    )
    return [tuple(row.values()) for row in table.to_pylist()], report  # type: ignore[misc]


def test_of_two_that_trade_the_same_the_lower_number_comes_first(db_session: Session) -> None:
    rows = [(one, day, 10.0, 100.0) for one in (7, 3, 5) for day in DAYS]
    rows = [(one, day, 20.0 if one == 5 else close, volume) for one, day, close, volume in rows]

    ranked, _ = _work_out(db_session, [_bars(rows)])

    on_march = [(row[1], row[2]) for row in ranked if row[0] == SPRING]
    assert on_march == [(5, 1), (3, 2), (7, 3)]


def test_a_bar_with_no_volume_is_a_bar_and_a_day_of_nothing_traded(db_session: Session) -> None:
    february = [day for day in DAYS if day.month == 2]
    # Security 1 trades every day. Security 2 has a bar every day and volume on a
    # quarter of them: bars, and a middle day of nothing traded.
    rows = [(1, day, 10.0, 100.0) for day in DAYS]
    rows += [(2, day, 10.0, 100.0 if number % 4 == 0 else 0.0) for number, day in enumerate(DAYS)]
    # Security 3 has volume on all but three of February's sessions.
    rows += [(3, day, 50.0, 0.0 if day in february[:3] else 100.0) for day in DAYS]

    ranked, report = _work_out(db_session, [_bars(rows)])

    on_march = {row[1]: row for row in ranked if row[0] == SPRING}
    assert sorted(on_march) == [1, 3]
    assert on_march[3][2:] == (1, 5000.0, len(february), len(february), len(february) - 3)
    assert on_march[1][2:] == (2, 1000.0, len(february), len(february), len(february))
    assert (report.securities_ever_ranked, report.securities_never_ranked) == (2, 1)


def test_a_security_whose_bars_lie_in_two_parts_is_ranked_whole(db_session: Session) -> None:
    rows = [(1, day, 10.0, 100.0) for day in DAYS] + [(2, day, 30.0, 100.0) for day in DAYS]
    whole, _ = _work_out(db_session, [_bars(rows)])

    cut = len(DAYS) + 10
    split, _ = _work_out(db_session, [_bars(rows[:cut]), _bars(rows[cut:])])

    assert split == whole and [row[1] for row in whole if row[0] == SPRING] == [2, 1]


def test_bars_the_manifest_does_not_account_for_are_not_ranked(db_session: Session) -> None:
    rows = [(1, day, 10.0, 100.0) for day in DAYS]
    with pytest.raises(ValueError, match="two bars of one day"):
        _work_out(db_session, [_bars([*rows[:-1], rows[0]])])
    with pytest.raises(ValueError, match="a security the manifest lacks"):
        _work_out(db_session, [_bars(rows)], named={2: len(rows)})
    with pytest.raises(ValueError, match="the parts hold"):
        _work_out(db_session, [_bars(rows)], named={1: len(rows) + 1})
    with pytest.raises(ValueError, match="is no amount"):
        _work_out(db_session, [_bars([*rows[:-1], (1, DAYS[-1], float("nan"), 100.0)])])


def test_no_bar_at_all_is_no_rank_day(db_session: Session) -> None:
    ranked, report = _work_out(db_session, [], named={})

    assert ranked == [] and (report.sessions, report.rank_days, report.rows) == (0, 0, 0)
    assert (report.first_session, report.first_rank_day) == (None, None)


# ------------------------------------------------------------------ the content hash


def _ranks(rows: list[tuple[date, int, int, float]]) -> pa.Table:
    return pa.table(
        {
            "rank_day": [row[0] for row in rows],
            "security_id": [row[1] for row in rows],
            "rank": [row[2] for row in rows],
            "middle_dollars": [row[3] for row in rows],
            "window_sessions": [60] * len(rows),
            "window_bars": [60] * len(rows),
            "window_traded_bars": [59] * len(rows),
        },
        schema=SECURITY_RANKS_SCHEMA,
    )


def test_the_content_hash_is_of_the_ranks_whatever_order_the_rows_are_in() -> None:
    rows = [(SPRING, 4, 1, 900.0), (SPRING, 2, 2, 500.0), (date(2021, 4, 1), 2, 1, 700.0)]

    value = security_ranks_content_hash(_ranks(rows))

    assert len(value) == 64 and value == security_ranks_content_hash(_ranks(rows[::-1]))
    for changed in (
        [(SPRING, 4, 1, 900.5), *rows[1:]],
        [(SPRING, 5, 1, 900.0), *rows[1:]],
        [(date(2021, 3, 2), 4, 1, 900.0), *rows[1:]],
        rows[:2],
    ):
        assert security_ranks_content_hash(_ranks(changed)) != value


# ------------------------------------------------------------------ the order read


def test_a_file_whose_rows_lie_out_of_order_reads_back_in_rank_order(base_path: Path) -> None:
    later = date(2021, 4, 1)
    rows = [
        (later, 2, 1, 700.0),
        (SPRING, 2, 2, 500.0),
        (later, 4, 2, 600.0),
        (SPRING, 4, 1, 900.0),
    ]
    version = generate_dataset_version(SECURITY_RANKS_DATASET.dataset_key)
    write_table(_ranks(rows), SECURITY_RANKS_DATASET, base_path, version)

    read = ParquetSecurityRanksRepository(base_path=base_path).read_table(version)

    assert [(row["rank_day"], row["rank"], row["security_id"]) for row in read.to_pylist()] == [
        (SPRING, 1, 4),
        (SPRING, 2, 2),
        (later, 1, 2),
        (later, 2, 4),
    ]


def test_ranks_of_a_real_size_read_back_in_the_order_worked_out(base_path: Path) -> None:
    # The writer lays a table of this size down in several batches, and on several
    # threads not always in their order: found on the worker, 2026-12-04.
    days, a_day = 40, 5_000
    first = (date(2016, 4, 1) - date(1970, 1, 1)).days
    table = pa.Table.from_arrays(
        [
            pa.array(np.repeat(first + 30 * np.arange(days), a_day), type=pa.int32()).cast(
                pa.date32()
            ),
            pa.array(np.tile(np.arange(a_day, 0, -1), days), type=pa.int32()),
            pa.array(np.tile(np.arange(1, a_day + 1), days), type=pa.int32()),
            pa.array(np.tile(np.linspace(9e9, 1e3, a_day), days), type=pa.float64()),
            pa.array(np.full(days * a_day, 62), type=pa.int32()),
            pa.array(np.full(days * a_day, 62), type=pa.int32()),
            pa.array(np.full(days * a_day, 61), type=pa.int32()),
        ],
        schema=SECURITY_RANKS_SCHEMA,
    )
    version = generate_dataset_version(SECURITY_RANKS_DATASET.dataset_key)
    write_table(table, SECURITY_RANKS_DATASET, base_path, version)

    read = ParquetSecurityRanksRepository(base_path=base_path).read_table(version)

    assert read.num_rows == days * a_day
    assert read.equals(table)
    assert security_ranks_content_hash(read) == security_ranks_content_hash(table)
