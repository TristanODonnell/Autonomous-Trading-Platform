"""DividendDatesService: the ex-dividend dates of a daily history, read from its two
closes and the provider's records, into one versioned dataset."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from autonomous_trading_platform.application.services import dividend_dates_service as module
from autonomous_trading_platform.application.services.daily_history_loader import (
    load_daily_history,
)
from autonomous_trading_platform.application.services.daily_history_service import (
    ADJUSTED,
    DailyHistoryService,
)
from autonomous_trading_platform.application.services.dividend_dates_loader import (
    DividendDatesLoadError,
    load_dividend_dates,
)
from autonomous_trading_platform.application.services.dividend_dates_service import (
    DividendDatesService,
    dividend_dates_content_hash,
    dividend_dates_table,
    read_records,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.dividend_dates import (
    DIVIDEND_DATES_LIFECYCLE,
    DIVIDEND_DATES_SOURCE,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet.repositories.parquet_dividend_dates_repository import (
    ParquetDividendDatesRepository,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    parse_membership_csv,
)

_NEW_YORK = ZoneInfo("America/New_York")
START = date(2023, 3, 1)
END = date(2023, 5, 31)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

MEMBERSHIP = [
    "ticker,start_date,end_date",
    "MOVED,2000-01-03,",  # its dividend has no record under this ticker
    "PAYS,2000-01-03,",  # two dividends, each with its record
    "QUIET,2000-01-03,",  # pays nothing
    "REUSED,2000-01-03,",  # another company's record under its ticker
    "SPLIT,2000-01-03,",  # two for one, with the split's record
]


def _weekdays(first: date, last: date) -> list[date]:
    days = []
    day = first
    while day <= last:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


SESSIONS = _weekdays(START, END)  # 66 of them


def _bars(
    base: float, *, pays: dict[int, float] | None = None, split_at: int | None = None
) -> list[dict[str, Any]]:
    """A ticker's bars as the provider restates them: each dividend scales every earlier
    restated close by ``1 - d / close before``, and a restated close is rounded to a cent."""
    close = [round(base + 0.25 * index, 2) for index in range(len(SESSIONS))]
    factor = [1.0] * len(SESSIONS)
    if split_at is not None:
        for index in range(len(SESSIONS)):
            if index >= split_at:
                close[index] = round(close[index] / 2, 2)
            else:
                factor[index] *= 0.5
    for at, cash in (pays or {}).items():
        for index in range(at):
            factor[index] *= 1 - cash / close[at - 1]
    return [
        {
            "day": day,
            "close": close[index],
            "adjusted_close": round(close[index] * factor[index], 2),
        }
        for index, day in enumerate(SESSIONS)
    ]


def _world() -> dict[str, list[dict[str, Any]]]:
    return {
        "MOVED": _bars(60.0, pays={30: 0.30}),
        "PAYS": _bars(100.0, pays={20: 0.50, 50: 0.50}),
        "QUIET": _bars(40.0),
        "REUSED": _bars(80.0),
        "SPLIT": _bars(200.0, split_at=40),
    }


class _Bars:
    """Stands in for the provider's daily bars."""

    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world

    def fetch_bars(self, symbols, *, start, end, adjustment=None, asof=None):
        return {
            symbol: [
                (
                    datetime.combine(bar["day"], time.min, tzinfo=_NEW_YORK).astimezone(UTC),
                    bar["adjusted_close"] if adjustment == ADJUSTED else bar["close"],
                    1000.0,
                    7,
                )
                for bar in self.world[symbol]
            ]
            for symbol in symbols
            if symbol in self.world
        }


def _dividend(number: int, symbol: str, day: date, rate: Any, **more: Any) -> dict[str, Any]:
    return {
        "id": f"div-{number}",
        "symbol": symbol,
        "ex_date": day.isoformat(),
        "process_date": day.isoformat(),
        "rate": rate,
        "special": False,
        "foreign": False,
        **more,
    }


