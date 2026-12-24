"""DailyHistoryService and load_daily_history: daily bars of every index member, fetched
once into a versioned dataset, with a report of what the bars hold."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from autonomous_trading_platform.application.services.daily_history_loader import (
    DailyHistoryLoadError,
    load_daily_history,
)
from autonomous_trading_platform.application.services.daily_history_service import (
    ADJUSTED,
    AS_TRADED,
    BATCH_SIZE,
    FEEDS,
    DailyHistoryService,
    daily_history_content_hash,
    history_table,
    lookup_days,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.daily_history import (
    DAILY_HISTORY_LIFECYCLE,
    DAILY_HISTORY_SOURCE,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet.repositories.parquet_daily_history_repository import (
    ParquetDailyHistoryRepository,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    parse_membership_csv,
)
from autonomous_trading_platform.universe.services.name_lists import (
    NameList,
    name_list_constituents,
)

_NEW_YORK = ZoneInfo("America/New_York")
START = date(2023, 3, 1)
END = date(2023, 3, 31)
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)

MEMBERSHIP = [
    "ticker,start_date,end_date",
    "AAA,2000-01-03,",
    "OLD,2010-01-04,2023-03-15",  # renamed to NEW that day
    "NEW,2023-03-15,",
    "GONE,2015-01-02,2023-03-22",  # taken over: its bars end on 2023-03-20
    "SIVB,2018-03-19,2023-03-15",
    "SBNY,2021-12-20,2023-03-15",
    "THIN,2019-01-02,",  # a bar every other session only
    "NOBARS,2019-01-02,",  # the provider has nothing for it
    "LATER,2023-04-03,",  # joins after the window: not asked for
]


def _weekdays(first: date, last: date) -> list[date]:
    days = []
    day = first
    while day <= last:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


SESSIONS = _weekdays(START, END)  # 23 of them


def _stamp(day: date) -> datetime:
    """A daily bar is stamped at midnight in New York: 05:00 or 04:00 UTC."""
    return datetime.combine(day, time.min, tzinfo=_NEW_YORK).astimezone(UTC)


def _world() -> dict[str, list[dict[str, Any]]]:
    """Each ticker's bars: the day, the close and volume as traded, and adjusted."""

    def bar(index: int, close: float, *, volume: float = 1000.0, factor: float = 1.0, only=None):
        return {
            "day": SESSIONS[index],
            "close": close,
            "volume": volume,
            "adjusted_close": close * factor,
            "adjusted_volume": volume / factor,
            "only": only,
        }

    one_company = [bar(i, 50.0 + 0.5 * i) for i in range(23)]
    return {
        # Two for one on session 10: the price as traded halves, the adjusted one does not.
        "AAA": [bar(i, 100.0 + i, factor=0.5) for i in range(10)]
        + [bar(i, 45.0 + i) for i in range(10, 23)],
        # One company under two tickers: looked up on a member day, each returns it all.
        "OLD": one_company,
        "NEW": one_company,
        "GONE": [bar(i, 80.0 + i) for i in range(9)] + [bar(i, 94.0) for i in range(9, 14)],
        "SIVB": [
            bar(i, close)
            for i, close in enumerate([280.0, 284.0, 283.0, 268.0, 267.0, 267.5, 106.0])
        ],
        # Its last trade on session 7; the feed fills the days after with that price.
        "SBNY": [
            bar(i, close)
            for i, close in enumerate([110.0, 108.0, 105.0, 104.0, 103.0, 90.0, 80.0, 70.0])
        ]
        + [bar(i, 70.0, volume=0.0) for i in range(8, 23)],
        "THIN": [bar(i, 20.0 + i) for i in range(0, 23, 2)]
        # A day the adjusted fetch lacks: left out, and counted.
        + [bar(1, 21.0, only=AS_TRADED)],
    }


