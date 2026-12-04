"""BarLookupsService: the daily bars of every listed ticker, each as of a day, kept as the
provider answered, one file a request. The provider and the SEC are stood in for: no
request leaves a test."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import bar_lookups_service as module
from autonomous_trading_platform.application.services.bar_lookups_service import (
    BarLookupsService,
    bar_lookups_content_hash,
    lookup_digest,
    part_digests,
    part_table,
)
from autonomous_trading_platform.application.services.daily_history_service import AS_TRADED
from autonomous_trading_platform.application.services.listed_companies_service import (
    ListedCompaniesService,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    BAR_LOOKUPS_LIFECYCLE,
    BAR_LOOKUPS_SOURCE,
    FROM_THE_INDEX,
    FROM_THE_LIST,
    FROM_TODAY,
    BarLookupsPart,
    BarLookupsPlan,
)
from autonomous_trading_platform.ingestion.filings.clients.edgar_client import EdgarRefused
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import BAR_LOOKUPS_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import BAR_LOOKUPS_SCHEMA
from autonomous_trading_platform.storage.sor.models.checksums import Checksums
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    parse_membership_csv,
)

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
START, END = date(2016, 1, 4), date(2019, 12, 31)
HEADER = "\t".join(["adsh", "cik", "name", "sic", "countryba", "afs", "form", "filed", "instance"])

# AAA is a member to the end; ZZZ left on 2019-02-01, so its last member day is the day
# before, and no company of the list names its files by it.
INDEX = parse_membership_csv(
    ["ticker,start_date,end_date", "AAA,2000-01-03,", "ZZZ,2000-01-03,2019-02-01"],
    index_name="test500",
)
# NEW is the ticker of today of company 1, which named no file by it; FUND's company
# files no report, so the list does not hold it.
TODAY = {"NEW": 1, "FUND": 99}

# The seven lookups of the fixtures, as (ticker, day): four from the list's rows, one
# from the SEC's tickers of today, two from the index.
LOOKUPS = [
    ("AAA", date(2018, 2, 23)),
    ("BBB", date(2018, 3, 1)),
    ("AAA", date(2018, 5, 3)),
    ("BBB", date(2018, 5, 10)),
    ("ZZZ", date(2019, 1, 31)),
    ("AAA", END),
    ("NEW", END),
]
# One request a day, and the last day's two tickers in one: six parts.
PARTS = [
    "lookups-2018-02-23-000",
    "lookups-2018-03-01-000",
    "lookups-2018-05-03-000",
    "lookups-2018-05-10-000",
    "lookups-2019-01-31-000",
    "lookups-2019-12-31-000",
]

Bar = tuple[datetime, float, float, int | None]


def _bar(day: date, close: float, volume: float = 100.0, count: int | None = 5) -> Bar:
    # A daily bar is stamped at midnight in New York: 05:00 UTC in winter.
    return (datetime.combine(day, time(5), tzinfo=UTC), close, volume, count)


def _answers() -> dict[tuple[str, date], list[Bar]]:
    """What the provider holds for each lookup. BBB as of 2018-05-10 and ZZZ have no
    bars; AAA has a bar the provider filled in (no volume, no count of trades)."""
    return {
        ("AAA", date(2018, 2, 23)): [
            _bar(date(2018, 2, 22), 10.0),
            _bar(date(2018, 2, 23), 11.0),
        ],
        ("BBB", date(2018, 3, 1)): [_bar(date(2018, 3, 1), 20.0)],
        ("AAA", date(2018, 5, 3)): [
            _bar(date(2018, 2, 22), 10.0),
            _bar(date(2018, 2, 23), 11.0),
            _bar(date(2018, 5, 3), 12.0, 0.0, None),
        ],
        ("AAA", END): [_bar(END, 30.0)],
        ("NEW", END): [_bar(END, 40.0), _bar(date(2019, 12, 30), 39.0)],
    }


class _Provider:
    """Stands in for the bar provider: keeps what it was asked, and fails a request
    that holds one of ``fails`` (with more than one ticker, when ``only_together``)."""

    def __init__(
        self,
        answers: dict[tuple[str, date], list[Bar]] | None = None,
        *,
        fails: set[str] | None = None,
        only_together: bool = False,
    ) -> None:
        self.answers = _answers() if answers is None else answers
        self.fails = fails or set()
        self.only_together = only_together
        self.asked: list[tuple[tuple[str, ...], str | None]] = []
        self.windows: set[tuple[datetime, datetime, str | None]] = set()

    def fetch_bars(
        self,
        symbols: list[str],
        *,
        start: datetime,
        end: datetime,
        adjustment: str | None = None,
        asof: str | None = None,
    ) -> dict[str, list[Bar]]:
        self.asked.append((tuple(symbols), asof))
        self.windows.add((start, end, adjustment))
        if self.fails & set(symbols) and (len(symbols) > 1 or not self.only_together):
            raise ConnectionError("the provider did not answer")
        assert asof is not None
        day = date.fromisoformat(asof)
        return {
            symbol: self.answers[symbol, day] for symbol in symbols if (symbol, day) in self.answers
        }


class _Sec:
    """Stands in for the SEC: its quarterly lists of filings (for the company list of
    the fixtures) and its tickers of today."""

    def __init__(self, today: dict[str, int] | None = None, *, refuses: bool = False) -> None:
        self.today = TODAY if today is None else today
        self.refuses = refuses
        self.asked_for_tickers = 0
        self.requests = 0
        self.closed = False

    def quarter_filings(self, quarter: str) -> str:
        self.requests += 1
        rows = {
            "2018q1": [
                ("a-1", 1, "AAA CO", "10-K", "20180223", "aaa-2017.xml"),
                ("a-2", 2, "BBB CO", "10-K", "20180301", "bbb-2017.xml"),
            ],
            "2018q2": [
                ("a-3", 1, "AAA CO", "10-Q", "20180503", "aaa-2018.xml"),
                # A second company that names its files by BBB.
                ("a-4", 5, "BBB FINANCE CO", "10-Q", "20180510", "bbb-2018.xml"),
            ],
        }[quarter]
        lines = [
            "\t".join([adsh, str(cik), name, "2834", "US", "1-LAF", form, filed, instance])
            for adsh, cik, name, form, filed, instance in rows
        ]
        return "\n".join([HEADER, *lines]) + "\n"

    def companies(self) -> dict[str, int]:
        self.asked_for_tickers += 1
        if self.refuses:
            raise EdgarRefused("the SEC refused the list of tickers")
        return dict(self.today)

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def listed(db_session: Session, base_path: Path) -> str:
    """A company list on disk and registered: AAA (company 1, reports on 2018-02-23 and
    2018-05-03) and BBB (company 2 on 2018-03-01, company 5 on 2018-05-10)."""
    built = ListedCompaniesService(
        db_session, base_path=base_path, source=_Sec(), constituents=INDEX
    ).build(first_quarter="2018q1", last_quarter="2018q2", now_utc=NOW)
    assert built.status == "created" and built.dataset_version_id is not None
    return built.dataset_version_id


def _service(
    session: Session,
    base_path: Path,
    provider: _Provider | None = None,
    sec: _Sec | None = None,
    **options: Any,
) -> BarLookupsService:
    options.setdefault("feed", "sip")
    return BarLookupsService(
        session,
        base_path=base_path,
        source=provider or _Provider(),
        tickers=sec or _Sec(),
        constituents=INDEX,
        pause_seconds=0,
        **options,
    )


def _build(
    session: Session,
    base_path: Path,
    listed: str,
    provider: _Provider | None = None,
    sec: _Sec | None = None,
    *,
    start: date = START,
    end: date = END,
    plan_only: bool = False,
    progress: Any = None,
    **options: Any,
):
    return _service(session, base_path, provider, sec, **options).build(
        listed_companies=listed,
        start=start,
        end=end,
        now_utc=NOW,
        plan_only=plan_only,
        progress=progress,
    )


def _row_of(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _registered(session: Session) -> list[str]:
    rows = session.query(DatasetVersions).filter(DatasetVersions.dataset_name == "bar_lookups")
    return sorted(row.dataset_version_id for row in rows)


def _versions(base_path: Path) -> list[Path]:
    parent = ParquetBarLookupsRepository(base_path=base_path).version_root("any").parent
    return sorted(parent.iterdir()) if parent.is_dir() else []


def _part(name: str, day: date, *symbols: str) -> BarLookupsPart:
    return BarLookupsPart(name=name, asof=day, symbols=list(symbols))


# --------------------------------------------------------------------- what is asked for


def test_a_plan_counts_the_lookups_and_asks_nothing(
    db_session: Session, base_path: Path, listed: str
):
    provider, sec = _Provider(), _Sec()
    result = _build(db_session, base_path, listed, provider, sec, plan_only=True)
    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.listed_companies, result.start, result.end) == (listed, START, END)
    assert (result.feed, result.index_name) == ("sip", "test500")
    # Without the SEC's tickers of today: the lookup of NEW is not counted.
    assert (result.lookups, result.lookup_days, result.parts) == (6, 6, 6)
    assert (result.requests, result.parts_on_disk, result.resumed) == (0, 0, False)
    assert provider.asked == [] and sec.asked_for_tickers == 0
    assert _versions(base_path) == [] and result.report is None


def test_each_request_is_one_days_tickers_as_traded_as_of_that_day(
    db_session: Session, base_path: Path, listed: str
):
    provider, sec = _Provider(), _Sec()
    said: list[str] = []
    result = _build(db_session, base_path, listed, provider, sec, progress=said.append)
    assert result.status == "created" and result.errors == []
    assert provider.asked == [
        (("AAA",), "2018-02-23"),
        (("BBB",), "2018-03-01"),
        (("AAA",), "2018-05-03"),
        (("BBB",), "2018-05-10"),
        (("ZZZ",), "2019-01-31"),
        (("AAA", "NEW"), "2019-12-31"),
    ]
    # One window for every request: the first day's start to the last day's end, in
    # UTC, which takes the last day's bar in (stamped at midnight in New York).
    assert provider.windows == {
        (
            datetime(2016, 1, 4, tzinfo=UTC),
            datetime.combine(END, time.max, tzinfo=UTC),
            AS_TRADED,
        )
    }
    assert (result.lookups, result.lookup_days, result.parts) == (7, 6, 6)
    assert (result.requests, result.asked_one_at_a_time, result.parts_missing) == (6, 0, 0)
    assert sec.asked_for_tickers == 1
    assert said[0] == "part 1 of 6: 1 ticker(s) as of 2018-02-23"
    assert said[-1] == "part 6 of 6: 2 ticker(s) as of 2019-12-31"
    # A source handed in is the caller's to close.
    assert sec.closed is False


def test_a_days_tickers_are_shared_between_requests_of_the_size_set(
    db_session: Session, base_path: Path, listed: str
):
    provider = _Provider()
    result = _build(db_session, base_path, listed, provider, batch_size=1)
    assert result.status == "created" and (result.parts, result.requests) == (7, 7)
    assert provider.asked[-2:] == [(("AAA",), "2019-12-31"), (("NEW",), "2019-12-31")]


def test_with_no_source_handed_in_the_platforms_own_sec_client_is_made_and_closed(
    db_session: Session, base_path: Path, listed: str, monkeypatch: pytest.MonkeyPatch
):
    sec = _Sec()
    monkeypatch.setattr(module, "_edgar", lambda: sec)
    result = BarLookupsService(
        db_session,
        base_path=base_path,
        source=_Provider(),
        feed="sip",
        constituents=INDEX,
        pause_seconds=0,
    ).build(listed_companies=listed, start=START, end=END, now_utc=NOW)
    assert result.status == "created" and sec.asked_for_tickers == 1 and sec.closed is True


def test_the_pause_between_requests_is_taken_before_each(
    db_session: Session, base_path: Path, listed: str
):
    slept: list[float] = []
    result = BarLookupsService(
        db_session,
        base_path=base_path,
        source=_Provider(),
        tickers=_Sec(),
        feed="sip",
        constituents=INDEX,
        pause_seconds=0.25,
        sleep=slept.append,
    ).build(listed_companies=listed, start=START, end=END, now_utc=NOW)
    assert result.status == "created" and slept == [0.25] * 6


def _made_sources(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Replaces the platform's own bar source: records how each one is made."""
    from autonomous_trading_platform.universe.providers import alpaca_daily_bar_source

    made: list[dict[str, Any]] = []

    class _Source(_Provider):
        def __init__(self, **options: Any) -> None:
            made.append(options)
            super().__init__()

    monkeypatch.setattr(alpaca_daily_bar_source, "AlpacaDailyBarSource", _Source)
    return made


