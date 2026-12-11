"""EarningsDatesService: the results announcements of a daily history's tickers, read
from the SEC's filing lists into one versioned dataset. The SEC is stood in for: no
request leaves a test."""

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

from autonomous_trading_platform.application.services import earnings_dates_service as module
from autonomous_trading_platform.application.services.bench_loader import load_bench
from autonomous_trading_platform.application.services.daily_history_loader import (
    load_daily_history,
)
from autonomous_trading_platform.application.services.daily_history_service import (
    ADJUSTED,
    DailyHistoryService,
)
from autonomous_trading_platform.application.services.earnings_dates_loader import (
    EarningsDatesLoadError,
    load_earnings_dates,
)
from autonomous_trading_platform.application.services.earnings_dates_service import (
    EarningsDatesService,
    earnings_dates_content_hash,
    earnings_dates_table,
)
from autonomous_trading_platform.application.services.securities_loader import (
    SecuritiesLoadError,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    EARNINGS_DATES_LIFECYCLE,
    EARNINGS_DATES_SOURCE,
    CompanyFiling,
    CompanyFilings,
)
from autonomous_trading_platform.ingestion.filings.clients.edgar_client import EdgarRefused
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet.repositories.parquet_earnings_dates_repository import (
    ParquetEarningsDatesRepository,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    parse_membership_csv,
)
from tests.application.services import test_bench_service as bench_world

_NEW_YORK = ZoneInfo("America/New_York")
START = date(2023, 3, 1)
END = date(2023, 5, 31)
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)

MEMBERSHIP = [
    "ticker,start_date,end_date",
    "AAA,2000-01-03,",  # announces before the open
    "BBB,2000-01-03,",  # announces after the close
    "GONE,2000-01-03,",  # the SEC's list does not hold it
    "TAKEN,2000-01-03,",  # the list gives its ticker to a company that came later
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


class _Bars:
    """Stands in for the provider's daily bars: every ticker has one every session."""

    def fetch_bars(self, symbols, *, start, end, adjustment=None, asof=None):
        return {
            symbol: [
                (
                    datetime.combine(day, time.min, tzinfo=_NEW_YORK).astimezone(UTC),
                    50.0 + 0.1 * index + (0.0 if adjustment == ADJUSTED else 0.0),
                    1000.0,
                    7,
                )
                for index, day in enumerate(SESSIONS)
            ]
            for symbol in symbols
        }


def _filing(day: date, clock: str, *, items: str = "2.02,9.01", form: str = "8-K") -> CompanyFiling:
    hour, minute = (int(part) for part in clock.split(":"))
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=_NEW_YORK)
    return CompanyFiling(
        form=form,
        items=items.split(","),
        accepted_at=local.astimezone(UTC),
        accession=f"{form}-{day.isoformat()}-{clock}",
    )


def _companies() -> dict[int, CompanyFilings]:
    return {
        1: CompanyFilings(
            cik=1,
            first_filed=date(1998, 2, 2),
            filings=[
                _filing(SESSIONS[10], "07:00"),
                _filing(SESSIONS[40], "08:15"),
                _filing(SESSIONS[12], "09:00", items="5.02"),
            ],
        ),
        2: CompanyFilings(
            cik=2, first_filed=date(2005, 6, 1), filings=[_filing(SESSIONS[20], "16:30")]
        ),
        # Its first filing came after the history looked the ticker up.
        3: CompanyFilings(
            cik=3, first_filed=END + timedelta(days=30), filings=[_filing(SESSIONS[30], "07:00")]
        ),
    }