class _FakeSource:
    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world
        self.calls: list[tuple[tuple[str, ...], str, str]] = []
        self.windows: set[tuple[datetime, datetime]] = set()

    def fetch_bars(self, symbols, *, start, end, adjustment=None, asof=None):
        self.calls.append((tuple(symbols), adjustment, asof))
        self.windows.add((start, end))
        out = {}
        for symbol in symbols:
            rows = [
                (
                    _stamp(bar["day"]),
                    bar["adjusted_close"] if adjustment == ADJUSTED else bar["close"],
                    bar["adjusted_volume"] if adjustment == ADJUSTED else bar["volume"],
                    7 if bar["volume"] else 0,
                )
                for bar in self.world.get(symbol, [])
                if bar["only"] in (None, adjustment)
            ]
            if rows:
                out[symbol] = rows
        return out


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _service(session: Session, base_path: Path, source: _FakeSource | None = None, **more):
    return DailyHistoryService(
        session,
        base_path=base_path,
        source=source or _FakeSource(_world()),
        feed="iex",
        constituents=parse_membership_csv(MEMBERSHIP, index_name="test500"),
        trading_days=_weekdays,
        **more,
    )


def _build(session: Session, base_path: Path, source: _FakeSource | None = None, **window):
    return _service(session, base_path, source).build(
        start=window.get("start", START), end=window.get("end", END), now_utc=NOW
    )


def _row(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


# --------------------------------------------------------------------- what is asked for


def test_each_ticker_is_looked_up_on_its_last_day_as_a_member_in_the_window():
    spells = parse_membership_csv(MEMBERSHIP, index_name="t").spells_between(START, END)
    assert sorted(spells) == ["AAA", "GONE", "NEW", "NOBARS", "OLD", "SBNY", "SIVB", "THIN"]
    days = lookup_days(spells, END)
    # Still a member: the window's last day. Left: the day before it left.
    assert days["AAA"] == days["NEW"] == END
    assert days["OLD"] == date(2023, 3, 14) and days["GONE"] == date(2023, 3, 21)
    # A member that leaves after the window is looked up on the window's last day.
    assert lookup_days(spells, date(2023, 3, 10))["OLD"] == date(2023, 3, 10)


def test_a_plan_counts_the_names_and_reads_no_bar(db_session: Session, base_path: Path):
    source = _FakeSource(_world())
    result = _service(db_session, base_path, source).build(
        start=START, end=END, now_utc=NOW, plan_only=True
    )
    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.tickers, result.lookup_days) == (8, 3)
    assert (result.feed, result.index_name) == ("iex", "test500")
    assert source.calls == [] and result.report is None
    assert not base_path.exists()


def test_bars_are_asked_for_twice_per_look_up_day_and_never_past_the_window(
    db_session: Session, base_path: Path
):
    source = _FakeSource(_world())
    _build(db_session, base_path, source)
    assert source.calls == [
        (("OLD", "SBNY", "SIVB"), AS_TRADED, "2023-03-14"),
        (("OLD", "SBNY", "SIVB"), ADJUSTED, "2023-03-14"),
        (("GONE",), AS_TRADED, "2023-03-21"),
        (("GONE",), ADJUSTED, "2023-03-21"),
        (("AAA", "NEW", "NOBARS", "THIN"), AS_TRADED, "2023-03-31"),
        (("AAA", "NEW", "NOBARS", "THIN"), ADJUSTED, "2023-03-31"),
    ]
    # From the first day's start to the last day's end, in UTC: the next day's bar,
    # stamped at 04:00 UTC, is not inside it.
    (window,) = source.windows
    assert window[0] == datetime(2023, 3, 1, tzinfo=UTC)
    assert window[1].date() == END and window[1] < _stamp(END + timedelta(days=1))


# --------------------------------------------------------------------- the feed


class _RecordingSource(_FakeSource):
    """Stands in for the provider's client where the service builds its own: keeps how
    each one was built."""

    built: list[dict[str, Any]] = []

    def __init__(self, *, batch_size: int, feed: Any = None) -> None:
        super().__init__(_world())
        type(self).built.append({"batch_size": batch_size, "feed": feed})


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    from autonomous_trading_platform.universe.providers import alpaca_daily_bar_source

    _RecordingSource.built = []
    monkeypatch.setattr(alpaca_daily_bar_source, "AlpacaDailyBarSource", _RecordingSource)
    monkeypatch.setenv("ALPACA_DATA_FEED", "iex")
    return _RecordingSource.built