def test_a_feed_that_is_named_is_the_feed_asked_and_the_feed_stored(
    db_session: Session, base_path: Path, listed: str, monkeypatch: pytest.MonkeyPatch
):
    from alpaca.data.enums import DataFeed

    made = _made_sources(monkeypatch)
    result = BarLookupsService(
        db_session,
        base_path=base_path,
        tickers=_Sec(),
        feed="sip",
        constituents=INDEX,
        batch_size=3,
        pause_seconds=0,
    ).build(listed_companies=listed, start=START, end=END, now_utc=NOW)
    assert result.status == "created" and result.feed == "sip"
    # One source for the whole build, of the feed named and the request size set.
    assert made == [{"batch_size": 3, "feed": DataFeed.SIP}]
    assert result.dataset_version_id is not None
    assert _row_of(db_session, result.dataset_version_id).metadata_json["feed"] == "sip"


def test_with_no_feed_named_the_feed_the_platform_trades_on_is_asked_and_stored(
    db_session: Session, base_path: Path, listed: str, monkeypatch: pytest.MonkeyPatch
):
    from alpaca.data.enums import DataFeed

    from autonomous_trading_platform.ingestion.market_data.clients import (
        alpaca_market_data_client,
    )

    monkeypatch.setattr(alpaca_market_data_client, "get_data_feed", lambda: DataFeed.IEX)
    made = _made_sources(monkeypatch)
    result = BarLookupsService(
        db_session, base_path=base_path, tickers=_Sec(), constituents=INDEX, pause_seconds=0
    ).build(listed_companies=listed, start=START, end=END, now_utc=NOW)
    assert result.status == "created" and result.feed == "iex"
    # The source is left to read the feed from the settings, as the platform does.
    assert made == [{"batch_size": module.BATCH_SIZE}]
    assert result.dataset_version_id is not None
    row = _row_of(db_session, result.dataset_version_id)
    assert row.metadata_json["feed"] == "iex" and row.source_manifest["feed"] == "iex"