class _Sec:
    """Stands in for the SEC's files: keeps what it was asked, and can refuse."""

    def __init__(
        self,
        companies: dict[int, CompanyFilings] | None = None,
        *,
        listed: dict[str, int] | None = None,
        refuses: int | None = None,
    ) -> None:
        self.listed = {"AAA": 1, "BBB": 2, "TAKEN": 3, "OTHER": 9} if listed is None else listed
        self.held = _companies() if companies is None else companies
        self.refuses = refuses
        self.requests = 0
        self.calls: list[Any] = []
        self.closed = False

    def companies(self) -> dict[str, int]:
        self.requests += 1
        self.calls.append("the list")
        return self.listed

    def filings(self, cik: int, *, since: date, forms: Any) -> CompanyFilings:
        self.requests += 1
        self.calls.append((cik, since, tuple(forms)))
        if cik == self.refuses:
            raise EdgarRefused(f"the SEC refused company {cik} (http 429): stopped")
        return self.held[cik]

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def history(db_session: Session, base_path: Path) -> str:
    """A daily history of the four tickers, built as the command builds one."""
    result = DailyHistoryService(
        db_session,
        base_path=base_path,
        source=_Bars(),
        feed="sip",
        constituents=parse_membership_csv(MEMBERSHIP, index_name="test500"),
        trading_days=_weekdays,
    ).build(start=START, end=END, now_utc=NOW)
    assert result.status == "created" and result.dataset_version_id is not None
    return result.dataset_version_id


def _build(session: Session, base_path: Path, history: str, sec: _Sec | None = None):
    return EarningsDatesService(session, base_path=base_path, source=sec or _Sec()).build(
        daily_history=history, now_utc=NOW
    )


def _row(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _files(base_path: Path) -> list[Path]:
    root = ParquetEarningsDatesRepository(base_path=base_path).version_root("any").parent
    return sorted(root.rglob("*.parquet"))


# --------------------------------------------------------------------- what is asked for


def test_a_plan_counts_the_tickers_and_asks_nothing(
    db_session: Session, base_path: Path, history: str
):
    sec = _Sec()
    result = EarningsDatesService(db_session, base_path=base_path, source=sec).build(
        daily_history=history, now_utc=NOW, plan_only=True
    )
    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.daily_history, result.first_day, result.last_day) == (history, START, END)
    assert (result.tickers, result.requests) == (4, 0)
    assert sec.calls == [] and result.report is None and _files(base_path) == []


def test_the_list_is_asked_for_once_and_each_matched_company_once(
    db_session: Session, base_path: Path, history: str
):
    sec = _Sec()
    said: list[str] = []
    result = EarningsDatesService(db_session, base_path=base_path, source=sec).build(
        daily_history=history, now_utc=NOW, progress=said.append
    )
    assert result.status == "created"
    # From the history's first day, and forms 8-K alone. GONE has no company to ask of.
    assert sec.calls == [
        "the list",
        (1, START, ("8-K",)),
        (2, START, ("8-K",)),
        (3, START, ("8-K",)),
    ]
    assert result.requests == 4 and said == ["company 0 of 3"]
    # A source handed in is the caller's to close.
    assert sec.closed is False