def _own_source(session: Session, base_path: Path, **more: Any) -> DailyHistoryService:
    """The service as the command builds it: no source handed in."""
    return DailyHistoryService(
        session,
        base_path=base_path,
        constituents=parse_membership_csv(MEMBERSHIP, index_name="test500"),
        trading_days=_weekdays,
        **more,
    )


def test_a_named_feed_is_the_feed_asked_and_the_feed_stored(
    db_session: Session, base_path: Path, provider: list[dict[str, Any]]
):
    """Decided by the user on 2026-11-29: the screen, and nothing else, may read SIP
    daily bars. The label stored with the version has to be the feed that was asked."""
    from alpaca.data.enums import DataFeed

    result = _own_source(db_session, base_path, feed="sip").build(start=START, end=END, now_utc=NOW)
    assert provider == [{"batch_size": BATCH_SIZE, "feed": DataFeed.SIP}]
    assert result.status == "created" and result.feed == "sip"
    version_id = result.dataset_version_id
    assert version_id is not None
    row = _row(db_session, version_id)
    assert row.metadata_json["feed"] == "sip" and row.source_manifest["feed"] == "sip"
    assert load_daily_history(db_session, version_id, base_path=base_path).feed == "sip"


def test_with_no_feed_named_the_platforms_feed_is_asked(
    db_session: Session, base_path: Path, provider: list[dict[str, Any]]
):
    result = _own_source(db_session, base_path).build(start=START, end=END, now_utc=NOW)
    # No feed is handed to the client: it reads the platform's own from the settings.
    assert provider == [{"batch_size": BATCH_SIZE, "feed": None}]
    assert result.status == "created" and result.feed == "iex"


def test_a_plan_names_the_feed_and_builds_no_client(
    db_session: Session, base_path: Path, provider: list[dict[str, Any]]
):
    result = _own_source(db_session, base_path, feed="sip").build(
        start=START, end=END, now_utc=NOW, plan_only=True
    )
    assert (result.status, result.feed) == ("planned", "sip")
    assert provider == []


def test_a_feed_that_is_not_known_is_an_error(db_session: Session, base_path: Path):
    assert FEEDS == ("iex", "sip")
    with pytest.raises(ValueError, match="a feed is one of iex, sip"):
        DailyHistoryService(db_session, base_path=base_path, feed="otc")


# --------------------------------------------------------------------- a build


def test_a_build_writes_one_file_and_registers_it(db_session: Session, base_path: Path):
    result = _build(db_session, base_path)
    assert result.status == "created" and result.errors == []
    version_id = result.dataset_version_id
    assert version_id is not None and version_id.startswith("daily_history_")

    root = ParquetDailyHistoryRepository(base_path=base_path).version_root(version_id)
    assert len(list(root.rglob("*.parquet"))) == 1
    row = _row(db_session, version_id)
    assert (row.dataset_name, row.source) == ("daily_history", DAILY_HISTORY_SOURCE)
    assert (row.price_basis, row.interval) == (PriceBasis.RAW, BarInterval.ONE_DAY)
    assert (row.date_coverage_start, row.date_coverage_end) == (START, END)
    assert row.validation_status == "validated" and row.symbol_coverage == 7
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == DAILY_HISTORY_LIFECYCLE
    assert metadata["content_hash"] == result.content_hash
    assert (metadata["feed"], metadata["index"], metadata["rows"]) == ("iex", "test500", 125)
    assert metadata["registry_stand_ins"] == ["price_basis"]
    assert metadata["report"]["tickers_without_bars"] == ["NOBARS"]
    assert sorted(row.source_manifest["symbols"]) == sorted(
        ["AAA", "GONE", "NEW", "NOBARS", "OLD", "SBNY", "SIVB", "THIN"]
    )