# --------------------------------------------------------------------- what is refused


def test_a_window_that_reaches_the_holdout_is_refused_and_nothing_is_asked(
    db_session: Session, base_path: Path, listed: str
):
    provider, sec = _Provider(), _Sec()
    result = _build(db_session, base_path, listed, provider, sec, end=HOLDOUT_START)
    assert result.status == "refused" and "holdout" in result.errors[0]
    assert provider.asked == [] and sec.asked_for_tickers == 0 and _versions(base_path) == []
    # The day before is the last that can be asked for.
    last = date.fromordinal(HOLDOUT_START.toordinal() - 1)
    assert _build(db_session, base_path, listed, end=last, plan_only=True).status == "planned"


def test_a_company_list_that_is_not_registered_is_refused(db_session: Session, base_path: Path):
    provider = _Provider()
    result = _build(db_session, base_path, "listed_companies_no_such", provider)
    assert result.status == "refused" and "listed_companies_no_such" in result.errors[0]
    assert provider.asked == [] and _versions(base_path) == []


def test_when_the_sec_refuses_nothing_is_asked_of_the_provider_and_nothing_is_started(
    db_session: Session, base_path: Path, listed: str
):
    provider = _Provider()
    result = _build(db_session, base_path, listed, provider, _Sec(refuses=True))
    assert result.status == "refused" and "the SEC refused" in result.errors[0]
    assert provider.asked == [] and _versions(base_path) == []