def test_with_no_source_handed_in_the_platforms_own_client_is_made_and_closed(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    sec = _Sec()
    monkeypatch.setattr(module, "_edgar", lambda: sec)
    result = EarningsDatesService(db_session, base_path=base_path).build(
        daily_history=history, now_utc=NOW
    )
    assert result.status == "created" and sec.closed is True


def test_without_a_contact_nothing_is_asked_and_nothing_is_built(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    result = EarningsDatesService(db_session, base_path=base_path).build(
        daily_history=history, now_utc=NOW
    )
    assert result.status == "refused" and "SEC_USER_AGENT is not set" in result.errors[0]
    assert _files(base_path) == []
    # A plan needs none: it asks nothing.
    planned = EarningsDatesService(db_session, base_path=base_path).build(
        daily_history=history, now_utc=NOW, plan_only=True
    )
    assert planned.status == "planned"


# --------------------------------------------------------------------- a build


def test_a_build_writes_one_file_and_registers_it(
    db_session: Session, base_path: Path, history: str
):
    result = _build(db_session, base_path, history)
    assert result.status == "created" and result.errors == []
    version_id = result.dataset_version_id
    assert version_id is not None and version_id.startswith("earnings_dates_")
    assert len(_files(base_path)) == 1

    row = _row(db_session, version_id)
    assert (row.dataset_name, row.source) == ("earnings_dates", EARNINGS_DATES_SOURCE)
    assert (row.price_basis, row.interval) == (PriceBasis.RAW, BarInterval.ONE_DAY)
    assert (row.validation_status, row.symbol_coverage) == ("validated", 2)
    assert (row.date_coverage_start, row.date_coverage_end) == (START, END)
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == EARNINGS_DATES_LIFECYCLE
    assert metadata["content_hash"] == result.content_hash and metadata["rows"] == 3
    assert metadata["daily_history"] == history and metadata["source_versions"] == [history]
    assert (
        metadata["daily_history_content_hash"]
        == load_daily_history(db_session, history, base_path=base_path).content_hash
    )
    assert metadata["rule"] == {"form": "8-K", "item": "2.02"}
    assert metadata["companies_from"] == module.FROM_THE_LIST
    assert metadata["registry_stand_ins"] == ["price_basis"]
    assert row.source_manifest["daily_history"] == history
    assert "securities" not in row.source_manifest
    service = EarningsDatesService(db_session, base_path=base_path)
    assert service.latest_build() == (version_id, result.content_hash)


def test_the_file_holds_each_announcement_on_the_session_it_is_first_traded(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    assert version_id is not None
    table = ParquetEarningsDatesRepository(base_path=base_path).read_table(version_id)
    rows = table.to_pylist()
    assert [(row["symbol"], row["session"], row["cik"], row["filings"]) for row in rows] == [
        ("AAA", SESSIONS[10], 1, 1),
        ("AAA", SESSIONS[40], 1, 1),
        # Accepted after the close: first traded the session after.
        ("BBB", SESSIONS[21], 2, 1),
    ]
    assert rows[2]["accession"] == f"8-K-{SESSIONS[20].isoformat()}-16:30"
    assert rows[2]["accepted_at"] == _filing(SESSIONS[20], "16:30").accepted_at


def test_the_report_says_who_was_matched_and_who_was_left_out(
    db_session: Session, base_path: Path, history: str
):
    report = _build(db_session, base_path, history).report
    assert report is not None
    assert (report.tickers, report.matched, report.companies) == (4, 2, 2)
    assert report.not_on_the_list_tickers == ["GONE"]
    assert report.later_company_tickers == ["TAKEN"]
    assert (report.filings, report.announcements, report.names_with_dates) == (3, 3, 2)
    assert (report.before_the_open, report.after_the_close) == (2, 1)
    row = _row(db_session, _build(db_session, base_path, history).dataset_version_id or "")
    assert row.metadata_json["report"]["later_company_tickers"] == ["TAKEN"]


# --------------------------------------------------------------------- one version per content


def test_the_same_dates_again_write_nothing_and_another_filing_is_a_new_version(
    db_session: Session, base_path: Path, history: str
):
    first = _build(db_session, base_path, history)
    again = _build(db_session, base_path, history)
    assert again.status == "up_to_date" and again.dataset_version_id == first.dataset_version_id
    assert again.content_hash == first.content_hash and len(_files(base_path)) == 1

    more = _companies()
    more[2].filings.append(_filing(SESSIONS[50], "07:30"))
    changed = _build(db_session, base_path, history, _Sec(more))
    assert changed.status == "created" and changed.content_hash != first.content_hash
    assert changed.dataset_version_id != first.dataset_version_id and len(_files(base_path)) == 2


def test_the_content_hash_covers_every_value_and_not_the_order():
    frame = pd.DataFrame(
        {
            "symbol": ["AAA", "AAA", "BBB"],
            "session": [SESSIONS[10], SESSIONS[40], SESSIONS[21]],
            "cik": [1, 1, 2],
            "accession": ["a-1", "a-2", "b-1"],
            "accepted_at": [
                _filing(SESSIONS[10], "07:00").accepted_at,
                _filing(SESSIONS[40], "08:15").accepted_at,
                _filing(SESSIONS[20], "16:30").accepted_at,
            ],
            "filings": [1, 2, 1],
        }
    )
    base = earnings_dates_content_hash(earnings_dates_table(frame))
    shuffled = frame.iloc[[2, 0, 1]].reset_index(drop=True)
    assert earnings_dates_content_hash(earnings_dates_table(shuffled)) == base
    other: dict[str, Any] = {
        "symbol": "AAB",
        "session": SESSIONS[11],
        "cik": 7,
        "accession": "a-9",
        "accepted_at": _filing(SESSIONS[10], "07:01").accepted_at,
        "filings": 3,
    }
    assert set(other) == set(frame.columns)
    for column, value in other.items():
        changed = frame.copy()
        changed.at[0, column] = value
        assert earnings_dates_content_hash(earnings_dates_table(changed)) != base, column


# --------------------------------------------------------------------- refusals


def test_a_history_that_is_not_registered_is_refused(db_session: Session, base_path: Path):
    sec = _Sec()
    result = _build(db_session, base_path, "daily_history_nope", sec)
    assert result.status == "refused" and result.daily_history == "daily_history_nope"
    assert "is not registered" in result.errors[0]
    assert sec.calls == [] and _files(base_path) == []


def test_a_history_that_reaches_the_holdout_is_refused_before_any_request(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    real = load_daily_history(db_session, history, base_path=base_path)
    for last_day in (HOLDOUT_START, HOLDOUT_START + timedelta(days=30)):
        monkeypatch.setattr(
            module,
            "load_daily_history",
            lambda *args, last_day=last_day, **kwargs: dataclasses.replace(real, last_day=last_day),
        )
        sec = _Sec()
        result = _build(db_session, base_path, history, sec)
        assert result.status == "refused"
        assert f"nothing from {HOLDOUT_START} on" in result.errors[0]
        assert sec.calls == [] and _files(base_path) == []
    nothing = pd.DataFrame(columns=real.frame.columns)
    monkeypatch.setattr(
        module,
        "load_daily_history",
        lambda *args, **kwargs: dataclasses.replace(real, frame=nothing),
    )
    empty = _build(db_session, base_path, history)
    assert empty.status == "refused" and empty.errors == ["the daily history holds no bar"]


def test_a_refusal_by_the_sec_stops_the_build_and_writes_nothing(
    db_session: Session, base_path: Path, history: str
):
    sec = _Sec(refuses=2)
    result = _build(db_session, base_path, history, sec)
    assert result.status == "refused" and "the SEC refused company 2" in result.errors[0]
    # Stopped there: the company after it was not asked for, and no part of a table kept.
    assert sec.calls[-1] == (2, START, ("8-K",)) and len(sec.calls) == 3
    assert _files(base_path) == []
    assert EarningsDatesService(db_session, base_path=base_path).latest_build() is None


def test_a_history_with_no_announcement_is_refused(
    db_session: Session, base_path: Path, history: str
):
    result = _build(db_session, base_path, history, _Sec(listed={}))
    assert result.status == "refused" and "no announcement was read" in result.errors[0]
    assert _files(base_path) == []


def test_a_build_that_cannot_be_registered_leaves_no_file(
    db_session: Session, base_path: Path, history: str, monkeypatch: pytest.MonkeyPatch
):
    class _Refuses:
        def __init__(self, session: Session) -> None:
            pass

        def register(self, version: Any) -> None:
            raise RuntimeError("the registry said no")

    monkeypatch.setattr(module, "DatasetRegistrationService", _Refuses)
    with pytest.raises(RuntimeError, match="the registry said no"):
        _build(db_session, base_path, history)
    assert _files(base_path) == []


def test_a_worker_reset_keeps_an_earnings_dates_table():
    """A test names the dates it ran on by version id, and the SEC's list of tickers is
    of the day it is asked: a second build is not promised to give the same dates."""
    assert EARNINGS_DATES_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


# --------------------------------------------------------------------- loading


def test_a_built_table_is_loaded_with_the_history_it_is_laid_on(
    db_session: Session, base_path: Path, history: str
):
    built = _build(db_session, base_path, history)
    assert built.dataset_version_id is not None
    loaded = load_earnings_dates(db_session, built.dataset_version_id, base_path=base_path)
    assert loaded.dataset_version_id == built.dataset_version_id
    assert loaded.content_hash == built.content_hash and loaded.daily_history == history
    assert (
        loaded.daily_history_content_hash
        == load_daily_history(db_session, history, base_path=base_path).content_hash
    )
    frame = loaded.frame
    assert earnings_dates_content_hash(earnings_dates_table(frame)) == built.content_hash
    assert frame[frame["symbol"] == "AAA"]["session"].tolist() == [SESSIONS[10], SESSIONS[40]]


def test_a_version_that_is_not_registered_or_not_an_earnings_dates_table_is_refused(
    db_session: Session, base_path: Path, history: str
):
    with pytest.raises(EarningsDatesLoadError, match="is not registered"):
        load_earnings_dates(db_session, "earnings_dates_nope", base_path=base_path)
    # A daily history's version id where the dates table's is asked for.
    with pytest.raises(EarningsDatesLoadError, match=r"not an\s+earnings dates table"):
        load_earnings_dates(db_session, history, base_path=base_path)


def test_a_table_not_validated_or_without_what_it_is_laid_on_is_refused(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    assert version_id is not None
    row = _row(db_session, version_id)
    row.validation_status = "pending"
    db_session.flush()
    with pytest.raises(EarningsDatesLoadError, match="'pending', not validated"):
        load_earnings_dates(db_session, version_id, base_path=base_path)
    row.validation_status = "validated"
    whole = dict(row.metadata_json)
    for key in ("content_hash", "daily_history", "daily_history_content_hash"):
        row.metadata_json = {k: v for k, v in whole.items() if k != key}
        flag_modified(row, "metadata_json")
        db_session.flush()
        with pytest.raises(EarningsDatesLoadError, match="without its content hash"):
            load_earnings_dates(db_session, version_id, base_path=base_path)


def test_a_table_whose_file_was_changed_or_removed_is_refused(
    db_session: Session, base_path: Path, history: str
):
    version_id = _build(db_session, base_path, history).dataset_version_id
    assert version_id is not None
    root = ParquetEarningsDatesRepository(base_path=base_path).version_root(version_id)
    (path,) = list(root.rglob("*.parquet"))
    table = pq.read_table(path)
    sessions = table["session"].to_pylist()
    sessions[0] = SESSIONS[11]
    index = table.schema.get_field_index("session")
    changed = table.set_column(index, "session", pa.array(sessions, type=table.schema[index].type))
    pq.write_table(changed, path)
    with pytest.raises(EarningsDatesLoadError, match="does not match its registration"):
        load_earnings_dates(db_session, version_id, base_path=base_path)

    pq.write_table(table.drop_columns(["session"]), path)
    with pytest.raises(EarningsDatesLoadError, match=r"lacks column\(s\) \['session'\]"):
        load_earnings_dates(db_session, version_id, base_path=base_path)

    path.unlink()
    with pytest.raises(EarningsDatesLoadError, match="has no file under"):
        load_earnings_dates(db_session, version_id, base_path=base_path)


# ------------------------------------------------------------------ a bench's history

# The bench tests' world of 2019: three names, each a security of one company.
#   KKK#2  company 11, bars from 2019-07-01 to 2019-11-29
#   PPP#4  company 13, bars from 2019-10-01 to the end of the year
#   SSS    company 14, bars from 2019-06-03 to the end of the year
OWNER = {"KKK#2": 11, "PPP#4": 13, "SSS": 14}
LATER = NOW + timedelta(minutes=1)


def _owners_filings() -> dict[int, CompanyFilings]:
    return {
        11: CompanyFilings(
            cik=11,
            first_filed=date(2019, 7, 15),
            filings=[
                _filing(date(2019, 8, 6), "07:00"),
                _filing(date(2019, 11, 5), "07:00"),
                # After the name's last bar.
                _filing(date(2019, 12, 10), "07:00"),
            ],
        ),
        13: CompanyFilings(
            cik=13,
            first_filed=date(2019, 11, 5),
            filings=[
                # Before the name's first bar.
                _filing(date(2019, 8, 6), "07:00"),
                _filing(date(2019, 11, 5), "16:30"),
            ],
        ),
        14: CompanyFilings(
            cik=14,
            first_filed=date(2019, 6, 12),
            filings=[
                _filing(date(2019, 7, 30), "07:00"),
                _filing(date(2019, 10, 29), "07:00"),
                _filing(date(2019, 9, 3), "07:00", items="5.02"),
            ],
        ),
    }


def _owners_sec(**options: Any) -> _Sec:
    # The list of today would give every name another company: it is not to be asked.
    return _Sec(_owners_filings(), listed={"KKK": 99, "PPP": 99, "SSS": 99}, **options)


@pytest.fixture
def bench(db_session: Session, base_path: Path) -> tuple[str, str]:
    """A bench built as the command builds one: its history, and the securities it was
    cut from."""
    made = bench_world._make(db_session, base_path)
    built = bench_world._build(db_session, base_path, made)
    assert built.status == "created" and built.daily_history is not None, built.errors
    return built.daily_history, made[2]


def _build_bench(session: Session, base_path: Path, history: str, sec: _Sec | None = None):
    return EarningsDatesService(session, base_path=base_path, source=sec or _owners_sec()).build(
        daily_history=history, now_utc=LATER
    )


def test_a_plan_of_a_bench_counts_its_names_and_their_companies_and_asks_nothing(
    db_session: Session, base_path: Path, bench: tuple[str, str], history: str
):
    sec = _owners_sec()
    service = EarningsDatesService(db_session, base_path=base_path, source=sec)
    result = service.build(daily_history=bench[0], now_utc=LATER, plan_only=True)
    assert result.status == "planned" and result.errors == []
    assert (result.tickers, result.companies_to_ask, result.requests) == (3, 3, 0)
    assert sec.calls == [] and _files(base_path) == []
    # The 500's companies are known only once the SEC's list is read.
    planned = service.build(daily_history=history, now_utc=NOW, plan_only=True)
    assert (planned.status, planned.tickers, planned.companies_to_ask) == ("planned", 4, 0)


def test_a_benchs_dates_are_its_securities_owners_and_the_list_is_not_asked_for(
    db_session: Session, base_path: Path, bench: tuple[str, str]
):
    history, _ = bench
    sec = _owners_sec()
    result = _build_bench(db_session, base_path, history, sec)
    assert result.status == "created" and result.errors == []
    first_day = load_daily_history(db_session, history, base_path=base_path).first_day
    # Each owner's list once, from the history's first day on; the list of today never.
    assert sec.calls == [(cik, first_day, ("8-K",)) for cik in (11, 13, 14)]
    assert (result.requests, result.companies_to_ask, result.tickers) == (3, 3, 3)

    assert result.dataset_version_id is not None
    table = ParquetEarningsDatesRepository(base_path=base_path).read_table(
        result.dataset_version_id
    )
    assert [
        (row["symbol"], row["session"], row["cik"], row["filings"]) for row in table.to_pylist()
    ] == [
        ("KKK#2", date(2019, 8, 6), 11, 1),
        ("KKK#2", date(2019, 11, 5), 11, 1),
        # Accepted after the close: the next session's.
        ("PPP#4", date(2019, 11, 6), 13, 1),
        ("SSS", date(2019, 7, 30), 14, 1),
        ("SSS", date(2019, 10, 29), 14, 1),
    ]
    report = result.report
    assert report is not None and report.owners is not None
    assert (report.tickers, report.matched, report.companies) == (3, 3, 3)
    assert (report.filings, report.filings_in_window, report.announcements) == (7, 5, 5)
    assert (report.not_on_the_list, report.later_company) == (0, 0)
    assert (report.owners.one_owner, report.owners.none_named) == (3, 0)
    assert (report.owners.filings_not_read, report.owners.without_dates) == (0, 0)


def test_a_benchs_table_names_its_history_and_the_securities_it_was_read_off(
    db_session: Session, base_path: Path, bench: tuple[str, str]
):
    history, securities = bench
    result = _build_bench(db_session, base_path, history)
    assert result.dataset_version_id is not None
    row = _row(db_session, result.dataset_version_id)
    assert (row.dataset_name, row.source) == ("earnings_dates", EARNINGS_DATES_SOURCE)
    assert (row.validation_status, row.symbol_coverage) == ("validated", 3)
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == EARNINGS_DATES_LIFECYCLE
    assert metadata["daily_history"] == history and metadata["rows"] == 5
    # A worker reset that keeps the table keeps both.
    assert metadata["source_versions"] == [history, securities]
    assert metadata["companies_from"] == module.FROM_THE_OWNERS
    assert metadata["rule"] == {"form": "8-K", "item": "2.02", "grace_days": 100}
    assert metadata["report"]["owners"]["one_owner"] == 3
    assert row.source_manifest["securities"] == securities

    # A test takes the pair: the dates name this history by id and by content.
    held = load_daily_history(db_session, history, base_path=base_path)
    dates = load_earnings_dates(db_session, result.dataset_version_id, base_path=base_path)
    assert (dates.daily_history, dates.daily_history_content_hash) == (history, held.content_hash)
    assert set(dates.frame["symbol"]) == set(OWNER) == set(held.symbols)


def test_each_history_has_its_own_newest_table(
    db_session: Session, base_path: Path, bench: tuple[str, str], history: str
):
    of_the_500 = _build(db_session, base_path, history)
    of_the_bench = _build_bench(db_session, base_path, bench[0])
    assert (of_the_500.status, of_the_bench.status) == ("created", "created")
    assert of_the_500.dataset_version_id != of_the_bench.dataset_version_id

    service = EarningsDatesService(db_session, base_path=base_path)
    assert service.latest_build(history) == (
        of_the_500.dataset_version_id,
        of_the_500.content_hash,
    )
    assert service.latest_build(bench[0]) == (
        of_the_bench.dataset_version_id,
        of_the_bench.content_hash,
    )
    # The newest of any history is the bench's, built a minute later; none for a
    # history no table is laid on.
    assert service.latest_build() == service.latest_build(bench[0])
    assert service.latest_build("daily_history_of_no_table") is None

    # Each build again finds its own, though the other's is as new or newer.
    again = _build(db_session, base_path, history)
    assert (again.status, again.dataset_version_id) == (
        "up_to_date",
        of_the_500.dataset_version_id,
    )
    again = _build_bench(db_session, base_path, bench[0])
    assert (again.status, again.dataset_version_id) == (
        "up_to_date",
        of_the_bench.dataset_version_id,
    )
    assert len(_files(base_path)) == 2


def test_a_bench_whose_manifest_or_securities_cannot_be_used_is_refused_before_any_request(
    db_session: Session,
    base_path: Path,
    bench: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    history, securities = bench

    def refused(match: str) -> None:
        sec = _owners_sec()
        result = _build_bench(db_session, base_path, history, sec)
        assert result.status == "refused" and match in result.errors[0], result.errors
        assert sec.calls == [] and _files(base_path) == []
        assert (result.daily_history, result.tickers) == (history, 3)

    held = module.load_securities(db_session, securities, base_path=base_path)
    with monkeypatch.context() as patch:
        patch.setattr(
            module,
            "load_securities",
            lambda *_, **__: dataclasses.replace(held, content_hash="0" * 64),
        )
        refused("are not the ones the bench was cut from")
    with monkeypatch.context() as patch:

        def gone(*_: Any, **__: Any) -> Any:
            raise SecuritiesLoadError(f"securities {securities} are not whole on disk")

        patch.setattr(module, "load_securities", gone)
        refused("are not whole on disk")
    with monkeypatch.context() as patch:

        def stranger(*_: Any, **__: Any) -> Any:
            raise ValueError("the history holds bars of 'ZZZ', no member of its bench")

        patch.setattr(module, "owned_names", stranger)
        refused("no member of its bench")

    # The securities asked for are the ones the bench's manifest names.
    bench_of_it = load_bench(
        db_session,
        load_daily_history(db_session, history, base_path=base_path),
        base_path=base_path,
    )
    assert bench_of_it is not None and bench_of_it.manifest.securities == securities
    manifest = base_path / "daily_history" / f"dataset_version={history}" / "_plan.json"
    assert manifest.is_file()
    manifest.unlink()
    refused(history)


def test_a_refusal_by_the_sec_stops_a_benchs_build_and_writes_nothing(
    db_session: Session, base_path: Path, bench: tuple[str, str]
):
    sec = _owners_sec(refuses=13)
    result = _build_bench(db_session, base_path, bench[0], sec)
    assert result.status == "refused" and "the SEC refused company 13" in result.errors[0]
    assert [call[0] for call in sec.calls] == [11, 13] and _files(base_path) == []
    assert EarningsDatesService(db_session, base_path=base_path).latest_build(bench[0]) is None