def test_the_file_holds_each_bar_as_traded_and_adjusted(db_session: Session, base_path: Path):
    version_id = _build(db_session, base_path).dataset_version_id
    history = load_daily_history(db_session, version_id, base_path=base_path)
    assert (history.first_day, history.last_day) == (START, END)
    assert (history.feed, history.index_name) == ("iex", "test500")
    assert history.symbols == ["AAA", "GONE", "NEW", "OLD", "SBNY", "SIVB", "THIN"]
    frame = history.frame
    assert len(frame) == 125
    aaa = frame[frame["symbol"] == "AAA"].reset_index(drop=True)
    assert aaa["session"].tolist() == SESSIONS
    # Before the split the adjusted close is half the one traded, the volume double.
    assert (aaa.loc[9, "close"], aaa.loc[9, "adjusted_close"]) == (109.0, 54.5)
    assert (aaa.loc[9, "volume"], aaa.loc[9, "adjusted_volume"]) == (1000.0, 2000.0)
    assert (aaa.loc[10, "close"], aaa.loc[10, "adjusted_close"]) == (55.0, 55.0)
    assert set(aaa["asof"]) == {END} and set(aaa["trade_count"]) == {7}
    # The ticker that was renamed carries the company's bars after the rename too.
    old = frame[frame["symbol"] == "OLD"]
    assert len(old) == 23 and set(old["asof"]) == {date(2023, 3, 14)}
    # The day only the as-traded fetch has is not in the file.
    thin = frame[frame["symbol"] == "THIN"]
    assert len(thin) == 12 and SESSIONS[1] not in set(thin["session"])
    # The filled days of the halted name are in the file, with their volume of zero.
    sbny = frame[frame["symbol"] == "SBNY"]
    assert len(sbny) == 23 and int((sbny["volume"] == 0).sum()) == 15


def test_the_report_says_what_the_bars_hold(db_session: Session, base_path: Path):
    report = _build(db_session, base_path).report
    assert report is not None
    assert (report.sessions, report.tickers, report.tickers_with_bars) == (23, 8, 7)
    assert report.tickers_without_bars == ["NOBARS"]
    assert (report.rows, report.rows_with_trades, report.rows_without_trades) == (125, 110, 15)
    assert [(t.symbol, t.rows) for t in report.no_trade_tickers] == [("SBNY", 15)]
    assert report.days_in_one_fetch_only == 1

    # Of the sessions each ticker was a member on, how many have a bar with trades.
    assert (report.member_sessions, report.member_sessions_with_bar) == (127, 87)
    assert report.coverage == pytest.approx(87 / 127, abs=1e-6)
    assert (report.members_with_bar_min, report.members_with_bar_max) == (2, 6)
    assert [(c.symbol, c.member_sessions, c.with_bar) for c in report.under_covered] == [
        ("NOBARS", 23, 0),
        ("THIN", 23, 12),
        ("SIVB", 10, 7),
        ("SBNY", 10, 8),
        ("GONE", 15, 14),
    ]

    # Tickers that stop trading before the window ends, and what a holding is worth.
    assert [
        (e.symbol, e.last_bar, e.last_close, e.sessions_after, e.left_index, e.named_failure)
        for e in report.ends_early
    ] == [
        ("SIVB", date(2023, 3, 9), 106.0, 16, date(2023, 3, 15), True),
        ("SBNY", date(2023, 3, 10), 70.0, 15, date(2023, 3, 15), True),
        ("GONE", date(2023, 3, 20), 94.0, 9, date(2023, 3, 22), False),
    ]
    assert [
        (f.symbol, f.named_last_day, f.last_bar_with_trades, f.agrees) for f in report.failures
    ] == [
        ("SBNY", date(2023, 3, 10), date(2023, 3, 10), True),
        ("SIVB", date(2023, 3, 9), date(2023, 3, 9), True),
    ]

    # A price that stopped moving while it still traded, a fall too large to pass by,
    # and a split the adjustment took out.
    assert [(r.symbol, r.first, r.last, r.sessions, r.close) for r in report.flat_runs] == [
        ("GONE", date(2023, 3, 14), date(2023, 3, 20), 5, 94.0)
    ]
    assert [(m.symbol, m.session) for m in report.large_moves] == [("SIVB", date(2023, 3, 9))]
    assert report.large_moves[0].adjusted_change == pytest.approx(106 / 267.5 - 1, abs=1e-4)
    assert report.moves_adjusted_away == 1
    assert report.more_than_one_spell == []