def test_without_a_contact_nothing_is_built_and_a_plan_needs_none(
    db_session: Session, base_path: Path, listed: str, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    provider = _Provider()
    service = BarLookupsService(
        db_session, base_path=base_path, source=provider, feed="sip", constituents=INDEX
    )
    result = service.build(listed_companies=listed, start=START, end=END, now_utc=NOW)
    assert result.status == "refused" and "SEC_USER_AGENT is not set" in result.errors[0]
    assert provider.asked == [] and _versions(base_path) == []
    planned = service.build(
        listed_companies=listed, start=START, end=END, now_utc=NOW, plan_only=True
    )
    assert planned.status == "planned"


def test_settings_that_make_no_sense_are_errors(db_session: Session, base_path: Path, listed: str):
    with pytest.raises(ValueError, match="start must be on or before end"):
        _build(db_session, base_path, listed, start=END, end=START)
    with pytest.raises(ValueError, match="a feed is one of"):
        BarLookupsService(db_session, base_path=base_path, feed="otc")
    with pytest.raises(ValueError, match="at least 1"):
        BarLookupsService(db_session, base_path=base_path, feed="sip", batch_size=0)


def test_a_bar_outside_the_window_stops_the_build_before_it_is_written(
    db_session: Session, base_path: Path, listed: str
):
    answers = _answers()
    answers["BBB", date(2018, 3, 1)].append(_bar(date(2020, 1, 2), 21.0))
    provider = _Provider(answers)
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "refused"
    assert "1 bar(s) outside 2016-01-04 to 2019-12-31" in result.errors[0]
    assert "BBB on 2020-01-02" in result.errors[0]
    # The build stopped there: the part before is on disk, that answer is not, and
    # nothing is registered.
    assert result.dataset_version_id is not None
    repository = ParquetBarLookupsRepository(base_path=base_path)
    assert repository.part_names(result.dataset_version_id) == [PARTS[0]]
    assert len(provider.asked) == 2 and _registered(db_session) == []


# --------------------------------------------------------------------- a build


def test_a_build_writes_a_file_a_request_and_registers_the_version(
    db_session: Session, base_path: Path, listed: str
):
    result = _build(db_session, base_path, listed)
    assert result.status == "created" and result.errors == []
    version_id = result.dataset_version_id
    assert version_id is not None and version_id.startswith("bar_lookups_")
    repository = ParquetBarLookupsRepository(base_path=base_path)
    assert repository.part_names(version_id) == PARTS
    assert staged.is_sealed(BAR_LOOKUPS_DATASET, base_path, version_id)
    assert staged.unfinished_versions(BAR_LOOKUPS_DATASET, base_path) == []

    row = _row_of(db_session, version_id)
    assert (row.dataset_name, row.source) == ("bar_lookups", BAR_LOOKUPS_SOURCE)
    assert (row.price_basis, row.interval) == (PriceBasis.RAW, BarInterval.ONE_DAY)
    assert (row.validation_status, row.symbol_coverage) == ("validated", 4)
    assert (row.date_coverage_start, row.date_coverage_end) == (START, END)
    assert row.source_manifest == {
        "pipeline": BAR_LOOKUPS_SOURCE,
        "provider": "alpaca",
        "feed": "sip",
        "timeframe": "1Day",
        "adjustment": AS_TRADED,
        "listed_companies": listed,
    }
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == BAR_LOOKUPS_LIFECYCLE
    assert metadata["content_hash"] == result.content_hash
    assert (metadata["feed"], metadata["index"]) == ("sip", "test500")
    assert metadata["listed_companies"] == listed
    assert metadata["holdout_start"] == HOLDOUT_START.isoformat()
    assert (metadata["batch_size"], metadata["tickers_of_today"]) == (module.BATCH_SIZE, 2)
    assert metadata["rows"] == 9

    # One checksum row a file, and the version's own checksum is made of them.
    checksums = db_session.query(Checksums).filter(Checksums.dataset_version == version_id).all()
    assert sorted(Path(row.object_path).name for row in checksums) == [
        f"{name}.parquet" for name in PARTS
    ]
    for checksum in checksums:
        on_disk = hashlib.sha256(Path(checksum.object_path).read_bytes()).hexdigest()
        assert checksum.checksum_value == on_disk and checksum.checksum_algorithm == "sha256"


def test_the_plan_stays_beside_the_parts_and_says_where_each_lookup_came_from(
    db_session: Session, base_path: Path, listed: str
):
    result = _build(db_session, base_path, listed)
    assert result.dataset_version_id is not None
    repository = ParquetBarLookupsRepository(base_path=base_path)
    text = repository.read_plan(result.dataset_version_id)
    plan = BarLookupsPlan.model_validate_json(text)
    assert (plan.listed_companies, plan.start, plan.end) == (listed, START, END)
    assert (plan.feed, plan.index_name, plan.batch_size) == ("sip", "test500", module.BATCH_SIZE)
    assert plan.tickers_of_today == 2
    assert [(lookup.symbol, lookup.asof) for lookup in plan.lookups] == LOOKUPS
    by_key = {(lookup.symbol, lookup.asof): lookup for lookup in plan.lookups}
    # Two companies named their files by BBB; each is looked up on its own day.
    assert by_key["BBB", date(2018, 3, 1)].ciks == [2]
    assert by_key["BBB", date(2018, 5, 10)].ciks == [5]
    assert by_key["ZZZ", date(2019, 1, 31)].sources == [FROM_THE_INDEX]
    assert by_key["ZZZ", date(2019, 1, 31)].ciks == []
    assert by_key["NEW", END].sources == [FROM_TODAY] and by_key["NEW", END].ciks == [1]
    assert by_key["AAA", END].sources == [FROM_THE_INDEX]
    assert [part.name for part in plan.parts] == PARTS
    # The registered row holds the plan's fingerprint.
    row = _row_of(db_session, result.dataset_version_id)
    assert row.metadata_json["plan_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_parts_hold_the_answers_as_they_came(db_session: Session, base_path: Path, listed: str):
    result = _build(db_session, base_path, listed)
    assert result.dataset_version_id is not None
    repository = ParquetBarLookupsRepository(base_path=base_path)
    third = repository.read_part(result.dataset_version_id, PARTS[2])
    assert third.schema.remove_metadata() == BAR_LOOKUPS_SCHEMA
    assert third.to_pylist() == [
        {
            "symbol": "AAA",
            "asof": date(2018, 5, 3),
            "session": day,
            "close": close,
            "volume": volume,
            "trade_count": count,
        }
        for day, close, volume, count in [
            (date(2018, 2, 22), 10.0, 100.0, 5),
            (date(2018, 2, 23), 11.0, 100.0, 5),
            # The bar the provider filled in is kept: what it is, is judged afterwards.
            (date(2018, 5, 3), 12.0, 0.0, None),
        ]
    ]
    # A lookup that returned nothing has its file all the same, with no rows.
    assert repository.read_part(result.dataset_version_id, PARTS[3]).num_rows == 0
    # The last day's two tickers share a file, in ticker then day order.
    last = repository.read_part(result.dataset_version_id, PARTS[5])
    assert list(zip(last["symbol"].to_pylist(), last["session"].to_pylist(), strict=True)) == [
        ("AAA", END),
        ("NEW", date(2019, 12, 30)),
        ("NEW", END),
    ]


def test_the_report_counts_what_came_back(db_session: Session, base_path: Path, listed: str):
    report = _build(db_session, base_path, listed).report
    assert report is not None
    assert (report.lookups, report.tickers, report.lookup_days, report.parts) == (7, 4, 6, 6)
    assert report.by_source == {FROM_THE_LIST: 4, FROM_TODAY: 1, FROM_THE_INDEX: 2}
    # BBB as of its second company's day and ZZZ returned nothing.
    assert (report.lookups_with_bars, report.tickers_with_bars) == (5, 3)
    assert (report.bars, report.bars_without_volume) == (9, 1)
    assert (report.first_session, report.last_session) == (date(2018, 2, 22), END)


def test_the_content_hash_is_of_the_answers_and_not_of_how_they_were_shared_out(
    db_session: Session, base_path: Path, listed: str
):
    together = _build(db_session, base_path, listed)
    apart = _build(db_session, base_path, listed, batch_size=1)
    assert together.status == apart.status == "created"
    assert together.dataset_version_id != apart.dataset_version_id
    assert (together.parts, apart.parts) == (6, 7)
    assert together.content_hash == apart.content_hash
    # The files differ, so the versions' own checksums do.
    assert together.dataset_version_id is not None and apart.dataset_version_id is not None
    assert (
        _row_of(db_session, together.dataset_version_id).checksum
        != _row_of(db_session, apart.dataset_version_id).checksum
    )
    # Another answer is another hash.
    answers = _answers()
    answers["NEW", END][0] = _bar(END, 40.5)
    changed = _build(db_session, base_path, listed, _Provider(answers))
    assert changed.status == "created" and changed.content_hash != together.content_hash


def test_a_built_version_is_not_built_on_again(db_session: Session, base_path: Path, listed: str):
    first = _build(db_session, base_path, listed)
    second = _build(db_session, base_path, listed)
    assert second.status == "created" and second.resumed is False
    assert second.dataset_version_id != first.dataset_version_id
    assert len(_registered(db_session)) == 2


# --------------------------------------------------------------------- a build that stops


def test_a_request_that_fails_is_asked_again_one_ticker_at_a_time(
    db_session: Session, base_path: Path, listed: str
):
    provider = _Provider(fails={"NEW"}, only_together=True)
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "created"
    assert provider.asked[-3:] == [
        (("AAA", "NEW"), "2019-12-31"),
        (("AAA",), "2019-12-31"),
        (("NEW",), "2019-12-31"),
    ]
    assert (result.requests, result.asked_one_at_a_time) == (8, 1)
    assert result.report is not None and result.report.bars == 9
    # What is stored is what one request for both would have stored.
    assert result.content_hash == _build(db_session, base_path, listed).content_hash


def test_a_ticker_that_fails_alone_leaves_its_part_missing_and_nothing_registered(
    db_session: Session, base_path: Path, listed: str
):
    provider = _Provider(fails={"NEW"})
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "incomplete" and result.parts_missing == 1
    assert "1 request(s) failed" in result.errors[0] and PARTS[5] in result.errors[0]
    assert "asks for them again" in result.errors[0]
    # AAA answered alone, then NEW failed alone: neither is written, a part is whole.
    assert provider.asked[-3:] == [
        (("AAA", "NEW"), "2019-12-31"),
        (("AAA",), "2019-12-31"),
        (("NEW",), "2019-12-31"),
    ]
    version_id = result.dataset_version_id
    assert version_id is not None
    repository = ParquetBarLookupsRepository(base_path=base_path)
    assert repository.part_names(version_id) == PARTS[:5]
    assert staged.unfinished_versions(BAR_LOOKUPS_DATASET, base_path) == [version_id]
    assert _registered(db_session) == [] and result.content_hash is None


def test_a_single_ticker_that_fails_is_not_asked_twice(
    db_session: Session, base_path: Path, listed: str
):
    provider = _Provider(fails={"ZZZ"})
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "incomplete" and result.asked_one_at_a_time == 0
    assert provider.asked.count((("ZZZ",), "2019-01-31")) == 1
    # The parts after the failed one are asked for all the same.
    assert provider.asked[-1] == (("AAA", "NEW"), "2019-12-31") and result.parts_missing == 1


def test_five_parts_in_a_row_that_fail_stop_the_asking(
    db_session: Session, base_path: Path, listed: str
):
    """A provider that is down, or that refuses the key, is not asked for the rest."""
    everything = {"AAA", "BBB", "ZZZ", "NEW"}
    provider = _Provider(fails=everything)
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "incomplete" and module.STOP_AFTER_FAILED_PARTS == 5
    # The sixth part is not asked for.
    assert [asof for _, asof in provider.asked] == [
        "2018-02-23",
        "2018-03-01",
        "2018-05-03",
        "2018-05-10",
        "2019-01-31",
    ]
    assert (result.requests, result.parts_missing) == (5, 6)
    assert "stopped after 5 requests in a row failed" in result.errors[0]
    assert "6 part(s) still missing" in result.errors[0] and PARTS[0] in result.errors[0]
    # The kind of the error is kept, and not its text.
    assert result.last_failure == "ConnectionError"
    # The version is started and unfinished: the same command goes on from it.
    assert result.dataset_version_id is not None and _registered(db_session) == []
    again = _build(db_session, base_path, listed)
    assert again.status == "created" and again.resumed is True
    assert again.dataset_version_id == result.dataset_version_id and again.last_failure is None


def test_failures_that_are_not_in_a_row_do_not_stop_the_asking(
    db_session: Session, base_path: Path, listed: str
):
    # Four parts fail (AAA's two days, BBB's two), ZZZ's answers, the last fails: never
    # five in a row, so every part is asked for.
    provider = _Provider(fails={"AAA", "BBB"})
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "incomplete" and result.parts_missing == 5
    assert "5 request(s) failed" in result.errors[0] and "stopped" not in result.errors[0]
    assert provider.asked[-1][1] == "2019-12-31"
    repository = ParquetBarLookupsRepository(base_path=base_path)
    assert result.dataset_version_id is not None
    assert repository.part_names(result.dataset_version_id) == [PARTS[4]]


def test_the_same_command_goes_on_from_the_parts_on_disk(
    db_session: Session, base_path: Path, listed: str
):
    stopped = _build(db_session, base_path, listed, _Provider(fails={"NEW"}))
    assert stopped.status == "incomplete"
    # The SEC's list has changed since; a build that goes on keeps the plan it has.
    provider, sec = _Provider(), _Sec({"NEW": 1, "NEWER": 1})
    said: list[str] = []
    result = _build(db_session, base_path, listed, provider, sec, progress=said.append)
    assert result.status == "created" and result.resumed is True
    assert result.dataset_version_id == stopped.dataset_version_id
    assert (result.parts, result.parts_on_disk, result.requests) == (6, 5, 1)
    assert provider.asked == [(("AAA", "NEW"), "2019-12-31")] and sec.asked_for_tickers == 0
    assert said == ["part 6 of 6: 2 ticker(s) as of 2019-12-31"]
    assert result.lookups == 7 and _registered(db_session) == [result.dataset_version_id]
    # It holds what a build that never stopped holds.
    assert result.content_hash == _build(db_session, base_path, listed).content_hash


def test_a_plan_shown_for_a_build_that_stopped_says_how_far_it_is(
    db_session: Session, base_path: Path, listed: str
):
    stopped = _build(db_session, base_path, listed, _Provider(fails={"NEW"}))
    provider, sec = _Provider(), _Sec()
    planned = _build(db_session, base_path, listed, provider, sec, plan_only=True)
    assert planned.status == "planned" and planned.resumed is True
    assert planned.dataset_version_id == stopped.dataset_version_id
    # The plan on disk was made with the SEC's list, so it counts all seven.
    assert (planned.lookups, planned.parts, planned.parts_on_disk) == (7, 6, 5)
    assert provider.asked == [] and sec.asked_for_tickers == 0


def test_what_a_dead_build_left_half_written_is_cleared_and_its_part_asked_again(
    db_session: Session, base_path: Path, listed: str
):
    stopped = _build(db_session, base_path, listed, _Provider(fails={"NEW"}))
    assert stopped.dataset_version_id is not None
    root = ParquetBarLookupsRepository(base_path=base_path).version_root(stopped.dataset_version_id)
    (root / "_writing-0123.parquet").write_bytes(b"half a file")
    result = _build(db_session, base_path, listed)
    assert result.status == "created" and result.resumed is True
    assert sorted(path.name for path in root.iterdir()) == sorted(
        ["_plan.json", "_metadata.json", *(f"{name}.parquet" for name in PARTS)]
    )


@pytest.mark.parametrize(
    "other",
    [
        {"start": date(2016, 1, 5)},
        {"end": date(2019, 12, 30)},
        {"feed": "iex"},
        {"batch_size": 1},
    ],
)
def test_a_build_with_other_settings_does_not_go_on_from_it(
    db_session: Session, base_path: Path, listed: str, other: dict[str, Any]
):
    stopped = _build(db_session, base_path, listed, _Provider(fails={"NEW"}))
    result = _build(db_session, base_path, listed, **other)
    assert result.status == "created" and result.resumed is False
    assert result.dataset_version_id != stopped.dataset_version_id
    assert result.parts_on_disk == 0
    # The stopped one is left as it is, for the command that started it.
    assert staged.unfinished_versions(BAR_LOOKUPS_DATASET, base_path) == [
        stopped.dataset_version_id
    ]


def test_a_plan_on_disk_that_cannot_be_read_is_not_gone_on_from(
    db_session: Session, base_path: Path, listed: str
):
    staged.write_plan(BAR_LOOKUPS_DATASET, base_path, "bar_lookups_old", '{"not": "a plan"}')
    result = _build(db_session, base_path, listed)
    assert result.status == "created" and result.resumed is False
    assert result.dataset_version_id != "bar_lookups_old"


def test_a_registration_that_fails_keeps_the_parts_and_the_next_build_asks_nothing(
    db_session: Session, base_path: Path, listed: str, monkeypatch: pytest.MonkeyPatch
):
    def fail(self: Any, version: Any) -> None:
        raise ConnectionError("the database went away")

    with monkeypatch.context() as patched:
        patched.setattr(module.DatasetRegistrationService, "register", fail)
        with pytest.raises(ConnectionError, match="went away"):
            _build(db_session, base_path, listed)
    (version_id,) = staged.unfinished_versions(BAR_LOOKUPS_DATASET, base_path)
    repository = ParquetBarLookupsRepository(base_path=base_path)
    assert repository.part_names(version_id) == PARTS
    assert not staged.is_sealed(BAR_LOOKUPS_DATASET, base_path, version_id)
    assert _registered(db_session) == []

    provider = _Provider()
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "created" and result.resumed is True
    assert result.dataset_version_id == version_id
    assert (result.parts_on_disk, result.requests) == (6, 0) and provider.asked == []
    assert _registered(db_session) == [version_id]


def test_parts_that_do_not_hold_what_the_plan_says_are_not_registered(
    db_session: Session, base_path: Path, listed: str
):
    stopped = _build(db_session, base_path, listed, _Provider(fails={"NEW"}))
    assert stopped.dataset_version_id is not None
    # A file put under the missing part's name by something else: another ticker's rows.
    stranger = part_table(
        {"QQQ": [_bar(END, 1.0)]}, _part(PARTS[5], END, "QQQ"), start=START, end=END
    )
    staged.write_part(
        stranger, BAR_LOOKUPS_DATASET, base_path, stopped.dataset_version_id, PARTS[5]
    )
    provider = _Provider()
    result = _build(db_session, base_path, listed, provider)
    assert result.status == "refused" and "QQQ, which it was not asked for" in result.errors[0]
    assert provider.asked == [] and _registered(db_session) == []


def test_bar_lookups_survive_a_worker_reset():
    """Some tens of millions of bars asked of the provider over an hour, and what is
    built on them names them by version id."""
    assert BAR_LOOKUPS_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


# --------------------------------------------------------------------- reading a version


def test_a_part_or_a_plan_that_is_not_there_is_an_error_that_says_where(
    db_session: Session, base_path: Path, listed: str
):
    result = _build(db_session, base_path, listed)
    assert result.dataset_version_id is not None
    repository = ParquetBarLookupsRepository(base_path=base_path)
    with pytest.raises(FileNotFoundError, match="has no part lookups-2030-01-01-000"):
        repository.read_part(result.dataset_version_id, "lookups-2030-01-01-000")
    with pytest.raises(FileNotFoundError, match="bar_lookups_no_such has no plan"):
        repository.read_plan("bar_lookups_no_such")


def test_a_file_that_is_not_shaped_as_bar_lookups_is_refused(base_path: Path):
    import pyarrow.parquet as pq

    staged.write_plan(BAR_LOOKUPS_DATASET, base_path, "bar_lookups_x", "{}")
    path = staged.part_path(BAR_LOOKUPS_DATASET, base_path, "bar_lookups_x", "one")
    pq.write_table(pa.table({"symbol": ["AAA"], "close": [1.0]}), path)
    with pytest.raises(ValueError, match="lacks column"):
        ParquetBarLookupsRepository(base_path=base_path).read_part("bar_lookups_x", "one")


# --------------------------------------------------------------------- a part's rows


def test_a_bars_day_is_its_stamps_day_in_new_york():
    part = _part("one", date(2018, 5, 3), "AAA")
    fetched = {
        "AAA": [
            # Midnight in New York in summer (04:00 UTC) and in winter (05:00 UTC).
            (datetime(2018, 7, 2, 4, 0, tzinfo=UTC), 1.0, 10.0, 1),
            (datetime(2018, 1, 2, 5, 0, tzinfo=UTC), 2.0, 20.0, 2),
            # A stamp with no zone is read as UTC: 03:00 UTC is still the day before.
            (datetime(2018, 7, 4, 3, 0), 3.0, 30.0, 3),
        ]
    }
    table = part_table(fetched, part, start=START, end=END)
    assert table.schema == BAR_LOOKUPS_SCHEMA
    assert table["session"].to_pylist() == [date(2018, 1, 2), date(2018, 7, 2), date(2018, 7, 3)]
    assert table["close"].to_pylist() == [2.0, 1.0, 3.0]
    assert table["asof"].to_pylist() == [date(2018, 5, 3)] * 3


def test_of_two_bars_of_one_day_the_later_one_given_is_kept():
    part = _part("one", date(2018, 5, 3), "AAA")
    fetched = {"AAA": [_bar(date(2018, 5, 2), 1.0), _bar(date(2018, 5, 2), 2.0, 50.0, None)]}
    table = part_table(fetched, part, start=START, end=END)
    assert table.to_pylist() == [
        {
            "symbol": "AAA",
            "asof": date(2018, 5, 3),
            "session": date(2018, 5, 2),
            "close": 2.0,
            "volume": 50.0,
            "trade_count": None,
        }
    ]


def test_a_ticker_not_asked_for_is_left_out_and_no_answer_is_no_rows():
    part = _part("one", date(2018, 5, 3), "BBB", "AAA")
    fetched = {"AAA": [_bar(date(2018, 5, 2), 1.0)], "QQQ": [_bar(date(2018, 5, 2), 9.0)]}
    table = part_table(fetched, part, start=START, end=END)
    assert table["symbol"].to_pylist() == ["AAA"]
    empty = part_table({}, part, start=START, end=END)
    assert empty.num_rows == 0 and empty.schema == BAR_LOOKUPS_SCHEMA


@pytest.mark.parametrize("day", [date(2016, 1, 3), date(2020, 1, 1)])
def test_a_bar_dated_outside_the_window_is_an_error(day: date):
    part = _part("one", date(2018, 5, 3), "AAA")
    fetched = {"AAA": [_bar(date(2018, 5, 2), 1.0), _bar(day, 2.0)]}
    with pytest.raises(ValueError, match=f"AAA on {day}"):
        part_table(fetched, part, start=START, end=END)
    # The window's own first and last day are inside it.
    edges = {"AAA": [_bar(START, 1.0), _bar(END, 2.0)]}
    assert part_table(edges, part, start=START, end=END).num_rows == 2


# --------------------------------------------------------------------- the content hash


def _digest(rows: list[tuple[int, float, float, int]], symbol: str = "AAA") -> str:
    return lookup_digest(
        symbol,
        date(2018, 5, 3),
        np.array([row[0] for row in rows], dtype="<i4"),
        np.array([row[1] for row in rows], dtype="<f8"),
        np.array([row[2] for row in rows], dtype="<f8"),
        np.array([row[3] for row in rows], dtype="<i8"),
    )


def test_a_lookups_digest_is_of_its_bars_in_day_order():
    rows = [(17600, 10.0, 100.0, 5), (17601, 11.0, 100.0, 5)]
    assert _digest(rows) == _digest(list(reversed(rows)))
    assert _digest(rows) != _digest([(17600, 10.0, 100.0, 5), (17601, 11.5, 100.0, 5)])
    assert _digest(rows) != _digest([(17600, 10.0, 100.0, 5), (17601, 11.0, 0.0, 5)])
    assert _digest(rows) != _digest([(17600, 10.0, 100.0, 5), (17601, 11.0, 100.0, -1)])
    assert _digest(rows) != _digest(rows[:1])
    assert _digest(rows) != _digest(rows, symbol="BBB")
    # A lookup with no bars has a digest too, and it is its own.
    assert _digest([]) != _digest([], symbol="BBB")


def test_a_part_is_read_as_the_plan_says_it_is():
    part = _part("one", date(2018, 5, 3), "AAA", "BBB")
    table = part_table(
        {"AAA": [_bar(date(2018, 5, 2), 1.0), _bar(date(2018, 5, 3), 2.0, 0.0, None)]},
        part,
        start=START,
        end=END,
    )
    found = part_digests(table, part)
    # BBB returned nothing and has a digest all the same.
    assert set(found.digests) == {("AAA", date(2018, 5, 3)), ("BBB", date(2018, 5, 3))}
    assert found.with_bars == {("AAA", date(2018, 5, 3))}
    assert (found.without_volume, found.first, found.last) == (
        1,
        date(2018, 5, 2),
        date(2018, 5, 3),
    )
    nothing = part_digests(part_table({}, part, start=START, end=END), part)
    assert nothing.with_bars == set() and (nothing.first, nothing.last) == (None, None)
    assert len(nothing.digests) == 2

    with pytest.raises(ValueError, match="holds AAA, which it was not asked for"):
        part_digests(table, _part("one", date(2018, 5, 3), "BBB"))
    with pytest.raises(ValueError, match="a row not looked up on 2018-05-04"):
        part_digests(table, _part("one", date(2018, 5, 4), "AAA", "BBB"))


def test_the_content_hash_is_over_the_lookups_in_ticker_then_day_order():
    one = {("AAA", date(2018, 5, 3)): "aa", ("BBB", date(2018, 3, 1)): "bb"}
    other_order = dict(reversed(list(one.items())))
    assert bar_lookups_content_hash(one) == bar_lookups_content_hash(other_order)
    expected = hashlib.sha256(b"AAA|2018-05-03|aa\nBBB|2018-03-01|bb\n").hexdigest()
    assert bar_lookups_content_hash(one) == expected
    assert bar_lookups_content_hash({**one, ("CCC", date(2018, 1, 2)): "cc"}) != expected


def test_a_pull_of_bars_as_traded_says_so(db_session: Session, base_path: Path, listed: str):
    result = _build(db_session, base_path, listed)

    assert result.dataset_version_id is not None
    assert (result.adjustment, result.securities) == ("raw", None)
    row = _row_of(db_session, result.dataset_version_id)
    assert row.price_basis == "raw"
    assert row.source_manifest["adjustment"] == "raw" and "securities" not in row.source_manifest
    assert row.metadata_json["adjustment"] == "raw" and "securities" not in row.metadata_json
    repository = ParquetBarLookupsRepository(base_path=base_path)
    plan = BarLookupsPlan.model_validate_json(repository.read_plan(result.dataset_version_id))
    assert (plan.adjustment, plan.securities, plan.securities_content_hash) == ("raw", None, None)


def test_the_result_is_json_a_file_can_hold(db_session: Session, base_path: Path, listed: str):
    result = _build(db_session, base_path, listed)
    payload = json.loads(json.dumps(result.model_dump(mode="json")))
    assert payload["status"] == "created" and payload["start"] == "2016-01-04"
    assert payload["report"]["last_session"] == "2019-12-31"
