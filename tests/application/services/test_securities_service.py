"""SecuritiesService: securities made of a provider's answers. The provider and the SEC
are stood in for, and the answers are made here to hold each fault the rules are for:
the same shares under several lookups, a filler between two companies, letters that are
not the company's ticker, a company that took another's ticker, a ticker only the index
names; and, in a second world, the three the look at the whole pull found: a tape that
runs through a living security, two companies joined over days with no bar, a company
that changed ticker and whose old one another took. No request leaves a test."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import securities_service as module
from autonomous_trading_platform.application.services.bar_lookups_loader import (
    BarLookupsLoadError,
    load_bar_lookups,
)
from autonomous_trading_platform.application.services.bar_lookups_service import (
    BarLookupsService,
)
from autonomous_trading_platform.application.services.listed_companies_service import (
    ListedCompaniesService,
)
from autonomous_trading_platform.application.services.securities_service import (
    SecuritiesService,
    company_reports,
    securities_content_hash,
    security_digests,
    ticker_reports,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.securities import (
    SECURITIES_LIFECYCLE,
    SECURITIES_SOURCE,
    SecuritiesManifest,
    SecuritiesSettings,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import (
    BAR_LOOKUPS_DATASET,
    SECURITIES_DATASET,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import SECURITIES_SCHEMA
from autonomous_trading_platform.storage.sor.models.checksums import Checksums
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    parse_membership_csv,
)

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
START, END = date(2016, 1, 4), date(2019, 12, 31)
HEADER = "\t".join(["adsh", "cik", "name", "sic", "countryba", "afs", "form", "filed", "instance"])

# Small numbers, so an answer of a few bars shows a rule: a cut at 3 bars running with
# no volume; a piece is a company's with 2 traded bars from 10 days before its first
# report to 30 days after its last.
SETTINGS = SecuritiesSettings(cut_run=3, inside=2, lead_days=10, slack_days=30)

# AAA is a member to the end. ZZZ left on 2019-02-01, and no company names its files by it.
INDEX = parse_membership_csv(
    ["ticker,start_date,end_date", "AAA,2000-01-03,", "ZZZ,2000-01-03,2019-02-01"],
    index_name="test500",
)
# NEW is the ticker of today of company 1, which named no file by it.
TODAY = {"NEW": 1}
OLD_FIRST_REPORT = date(2018, 1, 16)

Bar = tuple[datetime, float, float, int | None]


def _bar(day: date, close: float, volume: float = 100.0, count: int | None = 5) -> Bar:
    # A daily bar is stamped at midnight in New York: 05:00 UTC in winter.
    return (datetime.combine(day, time(5), tzinfo=UTC), close, volume, count)


def _sessions(first: date, last: date) -> list[date]:
    """The weekdays from ``first`` to ``last``."""
    days = []
    day = first
    while day <= last:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _series(days: list[date], close: float) -> list[Bar]:
    return [_bar(day, close + number / 10) for number, day in enumerate(days)]


def _filler(days: list[date], close: float) -> list[Bar]:
    """What the provider puts where nothing traded: the close carried, no volume."""
    return [_bar(day, close, 0.0, None) for day in days]


AAA_DAYS = _sessions(date(2018, 2, 20), date(2018, 4, 2))  # 30 sessions
BBB_DAYS = _sessions(date(2018, 2, 20), date(2018, 3, 7))  # 12
HHH_DAYS = _sessions(date(2018, 1, 2), date(2018, 6, 29))  # 129
HHH_BLOCK = [day for day in HHH_DAYS if day <= date(2018, 3, 30)]  # 64
ZZZ_DAYS = _sessions(date(2018, 11, 1), date(2018, 11, 12))  # 8


def _answers(old_first_report: date = OLD_FIRST_REPORT) -> dict[tuple[str, date], list[Bar]]:
    """What the provider holds for each lookup.

    - **AAA** (company 1): one series under four lookups (its two report days, its
      ticker of today NEW, and the index's AAA). One of its bars is a filled one. The
      first report day's answer is short and holds two days the others lack.
    - **BBB**: company 2's bars, five filled days, then bars of 2019 that are another
      company's. Company 5 names its files by BBB too and never traded under it.
    - **HHH**: company 7 traded as HHH to the end of March; then company 8 took the
      ticker. Looked up on company 7's days, HHH is company 7 all along; looked up on
      company 8's day, it is company 7's bars to March and company 8's after.
    - **ZZZ**: only the index names it; bars in 2018, four filled days, bars in mid-2019.
    """
    aaa = _series(AAA_DAYS, 10.0)
    aaa[12] = _bar(AAA_DAYS[12], aaa[11][1], 0.0, None)
    early = [_bar(date(2018, 2, 15), 9.0), _bar(date(2018, 2, 16), 9.5)]
    bbb = [
        *_series(BBB_DAYS, 20.0),
        *_filler(_sessions(date(2018, 3, 8), date(2018, 3, 14)), 21.1),
        *_series(_sessions(date(2019, 3, 1), date(2019, 3, 8)), 70.0),
    ]
    old = _series(HHH_DAYS, 50.0)
    new = [*old[: len(HHH_BLOCK)], *_series(HHH_DAYS[len(HHH_BLOCK) :], 90.0)]
    zzz = [
        *_series(ZZZ_DAYS, 30.0),
        *_filler(_sessions(date(2018, 11, 13), date(2018, 11, 16)), 30.7),
        *_series(_sessions(date(2019, 6, 3), date(2019, 6, 7)), 80.0),
    ]
    return {
        ("AAA", date(2018, 2, 23)): [*early, *aaa[:10]],
        ("AAA", date(2018, 5, 3)): aaa,
        ("AAA", END): aaa,
        ("NEW", END): aaa,
        ("BBB", date(2018, 3, 1)): bbb,
        ("BBB", date(2018, 5, 10)): bbb,
        ("HHH", old_first_report): old,
        ("HHH", date(2018, 6, 15)): old,
        ("HHH", date(2018, 6, 20)): new,
        ("ZZZ", date(2019, 1, 31)): zzz,
    }


class _Provider:
    def __init__(self, answers: dict[tuple[str, date], list[Bar]]) -> None:
        self.answers = answers

    def fetch_bars(
        self,
        symbols: list[str],
        *,
        start: datetime,
        end: datetime,
        adjustment: str | None = None,
        asof: str | None = None,
    ) -> dict[str, list[Bar]]:
        assert asof is not None
        day = date.fromisoformat(asof)
        return {
            symbol: self.answers[symbol, day] for symbol in symbols if (symbol, day) in self.answers
        }


class _Sec:
    """Stands in for the SEC: its quarterly lists of filings and its tickers of today."""

    def __init__(
        self,
        old_first_report: date = OLD_FIRST_REPORT,
        *,
        rows: list[tuple[str, int, str, str, date, str]] | None = None,
        today: dict[str, int] | None = None,
    ) -> None:
        self.old_first_report = old_first_report
        self.rows = rows
        self.today = TODAY if today is None else today
        self.requests = 0

    def quarter_filings(self, quarter: str) -> str:
        self.requests += 1
        rows = self.rows or [
            ("a-1", 1, "AAA CO", "10-K", date(2018, 2, 23), "aaa-2017.xml"),
            ("a-2", 2, "BBB CO", "10-K", date(2018, 3, 1), "bbb-2017.xml"),
            ("a-3", 1, "AAA CO", "10-Q", date(2018, 5, 3), "aaa-2018.xml"),
            # A second company that names its files by BBB.
            ("a-4", 5, "BBB FINANCE CO", "10-Q", date(2018, 5, 10), "bbb-2018.xml"),
            ("a-5", 7, "HHH OLD CO", "10-K", self.old_first_report, "hhh-2017.xml"),
            ("a-6", 7, "HHH OLD CO", "10-Q", date(2018, 6, 15), "hhh-2018.xml"),
            ("a-7", 8, "HHH NEW CO", "10-Q", date(2018, 6, 20), "hhh-20180331.xml"),
        ]
        year, number = int(quarter[:4]), int(quarter[5])
        months = range(3 * number - 2, 3 * number + 1)
        lines = [
            "\t".join(
                [adsh, str(cik), name, "2834", "US", "1-LAF", form, f"{filed:%Y%m%d}", instance]
            )
            for adsh, cik, name, form, filed, instance in rows
            if filed.year == year and filed.month in months
        ]
        return "\n".join([HEADER, *lines]) + "\n"

    def companies(self) -> dict[str, int]:
        return dict(self.today)

    def close(self) -> None:
        return None


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _lookups(
    session: Session,
    base_path: Path,
    old_first_report: date = OLD_FIRST_REPORT,
    *,
    sec: _Sec | None = None,
    answers: dict[tuple[str, date], list[Bar]] | None = None,
    quarters: tuple[str, str] = ("2018q1", "2018q2"),
) -> str:
    """A company list and the bar lookups made of it, on disk and registered."""
    sec = sec or _Sec(old_first_report)
    listed = ListedCompaniesService(
        session, base_path=base_path, source=sec, constituents=INDEX
    ).build(first_quarter=quarters[0], last_quarter=quarters[1], now_utc=NOW)
    assert listed.status == "created" and listed.dataset_version_id is not None
    built = BarLookupsService(
        session,
        base_path=base_path,
        source=_Provider(_answers(old_first_report) if answers is None else answers),
        feed="sip",
        tickers=sec,
        constituents=INDEX,
        pause_seconds=0,
    ).build(listed_companies=listed.dataset_version_id, start=START, end=END, now_utc=NOW)
    assert built.status == "created" and built.dataset_version_id is not None, built.errors
    return built.dataset_version_id


@pytest.fixture
def lookups(db_session: Session, base_path: Path) -> str:
    return _lookups(db_session, base_path)


def _build(
    session: Session,
    base_path: Path,
    lookups: str,
    *,
    plan_only: bool = False,
    progress: Any = None,
    **options: Any,
):
    options.setdefault("settings", SETTINGS)
    options.setdefault("constituents", INDEX)
    return SecuritiesService(session, base_path=base_path, **options).build(
        bar_lookups=lookups, now_utc=NOW, plan_only=plan_only, progress=progress
    )


def _manifest(base_path: Path, version_id: str) -> SecuritiesManifest:
    text = ParquetSecuritiesRepository(base_path=base_path).read_manifest(version_id)
    manifest: SecuritiesManifest = SecuritiesManifest.model_validate_json(text)
    return manifest


def _rows(base_path: Path, version_id: str) -> list[dict[str, Any]]:
    repository = ParquetSecuritiesRepository(base_path=base_path)
    rows: list[dict[str, Any]] = []
    for name in repository.part_names(version_id):
        rows.extend(repository.read_part(version_id, name).to_pylist())
    return rows


def _of(rows: list[dict[str, Any]], security_id: int) -> list[dict[str, Any]]:
    return [row for row in rows if row["security_id"] == security_id]


# --------------------------------------------------------------------- what is made


def test_the_securities_of_the_fixture_and_what_is_counted(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)

    assert result.status == "created" and result.errors == []
    assert result.dataset_version_id is not None
    assert result.dataset_version_id.startswith("securities_")
    assert (result.bar_lookups, result.index_name) == (lookups, "test500")
    assert result.settings == SETTINGS
    report = result.report
    assert report is not None
    assert (report.lookups, report.lookups_with_bars) == (10, 10)
    assert report.bars_read == 12 + 30 * 3 + 23 * 2 + 129 * 3 + 17
    # AAA's four answers are a piece each; BBB's two and ZZZ's are cut in two; HHH's
    # three are a piece each.
    assert (report.pieces, report.pieces_kept, report.pieces_left_out) == (13, 9, 4)
    # BBB looked up on company 5's day: no piece of it traded while company 5 reported.
    assert report.lookups_left_out == 1
    assert (report.securities, report.bars) == (5, 32 + 12 + 129 + 65 + 8)
    assert report.traded_bars == report.bars - 1
    assert report.securities_of_several_lookups == 2
    assert report.securities_of_several_companies == 0
    assert report.securities_of_the_index_alone == 1
    assert (report.index_tickers, report.index_tickers_kept) == (2, 2)
    assert (report.first_session, report.last_session) == (date(2018, 1, 2), date(2018, 11, 12))
    # ZZZ was looked up on a day it did not trade; every other security has a lookup
    # made on a day it did. Nothing here trades at the end of the pull.
    assert report.securities_with_a_line == 4
    assert (report.securities_at_the_end, report.securities_named_today) == (0, 0)


def test_the_same_shares_under_several_lookups_are_one_security(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None

    security = _manifest(base_path, result.dataset_version_id).securities[0]
    assert security.security_id == 1
    assert (security.ciks, security.in_index) == ([1], True)
    assert (security.bars, security.traded_bars) == (32, 31)
    assert (security.first_session, security.last_session) == (date(2018, 2, 15), AAA_DAYS[-1])
    # The largest answer gives all its bars (of those as large, the one looked up
    # last); the short one gives the two days no other holds.
    assert [(piece.symbol, piece.asof, piece.bars) for piece in security.pieces] == [
        ("AAA", END, 30),
        ("AAA", date(2018, 2, 23), 2),
    ]
    rows = _of(_rows(base_path, result.dataset_version_id), 1)
    assert [row["session"] for row in rows] == [date(2018, 2, 15), date(2018, 2, 16), *AAA_DAYS]
    assert {(row["symbol"], row["asof"]) for row in rows[:2]} == {("AAA", date(2018, 2, 23))}
    assert {(row["symbol"], row["asof"]) for row in rows[2:]} == {("AAA", END)}
    # A filled bar inside a piece stays, as the provider gave it.
    filled = rows[2 + 12]
    assert (filled["volume"], filled["trade_count"]) == (0.0, None)
    assert rows[3]["close"] == pytest.approx(10.1) and rows[3]["trade_count"] == 5


def test_an_answer_is_cut_at_the_filler_and_the_other_companys_side_is_left_out(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None

    security = _manifest(base_path, result.dataset_version_id).securities[1]
    # Company 2's bars; not the filler, not the bars of 2019, and not company 5.
    assert (security.security_id, security.ciks, security.in_index) == (2, [2], False)
    assert [(piece.symbol, piece.asof, piece.bars) for piece in security.pieces] == [
        ("BBB", date(2018, 3, 1), 12)
    ]
    rows = _of(_rows(base_path, result.dataset_version_id), 2)
    assert [row["session"] for row in rows] == BBB_DAYS


def test_a_block_two_securities_share_stays_with_the_company_filing_then(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None and result.report is not None

    manifest = _manifest(base_path, result.dataset_version_id)
    old, new = manifest.securities[2], manifest.securities[3]
    assert (old.security_id, old.ciks, old.bars) == (3, [7], 129)
    assert (new.security_id, new.ciks, new.bars) == (4, [8], 65)
    assert new.first_session == date(2018, 4, 2)
    [block] = manifest.shared_blocks
    assert (block.kept_by, block.taken_from, block.days) == (3, 4, 64)
    assert (block.first_day, block.last_day) == (date(2018, 1, 2), date(2018, 3, 30))
    # Each was looked up on a day it traded: a line on both sides settles nothing. Company
    # 7 reported from 2018-01-16: 54 of the block's days. Company 8 on none.
    assert block.settled_by == "reports"
    assert (block.kept_by_inside, block.taken_from_inside) == (54, 0)
    report = result.report
    assert (report.shared_blocks, report.shared_blocks_by_reports) == (1, 1)
    assert (report.shared_blocks_by_line, report.shared_blocks_by_bars) == (0, 0)
    assert (report.shared_blocks_tied, report.bars_taken_out) == (0, 64)
    assert report.securities_left_out == 0 and manifest.left_out == []
    # What company 8's security is left with is still company 8's.
    assert [(owner.cik, owner.first_filed) for owner in new.owners] == [(8, date(2018, 6, 20))]
    rows = _rows(base_path, result.dataset_version_id)
    assert [row["session"] for row in _of(rows, 3)] == HHH_DAYS
    assert [row["session"] for row in _of(rows, 4)] == HHH_DAYS[64:]
    assert _of(rows, 4)[0]["close"] == pytest.approx(90.0)


def test_a_block_no_report_settles_stays_with_the_security_numbered_lower(
    db_session: Session, base_path: Path
) -> None:
    # Company 7's first report is after the block: neither was filing during it. Both
    # are lines, and both hold 129 bars: nothing is left to ask but the number.
    lookups = _lookups(db_session, base_path, old_first_report=date(2018, 4, 10))
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None and result.report is not None

    [block] = _manifest(base_path, result.dataset_version_id).shared_blocks
    assert (block.kept_by, block.taken_from, block.days) == (3, 4, 64)
    assert (block.kept_by_inside, block.taken_from_inside) == (0, 0)
    assert block.settled_by == "number"
    assert result.report.shared_blocks_tied == 1


def test_a_ticker_only_the_index_names_is_kept_by_its_member_days(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None

    security = _manifest(base_path, result.dataset_version_id).securities[4]
    assert (security.security_id, security.ciks, security.in_index) == (5, [], True)
    # The bars of mid-2019 are more than 30 days after it left the index.
    assert (security.bars, security.last_session) == (8, ZZZ_DAYS[-1])


def test_traded_bars_outside_every_owners_window_are_counted(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None and result.report is not None

    manifest = _manifest(base_path, result.dataset_version_id)
    # Company 7's window opens on 2018-01-06: four sessions before it. Company 8's
    # opens on 2018-06-10, and its security trades from 2018-04-02: 50 before it.
    assert [security.traded_outside for security in manifest.securities] == [0, 0, 4, 50, 0]
    assert result.report.securities_with_bars_outside == 1
    assert result.report.traded_bars_outside == 50


def test_the_settings_not_given_are_the_ones_the_design_settled(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups, settings=None)

    assert result.status == "created" and result.report is not None
    assert result.settings is not None
    assert result.settings.model_dump() == {
        "cut_run": 21,
        "hole_days": 30,
        "inside": 20,
        "lead_days": 120,
        "slack_days": 400,
        "agreement": 0.99,
    }
    # No run of 21 here, and a hole of 30 days in BBB's two answers and in ZZZ's: 13
    # pieces. BBB's, ZZZ's and AAA's short one hold fewer than 20 traded bars, so they
    # are no company's; AAA's three long ones and the three of HHH are.
    assert (result.report.pieces, result.report.pieces_kept) == (13, 6)
    assert (result.report.securities, result.report.lookups_left_out) == (3, 4)


# --------------------------------------------------- what the whole pull's look found

# A second world, of 2019, for three faults of the real answers. Its companies:
#
# - **10** traded as KKK from June to the end of August and stopped. **11** traded from
#   July as LLL, took the ticker KKK in September, and stopped at the end of November.
#   Its last file named kkk was filed on 2019-12-10, a day KKK was no one's ticker, and
#   for such a day the provider returns the ticker's **tape**: company 10's bars, then
#   company 11's while it was KKK.
# - **12** traded as PPP in June and stopped. **13** began to trade as PPP in October.
#   Whenever PPP is looked up the provider returns both, with no bar between them.
# - **14** traded as RRR to the end of July, then as SSS. From November the letters RRR
#   are a fund's, which files no report. RRR looked up returns company 14's bars, no
#   bar for three months, and the fund's.
TEN_DAYS = _sessions(date(2019, 6, 3), date(2019, 8, 30))  # 65 sessions
ELEVEN_DAYS = _sessions(date(2019, 7, 1), date(2019, 11, 29))  # 110
AS_KKK = [day for day in ELEVEN_DAYS if day >= date(2019, 9, 2)]  # 65
PPP_OLD = _sessions(date(2019, 6, 3), date(2019, 6, 28))  # 20
PPP_NEW = _sessions(date(2019, 10, 1), END)  # 66
FOURTEEN_DAYS = _sessions(date(2019, 6, 3), END)  # 152
AS_RRR = [day for day in FOURTEEN_DAYS if day <= date(2019, 7, 31)]  # 43
FUND_DAYS = _sessions(date(2019, 11, 1), END)  # 43
FUND_CLOSE = 700.0

TODAY_2019 = {"PPP": 13, "SSS": 14}
ROWS_2019 = [
    ("b-1", 10, "KKK OLD CO", "10-Q", date(2019, 7, 10), "kkk-20190331.xml"),
    ("b-2", 10, "KKK OLD CO", "10-Q", date(2019, 8, 12), "kkk-20190630.xml"),
    ("b-3", 11, "ELEVEN CO", "10-Q", date(2019, 7, 15), "lll-20190630.xml"),
    ("b-4", 11, "ELEVEN CO", "10-Q", date(2019, 9, 16), "kkk-20190731.xml"),
    ("b-5", 11, "ELEVEN CO", "10-Q", date(2019, 12, 10), "kkk-20190930.xml"),
    ("b-6", 12, "PPP OLD CO", "10-Q", date(2019, 6, 10), "ppp-20190331.xml"),
    ("b-7", 12, "PPP OLD CO", "10-Q", date(2019, 6, 20), "ppp-20190430.xml"),
    ("b-8", 13, "PPP NEW CO", "10-Q", date(2019, 11, 5), "ppp-20190930.xml"),
    ("b-9", 14, "FOURTEEN CO", "10-Q", date(2019, 6, 12), "rrr-20190331.xml"),
    ("b-10", 14, "FOURTEEN CO", "10-Q", date(2019, 11, 12), "sss-20190930.xml"),
    ("b-11", 14, "FOURTEEN CO", "10-Q", date(2019, 12, 12), "sss-20191031.xml"),
]


def _answers_2019() -> dict[tuple[str, date], list[Bar]]:
    ten = _series(TEN_DAYS, 40.0)
    eleven = _series(ELEVEN_DAYS, 10.0)
    as_kkk = eleven[-len(AS_KKK) :]
    ppp = [*_series(PPP_OLD, 20.0), *_series(PPP_NEW, 60.0)]
    fourteen = _series(FOURTEEN_DAYS, 30.0)
    rrr = [*fourteen[: len(AS_RRR)], *_series(FUND_DAYS, FUND_CLOSE)]
    return {
        ("KKK", date(2019, 7, 10)): ten,
        ("KKK", date(2019, 8, 12)): ten,
        ("KKK", date(2019, 9, 16)): eleven,
        ("KKK", date(2019, 12, 10)): [*ten, *as_kkk],
        ("LLL", date(2019, 7, 15)): eleven,
        ("PPP", date(2019, 6, 10)): ppp,
        ("PPP", date(2019, 6, 20)): ppp,
        ("PPP", date(2019, 11, 5)): ppp,
        ("PPP", END): ppp,
        ("RRR", date(2019, 6, 12)): rrr,
        ("SSS", date(2019, 11, 12)): fourteen,
        ("SSS", date(2019, 12, 12)): fourteen,
        ("SSS", END): fourteen,
    }


@pytest.fixture
def world_2019(db_session: Session, base_path: Path):
    lookups = _lookups(
        db_session,
        base_path,
        sec=_Sec(rows=ROWS_2019, today=TODAY_2019),
        answers=_answers_2019(),
        quarters=("2019q2", "2019q4"),
    )
    result = _build(db_session, base_path, lookups)
    assert result.status == "created" and result.dataset_version_id is not None, result.errors
    assert result.report is not None
    manifest = _manifest(base_path, result.dataset_version_id)
    return result.report, manifest, _rows(base_path, result.dataset_version_id)


def _by_ticker(manifest: SecuritiesManifest) -> dict[str, Any]:
    """Each security under the ticker of the lookup that gives it most bars."""
    return {security.pieces[0].symbol: security for security in manifest.securities}


def test_the_second_world_is_five_securities_of_one_company_each(world_2019) -> None:
    report, manifest, rows = world_2019

    assert [security.security_id for security in manifest.securities] == [1, 2, 3, 4, 5]
    assert [security.ciks for security in manifest.securities] == [[10], [11], [12], [13], [14]]
    assert [security.bars for security in manifest.securities] == [65, 110, 20, 66, 152]
    assert report.securities_of_several_companies == 0
    assert (report.securities, report.bars) == (5, len(rows)) == (5, 413)
    # Company 13's and company 14's trade at the end, and the SEC's list of today names
    # each.
    assert (report.securities_at_the_end, report.securities_named_today) == (2, 2)
    assert [security.named_today for security in manifest.securities] == [[], [], [], [13], [14]]
    assert report.securities_with_a_line == 5


def test_a_tape_does_not_take_the_days_a_line_holds(world_2019) -> None:
    report, manifest, rows = world_2019
    old, taken = manifest.securities[0], manifest.securities[1]

    # The tape is one security with company 10's bars (it holds them all), and it holds
    # company 11's 65 days as KKK too. Company 11 filed under kkk on as many of those
    # days for either; the tape's security holds more bars (130 to 110) and is numbered
    # lower. Only the line says whose the days are: KKK looked up in September, a day it
    # traded, returned company 11's whole life.
    [block] = manifest.shared_blocks
    assert (block.kept_by, block.taken_from, block.days) == (2, 1, 65)
    assert (block.first_day, block.last_day) == (AS_KKK[0], AS_KKK[-1])
    assert block.settled_by == "line"
    assert (block.kept_by_inside, block.taken_from_inside) == (55, 55)
    assert (report.shared_blocks, report.shared_blocks_by_line) == (1, 1)
    assert (report.shared_blocks_by_reports, report.shared_blocks_by_bars) == (0, 0)
    assert (report.bars_taken_out, report.securities_left_out) == (65, 0)

    assert (taken.bars, taken.first_session, taken.last_session) == (
        110,
        ELEVEN_DAYS[0],
        ELEVEN_DAYS[-1],
    )
    assert [row["session"] for row in _of(rows, 2)] == ELEVEN_DAYS
    assert [row["session"] for row in _of(rows, 1)] == TEN_DAYS
    # Two lookups each were made on a day the ticker traded; the tape's was not (KKK
    # did not trade on 2019-12-10).
    assert (old.lines, taken.lines) == (2, 2)
    # Company 11 kept the tape by its last bars. What the tape's security is left with
    # ends in August: company 11 does not own it.
    assert [owner.cik for owner in old.owners] == [10]
    # Company 11's reports, over the tickers that returned its security.
    [owner] = taken.owners
    assert (owner.cik, owner.first_filed, owner.last_filed) == (
        11,
        date(2019, 7, 15),
        date(2019, 12, 10),
    )


def test_two_companies_joined_over_days_with_no_bar_are_two_securities(world_2019) -> None:
    report, manifest, rows = world_2019
    old, new = manifest.securities[2], manifest.securities[3]

    assert (old.ciks, old.bars, old.last_session) == ([12], 20, PPP_OLD[-1])
    assert (new.ciks, new.bars, new.first_session) == ([13], 66, PPP_NEW[0])
    assert [row["session"] for row in _of(rows, 3)] == PPP_OLD
    assert [row["session"] for row in _of(rows, 4)] == PPP_NEW
    # Each of PPP's four answers is cut in two, and each company keeps its own side.
    assert {(piece.symbol, piece.asof) for piece in new.pieces} == {("PPP", END)}
    assert new.named_today == [13] and old.named_today == []


def test_a_company_does_not_own_who_took_the_ticker_it_left(world_2019) -> None:
    report, manifest, rows = world_2019
    security = manifest.securities[4]

    # Company 14 filed reports to December, as SSS. Under RRR it filed one, in June:
    # the fund's bars of November under RRR are not its own, and no one else's.
    assert (security.ciks, security.bars) == ([14], 152)
    assert {piece.symbol for piece in security.pieces} == {"SSS"}
    assert all(row["close"] < FUND_CLOSE for row in rows)
    assert not any(row["symbol"] == "RRR" for row in rows)
    # RRR's answer is two pieces. The first, company 14's days as RRR, is one security
    # with its line; the second is left out.
    assert _by_ticker(manifest)["SSS"] is security
    assert report.pieces_left_out >= 1
    assert security.traded_outside == 0


def test_a_ticker_of_the_secs_list_of_today_is_kept_by_all_the_companys_reports(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    listed = load_bar_lookups(db_session, lookups, base_path=base_path).plan.listed_companies
    frame = module.load_listed_companies(db_session, listed, base_path=base_path).frame

    under = ticker_reports(frame)
    # A window a ticker and a company; BBB is two companies' letters.
    assert under["AAA", 1] == (
        module._number(date(2018, 2, 23)),
        module._number(date(2018, 5, 3)),
    )
    assert under["BBB", 2] != under["BBB", 5]
    # Company 1 names no file by NEW, its ticker of today: there is no such window, and
    # the keeping reads all its reports instead.
    assert ("NEW", 1) not in under
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None
    first = _manifest(base_path, result.dataset_version_id).securities[0]
    assert (first.ciks, first.named_today) == ([1], [])


# --------------------------------------------------------------------- how it is kept


def test_the_version_is_registered_with_what_it_was_made_of(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    version_id = result.dataset_version_id
    assert version_id is not None and result.report is not None

    row = DatasetVersionsRepository(db_session).get_by_dataset_version_id(version_id)
    assert row is not None
    assert row.dataset_name == SECURITIES_DATASET.dataset_key == "securities"
    assert row.source == SECURITIES_SOURCE
    assert row.price_basis == PriceBasis.RAW.value and row.interval == BarInterval.ONE_DAY.value
    assert row.schema_version == SECURITIES_DATASET.schema_version
    assert row.validation_status == "validated"
    assert row.symbol_coverage == 5
    assert (row.date_coverage_start, row.date_coverage_end) == (START, END)
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == SECURITIES_LIFECYCLE
    assert SECURITIES_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES
    assert metadata["content_hash"] == result.content_hash
    assert metadata["bar_lookups"] == lookups
    answers = load_bar_lookups(db_session, lookups, base_path=base_path)
    assert metadata["bar_lookups_content_hash"] == answers.content_hash
    assert metadata["listed_companies"] == answers.plan.listed_companies
    assert metadata["index"] == "test500"
    assert metadata["settings"] == SETTINGS.model_dump(mode="json")
    assert metadata["rows"] == result.report.bars
    assert metadata["report"] == result.report.model_dump(mode="json")
    repository = ParquetSecuritiesRepository(base_path=base_path)
    text = repository.read_manifest(version_id)
    assert metadata["manifest_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert row.source_manifest["bar_lookups"] == lookups

    names = repository.part_names(version_id)
    assert names == ["securities-00001"] and result.parts == 1
    assert staged.is_sealed(SECURITIES_DATASET, base_path, version_id)
    seal = json.loads((repository.version_root(version_id) / staged.SEAL_FILE).read_text())
    assert seal["row_count"] == result.report.bars and seal["checksum"] == result.content_hash
    checksums = db_session.query(Checksums).filter(Checksums.dataset_version == version_id).all()
    assert [Path(found.object_path).name for found in checksums] == ["securities-00001.parquet"]
    table = repository.read_part(version_id, names[0])
    assert table.schema.equals(SECURITIES_SCHEMA)
    assert securities_content_hash(security_digests(table)) == result.content_hash


def test_the_manifest_says_what_the_version_was_made_of(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    assert result.dataset_version_id is not None

    manifest = _manifest(base_path, result.dataset_version_id)
    answers = load_bar_lookups(db_session, lookups, base_path=base_path)
    assert manifest.bar_lookups == lookups
    assert manifest.bar_lookups_content_hash == answers.content_hash
    assert manifest.listed_companies == answers.plan.listed_companies
    assert (manifest.index_name, manifest.start, manifest.end) == ("test500", START, END)
    assert manifest.settings == SETTINGS
    assert [security.security_id for security in manifest.securities] == [1, 2, 3, 4, 5]
    rows = _rows(base_path, result.dataset_version_id)
    for security in manifest.securities:
        assert len(_of(rows, security.security_id)) == security.bars
        assert sum(piece.bars for piece in security.pieces) == security.bars


def test_a_plan_counts_everything_and_writes_nothing(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    said: list[str] = []
    planned = _build(db_session, base_path, lookups, plan_only=True, progress=said.append)

    assert planned.status == "planned" and planned.dataset_version_id is None
    assert (planned.parts, planned.content_hash) == (0, None)
    assert not (base_path / "securities").exists()
    assert said and said[-1] == "9 of 13 pieces kept; making securities of them"
    built = _build(db_session, base_path, lookups)
    assert built.report == planned.report


def test_two_builds_hold_the_same_securities_however_they_are_shared_out(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    said: list[str] = []
    one = _build(db_session, base_path, lookups)
    # 100 rows a part at most, whole securities: 32 + 12, 129, 65 + 8.
    other = _build(db_session, base_path, lookups, part_rows=100, progress=said.append)

    assert one.dataset_version_id != other.dataset_version_id
    assert one.content_hash == other.content_hash and one.report == other.report
    assert (one.parts, other.parts) == (1, 3)
    assert other.dataset_version_id is not None
    repository = ParquetSecuritiesRepository(base_path=base_path)
    held = [
        sorted(set(repository.read_part(other.dataset_version_id, name)["security_id"].to_pylist()))
        for name in repository.part_names(other.dataset_version_id)
    ]
    assert held == [[1, 2], [3], [4, 5]]
    assert said[-1] == "wrote part 3 of 3: 2 securities"
    with pytest.raises(ValueError, match="at least 1"):
        SecuritiesService(db_session, base_path=base_path, part_rows=0)


# --------------------------------------------------------------------- what stops it


def test_bar_lookups_that_are_not_registered_are_refused(
    db_session: Session, base_path: Path
) -> None:
    result = _build(db_session, base_path, "bar_lookups_none")

    assert result.status == "refused"
    assert result.errors == ["dataset version bar_lookups_none is not registered in this database"]
    assert not (base_path / "securities").exists()


def test_another_index_than_the_lookups_were_planned_with_is_refused(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    other = parse_membership_csv(["ticker,start_date,end_date", "AAA,2000-01-03,"], index_name="x")
    result = _build(db_session, base_path, lookups, constituents=other)

    assert result.status == "refused"
    assert "planned with the index 'test500'" in result.errors[0]


def test_an_answer_changed_since_it_was_registered_is_refused(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    answers = ParquetBarLookupsRepository(base_path=base_path)
    name = "lookups-2018-03-01-000"
    table = answers.read_part(lookups, name)
    closes = table["close"].to_pylist()
    closes[0] += 1.0
    changed = table.set_column(3, "close", pa.array(closes, type=pa.float64()))
    # Straight to the file: the storage layer does not write into a whole version.
    pq.write_table(changed, answers.part_path(lookups, name))

    result = _build(db_session, base_path, lookups)

    assert result.status == "refused"
    assert "do not match their registration" in result.errors[0]
    assert not (base_path / "securities").exists()


def test_a_list_that_is_not_the_one_the_lookups_were_planned_from_is_refused(
    db_session: Session, base_path: Path, lookups: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = module.load_listed_companies

    def other(*args: Any, **kwargs: Any) -> Any:
        listed = real(*args, **kwargs)
        return type(listed)(
            dataset_version_id=listed.dataset_version_id,
            content_hash="0" * 64,
            first_quarter=listed.first_quarter,
            last_quarter=listed.last_quarter,
            frame=listed.frame,
        )

    monkeypatch.setattr(module, "load_listed_companies", other)
    result = _build(db_session, base_path, lookups)

    assert result.status == "refused"
    assert "is not the list the bar lookups were planned from" in result.errors[0]


def test_answers_of_which_nothing_is_a_companys_make_no_version(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    # 500 traded bars in a window: no answer here has them.
    nothing = SecuritiesSettings(cut_run=3, inside=500, lead_days=10, slack_days=30)
    result = _build(db_session, base_path, lookups, settings=nothing)

    assert result.status == "refused"
    assert result.errors == ["no piece of any answer is a company's: there is no security"]
    assert result.report is not None and result.report.pieces_kept == 0
    assert not (base_path / "securities").exists()


def test_a_build_that_fails_while_writing_leaves_nothing(
    db_session: Session, base_path: Path, lookups: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*args: Any, **kwargs: Any) -> None:
        raise OSError("the disk is full")

    monkeypatch.setattr(module.staged, "seal", fails)
    with pytest.raises(OSError, match="the disk is full"):
        _build(db_session, base_path, lookups)

    assert list((base_path / "securities").glob("dataset_version=*")) == []
    monkeypatch.undo()
    assert _build(db_session, base_path, lookups).status == "created"


# --------------------------------------------------------------------- the arithmetic


def _table(rows: list[tuple[int, str, date, date, float]]) -> pa.Table:
    return pa.table(
        {
            "security_id": [row[0] for row in rows],
            "symbol": [row[1] for row in rows],
            "asof": [row[2] for row in rows],
            "session": [row[3] for row in rows],
            "close": [row[4] for row in rows],
            "volume": [100.0] * len(rows),
            "trade_count": [5] * len(rows),
        },
        schema=SECURITIES_SCHEMA,
    )


def test_a_securitys_digest_is_of_its_bars_and_of_the_lookup_each_came_from() -> None:
    one, two, three = date(2018, 1, 2), date(2018, 1, 3), date(2018, 1, 4)
    rows = [(1, "AAA", END, one, 1.0), (1, "AAA", END, two, 2.0), (2, "BBB", END, one, 3.0)]
    digests = security_digests(_table(rows))

    assert sorted(digests) == [1, 2] and len(digests[1]) == 64
    # The other security's rows do not change it, nor does the part it is in.
    assert security_digests(_table(rows[:2])) == {1: digests[1]}
    for changed in (
        [(1, "AAA", END, one, 1.0), (1, "AAA", END, two, 2.5)],
        [(1, "AAA", END, one, 1.0), (1, "AAA", END, three, 2.0)],
        [(1, "AAA", END, one, 1.0), (1, "NEW", END, two, 2.0)],
        [(1, "AAA", END, one, 1.0), (1, "AAA", START, two, 2.0)],
        [(1, "AAA", END, one, 1.0)],
    ):
        assert security_digests(_table(changed))[1] != digests[1]
    assert security_digests(_table([])) == {}
    assert securities_content_hash(digests) != securities_content_hash({1: digests[1]})
    assert securities_content_hash(digests) == securities_content_hash(
        dict(reversed(digests.items()))
    )


def test_rows_out_of_day_order_or_a_security_in_two_places_are_refused() -> None:
    one, two = date(2018, 1, 2), date(2018, 1, 3)
    with pytest.raises(ValueError, match="not in day order"):
        security_digests(_table([(1, "AAA", END, two, 1.0), (1, "AAA", END, one, 2.0)]))
    with pytest.raises(ValueError, match="not in day order"):
        security_digests(_table([(1, "AAA", END, one, 1.0), (1, "NEW", END, one, 2.0)]))
    with pytest.raises(ValueError, match="security 1 are not together"):
        security_digests(
            _table(
                [(1, "AAA", END, one, 1.0), (2, "BBB", END, one, 2.0), (1, "AAA", END, two, 3.0)]
            )
        )


def test_a_companys_reports_run_from_its_first_to_its_last_over_all_its_rows(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    from autonomous_trading_platform.application.services.listed_companies_loader import (
        load_listed_companies,
    )

    answers = load_bar_lookups(db_session, lookups, base_path=base_path)
    listed = load_listed_companies(db_session, answers.plan.listed_companies, base_path=base_path)
    reports = company_reports(listed.frame)

    def number(day: date) -> int:
        return (day - date(1970, 1, 1)).days

    assert sorted(reports) == [1, 2, 5, 7, 8]
    assert reports[1] == (number(date(2018, 2, 23)), number(date(2018, 5, 3)))
    assert reports[7] == (number(OLD_FIRST_REPORT), number(date(2018, 6, 15)))
    assert reports[8] == (number(date(2018, 6, 20)), number(date(2018, 6, 20)))


# --------------------------------------------------------------------- the loader


def test_the_loader_returns_the_plan_and_the_registered_hash(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    answers = load_bar_lookups(db_session, lookups, base_path=base_path)

    assert answers.dataset_version_id == lookups and len(answers.content_hash) == 64
    assert len(answers.plan.lookups) == 10
    assert {(lookup.symbol, lookup.asof) for lookup in answers.plan.lookups} == set(_answers())


def test_the_loader_refuses_what_is_not_whole_registered_bar_lookups(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    with pytest.raises(BarLookupsLoadError, match="is not registered"):
        load_bar_lookups(db_session, "bar_lookups_none", base_path=base_path)
    listed = load_bar_lookups(db_session, lookups, base_path=base_path).plan.listed_companies
    with pytest.raises(BarLookupsLoadError, match="not bar lookups"):
        load_bar_lookups(db_session, listed, base_path=base_path)

    repository = ParquetBarLookupsRepository(base_path=base_path)
    missing = repository.part_path(lookups, "lookups-2018-03-01-000")
    kept = missing.read_bytes()
    missing.unlink()
    with pytest.raises(BarLookupsLoadError, match="1 of its files are not on disk"):
        load_bar_lookups(db_session, lookups, base_path=base_path)
    missing.write_bytes(kept)

    staged.unseal(BAR_LOOKUPS_DATASET, base_path, lookups)
    with pytest.raises(BarLookupsLoadError, match="is not whole on disk"):
        load_bar_lookups(db_session, lookups, base_path=base_path)

    plan = repository.version_root(lookups) / staged.PLAN_FILE
    plan.write_text(plan.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(BarLookupsLoadError, match="not the plan it was registered with"):
        load_bar_lookups(db_session, lookups, base_path=base_path)
    plan.unlink()
    with pytest.raises(BarLookupsLoadError, match="has no plan"):
        load_bar_lookups(db_session, lookups, base_path=base_path)


def test_the_loader_refuses_a_version_registered_as_not_validated(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    row = DatasetVersionsRepository(db_session).get_by_dataset_version_id(lookups)
    assert row is not None
    row.validation_status = "failed"
    db_session.flush()
    with pytest.raises(BarLookupsLoadError, match="registered as 'failed', not validated"):
        load_bar_lookups(db_session, lookups, base_path=base_path)

    row.validation_status = "validated"
    row.metadata_json = {k: v for k, v in row.metadata_json.items() if k != "plan_sha256"}
    db_session.flush()
    with pytest.raises(BarLookupsLoadError, match="without its content hash or its plan"):
        load_bar_lookups(db_session, lookups, base_path=base_path)


# --------------------------------------------------------------------- the repository


def test_the_repository_reads_a_part_as_a_file_and_says_what_is_missing(
    db_session: Session, base_path: Path, lookups: str
) -> None:
    result = _build(db_session, base_path, lookups)
    version_id = result.dataset_version_id
    assert version_id is not None
    repository = ParquetSecuritiesRepository(base_path=base_path)

    table = repository.read_part(version_id, "securities-00001")
    assert table.column_names == [field.name for field in SECURITIES_SCHEMA]
    with pytest.raises(FileNotFoundError, match="has no part securities-00002"):
        repository.read_part(version_id, "securities-00002")
    with pytest.raises(FileNotFoundError, match="has no manifest"):
        repository.read_manifest("securities_none")
    odd = repository.part_path(version_id, "odd")
    pq.write_table(table.drop_columns(["volume"]), odd)
    with pytest.raises(ValueError, match=r"lacks column\(s\) \['volume'\]"):
        repository.read_part(version_id, "odd")