def test_a_failure_whose_bars_run_past_its_named_day_is_shown_as_disagreeing(
    db_session: Session, base_path: Path
):
    world = _world()
    world["SIVB"].append(
        {
            "day": SESSIONS[7],
            "close": 40.0,
            "volume": 500.0,
            "adjusted_close": 40.0,
            "adjusted_volume": 500.0,
            "only": None,
        }
    )
    report = _build(db_session, base_path, _FakeSource(world)).report
    assert report is not None
    sivb = next(f for f in report.failures if f.symbol == "SIVB")
    assert sivb.last_bar_with_trades == date(2023, 3, 10) and sivb.agrees is False


# --------------------------------------------------------------------- refusals


def test_a_window_that_reaches_the_holdout_is_refused_before_any_request(
    db_session: Session, base_path: Path
):
    source = _FakeSource(_world())
    for end in (HOLDOUT_START, HOLDOUT_START + timedelta(days=30)):
        result = _build(db_session, base_path, source, start=date(2026, 1, 2), end=end)
        assert result.status == "refused"
        assert f"nothing from {HOLDOUT_START} on" in result.errors[0]
    assert source.calls == [] and not base_path.exists()
    # The day before it is the last a window may end on.
    ok = _service(db_session, base_path, source).build(
        start=date(2026, 1, 2), end=HOLDOUT_START - timedelta(days=1), now_utc=NOW, plan_only=True
    )
    assert ok.status == "planned"


def test_a_bar_outside_the_window_refuses_the_build(db_session: Session, base_path: Path):
    world = _world()
    late = END + timedelta(days=3)
    world["AAA"].append(
        {
            "day": late,
            "close": 70.0,
            "volume": 100.0,
            "adjusted_close": 70.0,
            "adjusted_volume": 100.0,
            "only": None,
        }
    )
    result = _build(db_session, base_path, _FakeSource(world))
    assert result.status == "refused" and result.dataset_version_id is None
    assert "1 bars outside 2023-03-01 to 2023-03-31" in result.errors[0]
    assert f"AAA on {late}" in result.errors[0]
    assert not list(base_path.rglob("*.parquet"))


def test_no_bars_or_no_members_is_refused_and_a_backwards_window_is_an_error(
    db_session: Session, base_path: Path
):
    empty = _build(db_session, base_path, _FakeSource({}))
    assert empty.status == "refused" and empty.errors == ["the provider returned no bars"]
    before = _build(db_session, base_path, start=date(1990, 1, 2), end=date(1990, 3, 1))
    assert before.status == "refused" and "no test500 member" in before.errors[0]
    with pytest.raises(ValueError, match="on or before end"):
        _build(db_session, base_path, start=END, end=START)


# --------------------------------------------------------------------- one version per content


def test_the_same_bars_again_write_nothing_and_a_changed_bar_is_a_new_version(
    db_session: Session, base_path: Path
):
    first = _build(db_session, base_path)
    again = _build(db_session, base_path)
    assert again.status == "up_to_date" and again.dataset_version_id == first.dataset_version_id
    assert again.content_hash == first.content_hash
    assert len(list(base_path.rglob("*.parquet"))) == 1

    world = _world()
    world["AAA"][-1]["adjusted_close"] += 0.01  # a later dividend restates the past
    changed = _build(db_session, base_path, _FakeSource(world))
    assert changed.status == "created" and changed.content_hash != first.content_hash
    assert changed.dataset_version_id != first.dataset_version_id
    assert len(list(base_path.rglob("*.parquet"))) == 2