def _records() -> dict[str, list[dict[str, Any]]]:
    """What the provider holds, in its own shape: one list per kind."""
    return {
        "cash_dividends": [
            _dividend(1, "PAYS", SESSIONS[20], 0.50),
            _dividend(2, "PAYS", SESSIONS[50], 0.50),
            _dividend(3, "REUSED", SESSIONS[25], 0.30),
        ],
        "forward_splits": [
            {
                "id": "split-1",
                "symbol": "SPLIT",
                "ex_date": SESSIONS[40].isoformat(),
                "new_rate": 2,
                "old_rate": 1,
            }
        ],
    }


class _Provider:
    """Stands in for the provider's corporate actions: returns the records of the
    tickers asked for, and keeps what it was asked."""

    def __init__(self, records: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.records = _records() if records is None else records
        self.calls: list[tuple[tuple[str, ...], date, date]] = []

    def fetch(self, symbols, *, start, end):
        self.calls.append((tuple(symbols), start, end))
        return {
            kind: [item for item in items if item.get("symbol") in symbols]
            for kind, items in self.records.items()
        }


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def history(db_session: Session, base_path: Path) -> str:
    """A daily history of the five tickers, built as the command builds one."""
    result = DailyHistoryService(
        db_session,
        base_path=base_path,
        source=_Bars(_world()),
        feed="sip",
        constituents=parse_membership_csv(MEMBERSHIP, index_name="test500"),
        trading_days=_weekdays,
    ).build(start=START, end=END, now_utc=NOW)
    assert result.status == "created" and result.dataset_version_id is not None
    return result.dataset_version_id


def _build(session: Session, base_path: Path, history: str, provider: _Provider | None = None):
    return DividendDatesService(session, base_path=base_path, source=provider or _Provider()).build(
        daily_history=history, now_utc=NOW
    )


def _row(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _files(base_path: Path) -> list[Path]:
    root = ParquetDividendDatesRepository(base_path=base_path).version_root("any").parent
    return sorted(root.rglob("*.parquet"))


# --------------------------------------------------------------------- what is asked for


def test_a_plan_counts_the_names_and_asks_nothing(
    db_session: Session, base_path: Path, history: str
):
    provider = _Provider()
    result = DividendDatesService(db_session, base_path=base_path, source=provider).build(
        daily_history=history, now_utc=NOW, plan_only=True
    )
    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.daily_history, result.first_day, result.last_day) == (history, START, END)
    assert (result.tickers, result.requests) == (5, 1)
    assert provider.calls == [] and result.report is None and _files(base_path) == []


def test_the_records_are_asked_for_in_batches_of_tickers_over_the_historys_window(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(module, "BATCH_SIZE", 2)
    provider = _Provider()
    result = _build(db_session, base_path, history, provider)
    assert result.status == "created" and result.requests == 3
    assert provider.calls == [
        (("MOVED", "PAYS"), START, END),
        (("QUIET", "REUSED"), START, END),
        (("SPLIT",), START, END),
    ]


def test_with_no_source_handed_in_the_platforms_own_client_is_asked(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    from autonomous_trading_platform.ingestion.corporate_actions.clients import (
        alpaca_corporate_action_client as client,
    )

    asked: list[dict[str, Any]] = []

    def _fetch(**kwargs: Any) -> dict[str, Any]:
        asked.append(kwargs)
        return {"corporate_actions": _records(), "next_page_token": None}

    monkeypatch.setattr(client, "fetch_corporate_actions", _fetch)
    result = DividendDatesService(db_session, base_path=base_path).build(
        daily_history=history, now_utc=NOW
    )
    assert result.status == "created"
    # Every kind of record is asked for: no ``types`` narrows it to dividends.
    assert asked == [
        {
            "start": "2023-03-01",
            "end": "2023-05-31",
            "symbols": ["MOVED", "PAYS", "QUIET", "REUSED", "SPLIT"],
        }
    ]


# --------------------------------------------------------------------- a build


def test_a_build_writes_one_file_and_registers_it(
    db_session: Session, base_path: Path, history: str
):
    result = _build(db_session, base_path, history)
    assert result.status == "created" and result.errors == []
    version_id = result.dataset_version_id
    assert version_id is not None and version_id.startswith("dividend_dates_")
    assert len(_files(base_path)) == 1

    row = _row(db_session, version_id)
    assert (row.dataset_name, row.source) == ("dividend_dates", DIVIDEND_DATES_SOURCE)
    assert (row.price_basis, row.interval) == (PriceBasis.RAW, BarInterval.ONE_DAY)
    assert (row.date_coverage_start, row.date_coverage_end) == (START, END)
    # The tickers with a dividend of their own: PAYS and MOVED.
    assert row.validation_status == "validated" and row.symbol_coverage == 2
    assert row.source_manifest["daily_history"] == history
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == DIVIDEND_DATES_LIFECYCLE
    assert metadata["content_hash"] == result.content_hash
    assert (metadata["daily_history"], metadata["source_versions"]) == (history, [history])
    assert (
        metadata["daily_history_content_hash"]
        == load_daily_history(db_session, history, base_path=base_path).content_hash
    )
    assert metadata["rows"] == 4 and metadata["registry_stand_ins"] == ["price_basis"]
    assert metadata["rule"] == {
        "half_cent": 0.005,
        "rounding_slack": 1.02,
        "amount_tolerance": 0.02,
        "tells_from": 2.0,
        "largest_dividend_step": 0.10,
    }
    assert metadata["report"]["confirmed"] == 2


def test_the_file_holds_each_date_with_what_it_was_read_as(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    rows = ParquetDividendDatesRepository(base_path=base_path).read_table(version_id).to_pylist()
    assert [
        (r["symbol"], r["session"], r["verdict"], r["cash"], r["records"], r["special"])
        for r in rows
    ] == [
        ("MOVED", SESSIONS[30], "price_only", None, 0, None),
        ("PAYS", SESSIONS[20], "confirmed", 0.50, 1, False),
        ("PAYS", SESSIONS[50], "confirmed", 0.50, 1, False),
        ("REUSED", SESSIONS[25], "disagrees", 0.30, 1, False),
    ]
    pays = rows[1]
    # The close as traded of the session before, and the part of it the dividend took.
    assert pays["close_before"] == 100.0 + 0.25 * 19
    assert pays["part"] == pytest.approx(0.50 / pays["close_before"], abs=pays["allowance"])
    # Another company's record: no step that day.
    assert abs(rows[3]["part"]) <= rows[3]["allowance"]


def test_the_report_says_where_the_two_sources_agree(
    db_session: Session, base_path: Path, history: str
):
    report = _build(db_session, base_path, history).report
    assert report is not None
    assert (report.names, report.names_with_dates) == (5, 2)
    assert report.sessions_read == 5 * (len(SESSIONS) - 1)
    assert (report.records, report.record_days, report.record_days_outside) == (3, 3, 0)
    assert (report.confirmed, report.price_only, report.too_small, report.disagrees) == (2, 1, 0, 1)
    assert [(n.symbol, n.dates, n.first, n.last) for n in report.disagreeing] == [
        ("REUSED", 1, SESSIONS[25], SESSIONS[25])
    ]
    assert [(n.symbol, n.dates) for n in report.price_only_names] == [("MOVED", 1)]
    # The split has its record, so its step is no dividend and no unexplained split.
    assert (report.other_record_steps, report.split_like_count) == (1, 0)
    # Rounding left nothing the other way.
    assert report.other_way_count == 0
    assert [(y.year, y.confirmed, y.price_only, y.disagrees) for y in report.by_year] == [
        (2023, 2, 1, 1)
    ]
    assert (report.records_not_read, report.records_outside_window) == (0, 0)


# --------------------------------------------------------------------- the records


def test_a_record_is_kept_by_its_ex_date_and_read_once(
    db_session: Session, base_path: Path, history: str
):
    plain = _build(db_session, base_path, history)
    records = _records()
    records["cash_dividends"] += [
        _dividend(1, "PAYS", SESSIONS[20], 0.50),  # the same id again: read once
        _dividend(7, "PAYS", END + timedelta(days=10), 0.50),  # after the window
        _dividend(8, "PAYS", START - timedelta(days=40), 0.50),  # before it
        _dividend(9, "QUIET", SESSIONS[10], 0),  # no amount
        {"id": "div-10", "symbol": "QUIET", "rate": 0.2},  # no day
    ]
    records["worthless_removals"] = [{"id": "w-1", "symbol": "QUIET"}]  # a kind not known
    result = _build(db_session, base_path, history, _Provider(records))
    assert result.report is not None
    assert (result.report.records, result.report.record_days) == (3, 3)
    assert (result.report.records_outside_window, result.report.records_not_read) == (2, 3)
    # The dates are the same, so nothing new is written.
    assert result.status == "up_to_date"
    assert result.dataset_version_id == plain.dataset_version_id


def test_read_records_takes_dividends_and_the_days_of_every_other_kind():
    fetched = [
        {"cash_dividends": [_dividend(1, "aaa", SESSIONS[5], "0.25", special=True)]},
        {
            "cash_dividends": [_dividend(1, "AAA", SESSIONS[5], 0.25)],  # a second batch
            "spin_offs": [
                {"id": "spin-1", "source_symbol": "BBB", "ex_date": SESSIONS[6].isoformat()}
            ],
            "name_changes": [
                {"id": "name-1", "old_symbol": "CCC", "process_date": SESSIONS[7].isoformat()}
            ],
        },
    ]
    dividends, other_days, counts = read_records(fetched, first_day=START, last_day=END)
    assert dividends.to_dict("records") == [
        {"symbol": "AAA", "session": SESSIONS[5], "cash": 0.25, "special": True}
    ]
    assert other_days == {("BBB", SESSIONS[6]), ("CCC", SESSIONS[7])}
    assert counts == {"records_not_read": 0, "records_outside_window": 0}
    nothing, no_days, _ = read_records([], first_day=START, last_day=END)
    assert nothing.empty and list(nothing.columns) == ["symbol", "session", "cash", "special"]
    assert no_days == set()


def test_an_item_that_is_no_record_is_counted_and_stops_nothing():
    """The provider's answer is read as it comes. One odd item must not end a build
    after every request has been made."""
    fetched: list[Any] = [
        {"cash_dividends": [None, 7, "text", _dividend(1, "AAA", SESSIONS[5], 0.25)]}
    ]
    dividends, other_days, counts = read_records(fetched, first_day=START, last_day=END)
    assert dividends["symbol"].tolist() == ["AAA"] and other_days == set()
    assert counts == {"records_not_read": 3, "records_outside_window": 0}


# --------------------------------------------------------------------- one version per content


def test_the_same_dates_again_write_nothing_and_a_changed_record_is_a_new_version(
    db_session: Session, base_path: Path, history: str
):
    first = _build(db_session, base_path, history)
    again = _build(db_session, base_path, history)
    assert again.status == "up_to_date" and again.dataset_version_id == first.dataset_version_id
    assert again.content_hash == first.content_hash and len(_files(base_path)) == 1

    records = _records()
    records["cash_dividends"][1]["rate"] = 0.25  # the provider amends an amount
    changed = _build(db_session, base_path, history, _Provider(records))
    assert changed.status == "created" and changed.content_hash != first.content_hash
    assert changed.dataset_version_id != first.dataset_version_id
    assert changed.report is not None and changed.report.disagrees == 2
    assert len(_files(base_path)) == 2


def test_the_content_hash_covers_every_value_and_not_the_order(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    table = ParquetDividendDatesRepository(base_path=base_path).read_table(version_id)
    frame = table.to_pandas()
    base = dividend_dates_content_hash(dividend_dates_table(frame))
    assert base == dividend_dates_content_hash(table)
    shuffled = frame.sample(frac=1.0, random_state=3).reset_index(drop=True)
    assert dividend_dates_content_hash(dividend_dates_table(shuffled)) == base

    def _changed(column: str, value: Any, at: int = 1) -> str:
        changed = frame.copy()
        changed[column] = changed[column].astype(object)
        changed.loc[at, column] = value
        return dividend_dates_content_hash(dividend_dates_table(changed))

    for column, value in (
        ("symbol", "ZZZ"),
        ("session", frame.loc[1, "session"] + timedelta(days=400)),
        ("verdict", "too_small"),
        ("part", frame.loc[1, "part"] + 1e-6),
        ("allowance", frame.loc[1, "allowance"] + 1e-6),
        ("close_before", frame.loc[1, "close_before"] + 0.01),
        ("cash", 0.51),
        ("records", 2),
        ("special", True),
    ):
        assert _changed(column, value) != base, column
    # A date with no record is not one with a record of nothing.
    assert _changed("cash", 0.0, at=0) != base
    assert _changed("special", False, at=0) != base


# --------------------------------------------------------------------- refusals


def test_a_history_that_is_not_registered_is_refused(db_session: Session, base_path: Path):
    provider = _Provider()
    result = _build(db_session, base_path, "daily_history_nope", provider)
    assert result.status == "refused" and result.daily_history == "daily_history_nope"
    assert "is not registered" in result.errors[0]
    assert provider.calls == [] and _files(base_path) == []


def test_a_history_that_reaches_the_holdout_is_refused_before_any_request(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    """A daily history cannot be built past the holdout. One that says it was is not
    read all the same."""
    real = load_daily_history(db_session, history, base_path=base_path)
    for last_day in (HOLDOUT_START, HOLDOUT_START + timedelta(days=30)):
        monkeypatch.setattr(
            module,
            "load_daily_history",
            lambda *args, last_day=last_day, **kwargs: dataclasses.replace(real, last_day=last_day),
        )
        provider = _Provider()
        result = _build(db_session, base_path, history, provider)
        assert result.status == "refused"
        assert f"nothing from {HOLDOUT_START} on" in result.errors[0]
        assert provider.calls == [] and _files(base_path) == []
    # The day before it is the last a history may end on.
    monkeypatch.setattr(
        module,
        "load_daily_history",
        lambda *args, **kwargs: dataclasses.replace(
            real, last_day=HOLDOUT_START - timedelta(days=1)
        ),
    )
    assert _build(db_session, base_path, history).status == "created"


def test_a_history_with_no_dividend_date_is_refused(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    real = load_daily_history(db_session, history, base_path=base_path)
    quiet = real.frame[real.frame["symbol"] == "QUIET"].reset_index(drop=True)
    monkeypatch.setattr(
        module, "load_daily_history", lambda *args, **kwargs: dataclasses.replace(real, frame=quiet)
    )
    result = _build(db_session, base_path, history, _Provider({}))
    assert result.status == "refused" and "no dividend date was read" in result.errors[0]
    assert _files(base_path) == []

    nothing = pd.DataFrame(columns=real.frame.columns)
    monkeypatch.setattr(
        module,
        "load_daily_history",
        lambda *args, **kwargs: dataclasses.replace(real, frame=nothing),
    )
    empty = _build(db_session, base_path, history, _Provider({}))
    assert empty.status == "refused" and empty.errors == ["the daily history holds no bar"]


def test_a_build_that_cannot_be_registered_leaves_no_file(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    """A version on disk that the database does not know could be read by nothing, and
    would never be cleaned up."""

    class _Refuses:
        def __init__(self, session: Session) -> None:
            pass

        def register(self, version: Any) -> None:
            raise RuntimeError("the registry said no")

    monkeypatch.setattr(module, "DatasetRegistrationService", _Refuses)
    with pytest.raises(RuntimeError, match="the registry said no"):
        _build(db_session, base_path, history)
    assert _files(base_path) == []
    assert DividendDatesService(db_session, base_path=base_path).latest_build() is None


def test_a_worker_reset_keeps_a_dividend_dates_table():
    """A test names the dates it ran on by version id, and the provider's records can be
    amended: a second build is not promised to give the same dates."""
    assert DIVIDEND_DATES_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


# --------------------------------------------------------------------- loading


def test_a_built_table_is_loaded_with_the_history_it_was_read_from(
    db_session: Session, base_path: Path, history: str
):
    built = _build(db_session, base_path, history)
    assert built.dataset_version_id is not None
    loaded = load_dividend_dates(db_session, built.dataset_version_id, base_path=base_path)
    assert loaded.dataset_version_id == built.dataset_version_id
    assert loaded.content_hash == built.content_hash
    assert loaded.daily_history == history
    assert (
        loaded.daily_history_content_hash
        == load_daily_history(db_session, history, base_path=base_path).content_hash
    )
    frame = loaded.frame
    assert dividend_dates_content_hash(dividend_dates_table(frame)) == built.content_hash
    pays = frame[frame["symbol"] == "PAYS"].sort_values("session")
    assert pays["session"].tolist() == [SESSIONS[20], SESSIONS[50]]
    assert set(pays["verdict"]) == {"confirmed"}


def test_a_version_that_is_not_registered_or_not_a_dividend_dates_table_is_refused(
    db_session: Session, base_path: Path, history: str
):
    with pytest.raises(DividendDatesLoadError, match="is not registered"):
        load_dividend_dates(db_session, "dividend_dates_nope", base_path=base_path)
    # A daily history's version id where the dates table's is asked for.
    with pytest.raises(DividendDatesLoadError, match="not a\s+dividend dates table"):
        load_dividend_dates(db_session, history, base_path=base_path)


def test_a_table_not_validated_or_without_what_it_was_read_from_is_refused(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    assert version_id is not None
    row = _row(db_session, version_id)
    row.validation_status = "pending"
    db_session.flush()
    with pytest.raises(DividendDatesLoadError, match="'pending', not validated"):
        load_dividend_dates(db_session, version_id, base_path=base_path)
    row.validation_status = "validated"
    whole = dict(row.metadata_json)
    for key in ("content_hash", "daily_history", "daily_history_content_hash"):
        row.metadata_json = {k: v for k, v in whole.items() if k != key}
        flag_modified(row, "metadata_json")
        db_session.flush()
        with pytest.raises(DividendDatesLoadError, match="without its content hash"):
            load_dividend_dates(db_session, version_id, base_path=base_path)


def test_a_table_whose_file_was_changed_or_removed_is_refused(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    assert version_id is not None
    root = ParquetDividendDatesRepository(base_path=base_path).version_root(version_id)
    (path,) = list(root.rglob("*.parquet"))
    table = pq.read_table(path)
    verdicts = table["verdict"].to_pylist()
    verdicts[0] = "disagrees" if verdicts[0] != "disagrees" else "confirmed"
    index = table.schema.get_field_index("verdict")
    changed = table.set_column(index, "verdict", pa.array(verdicts, type=table.schema[index].type))
    pq.write_table(changed, path)
    with pytest.raises(DividendDatesLoadError, match="does not match its registration"):
        load_dividend_dates(db_session, version_id, base_path=base_path)

    pq.write_table(table.drop_columns(["verdict"]), path)
    with pytest.raises(DividendDatesLoadError, match=r"lacks column\(s\) \['verdict'\]"):
        load_dividend_dates(db_session, version_id, base_path=base_path)

    path.unlink()
    with pytest.raises(DividendDatesLoadError, match="has no file under"):
        load_dividend_dates(db_session, version_id, base_path=base_path)