def test_the_content_hash_covers_every_value_and_not_the_order(
    db_session: Session, base_path: Path
):
    version_id = _build(db_session, base_path).dataset_version_id
    frame = load_daily_history(db_session, version_id, base_path=base_path).frame
    base = daily_history_content_hash(history_table(frame))
    shuffled = frame.sample(frac=1.0, random_state=3).reset_index(drop=True)
    assert daily_history_content_hash(history_table(shuffled)) == base
    for column, value in (
        ("close", 1.0),
        ("volume", 1.0),
        ("adjusted_close", 0.01),
        ("adjusted_volume", 1.0),
        ("trade_count", 1),
    ):
        changed = frame.copy()
        changed.loc[5, column] = changed.loc[5, column] + value
        assert daily_history_content_hash(history_table(changed)) != base, column
    for column in ("session", "asof"):
        changed = frame.copy()
        changed.loc[5, column] = changed.loc[5, column] + timedelta(days=400)
        assert daily_history_content_hash(history_table(changed)) != base, column
    renamed = frame.copy()
    renamed.loc[5, "symbol"] = "ZZZ"
    assert daily_history_content_hash(history_table(renamed)) != base


# --------------------------------------------------------------------- a fixed list of names

# Two tickers of the test world, each with a bar on all 23 sessions.
TEST_LIST = NameList(name="testlist", symbols=("AAA", "NEW"), said="two names of the test world")


def _list_service(session: Session, base_path: Path, source: _FakeSource | None = None):
    return DailyHistoryService(
        session,
        base_path=base_path,
        source=source or _FakeSource(_world()),
        feed="iex",
        constituents=name_list_constituents(TEST_LIST),
        trading_days=_weekdays,
    )


def test_a_history_of_a_list_asks_for_its_names_once_and_is_registered_under_its_name(
    db_session: Session, base_path: Path
):
    source = _FakeSource(_world())
    result = _list_service(db_session, base_path, source).build(start=START, end=END, now_utc=NOW)

    assert result.status == "created" and result.index_name == "testlist"
    assert (result.tickers, result.lookup_days) == (2, 1)
    assert source.calls == [
        (("AAA", "NEW"), AS_TRADED, "2023-03-31"),
        (("AAA", "NEW"), ADJUSTED, "2023-03-31"),
    ]
    version_id = result.dataset_version_id
    assert version_id is not None
    row = _row(db_session, version_id)
    assert row.metadata_json["index"] == "testlist"
    assert row.source_manifest["index"] == "testlist"
    assert load_daily_history(db_session, version_id, base_path=base_path).index_name == "testlist"
    report = result.report
    assert report is not None
    # 2 names, each a member on all 23 sessions of March 2023's weekdays.
    assert (report.member_sessions, report.member_sessions_with_bar) == (46, 46)
    assert report.failures == []


def test_an_index_and_a_list_each_find_their_own_last_build(db_session: Session, base_path: Path):
    """The list's version is newer than the index's. The index's history, built again from
    the same bars, is compared with its own version and not with the list's."""
    later = [NOW + timedelta(hours=hours) for hours in range(4)]
    index = _service(db_session, base_path).build(start=START, end=END, now_utc=later[0])
    listed = _list_service(db_session, base_path).build(start=START, end=END, now_utc=later[1])
    assert (index.status, listed.status) == ("created", "created")

    index_again = _service(db_session, base_path).build(start=START, end=END, now_utc=later[2])
    assert index_again.status == "up_to_date"
    assert index_again.dataset_version_id == index.dataset_version_id
    listed_again = _list_service(db_session, base_path).build(
        start=START, end=END, now_utc=later[3]
    )
    assert listed_again.status == "up_to_date"
    assert listed_again.dataset_version_id == listed.dataset_version_id
    assert len(list(base_path.rglob("*.parquet"))) == 2


def test_the_last_build_is_the_newest_of_the_same_names(db_session: Session, base_path: Path):
    _build(db_session, base_path)
    world = _world()
    world["AAA"][-1]["adjusted_close"] += 0.01
    newer = _service(db_session, base_path, _FakeSource(world)).build(
        start=START, end=END, now_utc=NOW + timedelta(hours=1)
    )
    _list_service(db_session, base_path).build(
        start=START, end=END, now_utc=NOW + timedelta(hours=2)
    )
    assert _service(db_session, base_path).latest_build() == (
        newer.dataset_version_id,
        newer.content_hash,
    )


def test_a_list_with_no_build_has_none_though_an_index_has_one(
    db_session: Session, base_path: Path
):
    _build(db_session, base_path)
    assert _list_service(db_session, base_path).latest_build() is None


def test_an_index_with_no_build_has_none_though_a_list_has_one(
    db_session: Session, base_path: Path
):
    _list_service(db_session, base_path).build(start=START, end=END, now_utc=NOW)
    assert _service(db_session, base_path).latest_build() is None


def test_a_plan_for_a_list_reads_no_bar_and_writes_nothing(db_session: Session, base_path: Path):
    source = _FakeSource(_world())
    result = _list_service(db_session, base_path, source).build(
        start=START, end=END, now_utc=NOW, plan_only=True
    )
    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.index_name, result.tickers, result.lookup_days) == ("testlist", 2, 1)
    assert source.calls == [] and result.report is None
    assert not base_path.exists()


# --------------------------------------------------------------------- loading


def test_a_version_that_is_not_registered_or_not_a_daily_history_is_refused(
    db_session: Session, base_path: Path
):
    with pytest.raises(DailyHistoryLoadError, match="is not registered"):
        load_daily_history(db_session, "daily_history_nope", base_path=base_path)
    version_id = _build(db_session, base_path).dataset_version_id
    row = _row(db_session, version_id)
    row.metadata_json = {**row.metadata_json, "dataset_lifecycle": "research_window"}
    flag_modified(row, "metadata_json")
    db_session.flush()
    with pytest.raises(DailyHistoryLoadError, match="not a\\s+daily history"):
        load_daily_history(db_session, version_id, base_path=base_path)


def test_a_version_not_validated_or_without_its_hash_is_refused(
    db_session: Session, base_path: Path
):
    version_id = _build(db_session, base_path).dataset_version_id
    row = _row(db_session, version_id)
    row.validation_status = "pending"
    db_session.flush()
    with pytest.raises(DailyHistoryLoadError, match="'pending', not validated"):
        load_daily_history(db_session, version_id, base_path=base_path)
    row.validation_status = "validated"
    row.metadata_json = {k: v for k, v in row.metadata_json.items() if k != "content_hash"}
    flag_modified(row, "metadata_json")
    db_session.flush()
    with pytest.raises(DailyHistoryLoadError, match="without its window or its content hash"):
        load_daily_history(db_session, version_id, base_path=base_path)


def test_a_file_that_was_changed_or_removed_is_refused(db_session: Session, base_path: Path):
    version_id = _build(db_session, base_path).dataset_version_id
    root = ParquetDailyHistoryRepository(base_path=base_path).version_root(version_id)
    (path,) = list(root.rglob("*.parquet"))
    table = pq.read_table(path)
    closes = table["adjusted_close"].to_pylist()
    closes[0] += 1.0
    index = table.schema.get_field_index("adjusted_close")
    pq.write_table(table.set_column(index, "adjusted_close", pa.array(closes)), path)
    with pytest.raises(DailyHistoryLoadError, match="does not match its registration"):
        load_daily_history(db_session, version_id, base_path=base_path)

    pq.write_table(table.drop_columns(["asof"]), path)
    with pytest.raises(DailyHistoryLoadError, match=r"lacks column\(s\) \['asof'\]"):
        load_daily_history(db_session, version_id, base_path=base_path)

    path.unlink()
    with pytest.raises(DailyHistoryLoadError, match="has no file under"):
        load_daily_history(db_session, version_id, base_path=base_path)


def test_a_worker_reset_keeps_a_daily_history():
    """Hundreds of provider requests, and adjusted prices that a later build would not
    give back the same."""
    assert DAILY_HISTORY_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


def test_a_build_that_cannot_be_registered_leaves_no_file(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A version on disk that the database does not know could be read by nothing, and
    would never be cleaned up."""
    from autonomous_trading_platform.application.services import daily_history_service as module

    class _Refuses:
        def __init__(self, session: Session) -> None:
            pass

        def register(self, version: Any) -> None:
            raise RuntimeError("the registry said no")

    monkeypatch.setattr(module, "DatasetRegistrationService", _Refuses)
    with pytest.raises(RuntimeError, match="the registry said no"):
        _build(db_session, base_path)
    assert not list(base_path.rglob("*.parquet"))
    assert _service(db_session, base_path).latest_build() is None
