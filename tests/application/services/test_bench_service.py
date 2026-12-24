"""A bench cut from versions already stored, and read as a test reads it
(``application/services/bench_service.py`` and ``bench_loader.py``).

Two worlds. The cut is held on a made-up market of three securities, small enough for
every member, end and day left out to be said by hand. The build, the loader and the
way a test reads a bench are held on the world the securities' own tests build
(``test_securities_service``, the 2019 one), with its ranks and its adjusted bars made
by their real builders.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import bench_service as module
from autonomous_trading_platform.application.services.bar_lookups_service import (
    BarLookupsService,
)
from autonomous_trading_platform.application.services.bench_loader import (
    BenchLoadError,
    bench_of,
    index_names,
    load_bench,
    load_index_names,
    why_left_out,
)
from autonomous_trading_platform.application.services.bench_service import (
    BenchBars,
    BenchService,
    bench_dividend_dates,
    bench_history_table,
    bench_name,
    bench_settings,
    cut_bench,
)
from autonomous_trading_platform.application.services.daily_history_loader import (
    load_daily_history,
)
from autonomous_trading_platform.application.services.daily_history_service import (
    DailyHistoryService,
)
from autonomous_trading_platform.application.services.dividend_dates_loader import (
    load_dividend_dates,
)
from autonomous_trading_platform.application.services.dividend_dates_service import (
    DividendDatesService,
)
from autonomous_trading_platform.application.services.history_screen_service import (
    HistoryScreenError,
    history_names,
    history_screen_source,
)
from autonomous_trading_platform.application.services.security_adjusted_bars_service import (
    SecurityAdjustedBarsService,
)
from autonomous_trading_platform.application.services.security_dividends_service import (
    SecurityDividendsService,
)
from autonomous_trading_platform.application.services.security_ranks_service import (
    SecurityRanksService,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.bench import (
    BENCH_SOURCE,
    BenchEnd,
    BenchLeftOutDay,
    BenchManifest,
    BenchMember,
)
from autonomous_trading_platform.contracts.runtime.daily_history import (
    DAILY_HISTORY_LIFECYCLE,
    DAILY_HISTORY_SOURCE,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.dividend_dates import (
    DIVIDEND_DATES_LIFECYCLE,
    DIVIDEND_DATES_SOURCE,
)
from autonomous_trading_platform.contracts.runtime.securities import (
    Security,
    SecurityOwner,
    SecurityPiece,
)
from autonomous_trading_platform.research.event_test.security_dividend_dates import (
    security_dividend_dates,
)
from autonomous_trading_platform.research.signal_screen.history import (
    FAILURES,
    LEFT_OUT,
    LeftOut,
    left_out_sessions,
    members_in_force,
)
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet.datasets import (
    DAILY_HISTORY_DATASET,
    DIVIDEND_DATES_DATASET,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_daily_history_repository import (
    ParquetDailyHistoryRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_adjusted_bars_repository import (
    ParquetSecurityAdjustedBarsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_dividends_repository import (
    ParquetSecurityDividendsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_ranks_repository import (
    ParquetSecurityRanksRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import SECURITY_ADJUSTED_BARS_SCHEMA
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services import bench_bars, bench_members
from tests.application.services import test_corporate_action_records_service as records_world
from tests.application.services import test_securities_service as world
from tests.application.services import test_security_dividends_service as dividends_world

NOW = world.NOW

# ====================================================================== the cut, by hand

_EPOCH = date(1970, 1, 1)
START = date(2020, 1, 1)


def D(offset: int) -> date:  # noqa: N802
    """The made-up market's day ``offset``."""
    return START + timedelta(days=offset)


def N(offset: int) -> int:  # noqa: N802
    """That day as the rules count days."""
    return (D(offset) - _EPOCH).days


# The rank days, and the last day anything has a bar on.
R1, R2, R3 = 100, 130, 160
LAST = 200


def _security(
    number: int, letters: str, cik: int, first: int, last: int, *, filed: tuple[int, int] = (0, 400)
) -> Security:
    return Security(
        security_id=number,
        pieces=[
            SecurityPiece(
                symbol=letters,
                asof=D(last),
                first_session=D(first),
                last_session=D(last),
                bars=last - first + 1,
            )
        ],
        ciks=[cik],
        owners=[SecurityOwner(cik=cik, first_filed=D(filed[0]), last_filed=D(filed[1]))],
        first_session=D(first),
        last_session=D(last),
        bars=last - first + 1,
        traded_bars=last - first + 1,
    )


def _listed(*ciks: int, sic: str = "2834") -> pd.DataFrame:
    """Each company with two reports a month apart: too new to tell, so it counts."""
    return pd.DataFrame(
        {
            "symbol": [f"T{cik}" for cik in ciks],
            "cik": list(ciks),
            "first_filed": [D(0)] * len(ciks),
            "last_filed": [D(30)] * len(ciks),
            "filings": [2] * len(ciks),
            "sic": [sic] * len(ciks),
        }
    )


Bar = tuple[int, int, float, float, float]  # security, day, close, adjusted close, volume


def _flat(security: int, first: int, last: int, price: float = 10.0) -> list[Bar]:
    """A bar every day from ``first`` to ``last``, at one price."""
    return [(security, day, price, price, 100.0) for day in range(first, last + 1)]


def _bars(rows: list[Bar]) -> BenchBars:
    return BenchBars(
        security_id=np.array([row[0] for row in rows], dtype=np.int64),
        day=np.array([N(row[1]) for row in rows], dtype=np.int64),
        close=np.array([row[2] for row in rows], dtype=np.float64),
        adjusted_close=np.array([row[3] for row in rows], dtype=np.float64),
        adjusted_volume=np.array([row[4] for row in rows], dtype=np.float64),
    )


def _ranks(days: dict[int, list[int]]) -> dict[str, np.ndarray]:
    """``days``: each rank day's securities, the most traded first."""
    rows = [
        (N(day), security, place + 1)
        for day, found in days.items()
        for place, security in enumerate(found)
    ]
    return {
        "rank_day": np.array([row[0] for row in rows], dtype=np.int64),
        "rank_security": np.array([row[1] for row in rows], dtype=np.int64),
        "rank": np.array([row[2] for row in rows], dtype=np.int64),
    }


THREE = [
    _security(1, "AAA", 100, 90, LAST),
    _security(2, "BBB", 200, 90, LAST),
    _security(3, "AAA", 300, 90, LAST),
]
TURNS = {R1: [1, 2, 3], R2: [2, 1, 3], R3: [3, 2, 1]}


def _cut(
    bars: list[Bar] | None = None,
    *,
    securities: list[Security] | None = None,
    ranks: dict[int, list[int]] | None = None,
    listed: pd.DataFrame | None = None,
    top: int = 1,
    **given: Any,
) -> module.BenchCut:
    given.setdefault("margin_percent", 0)
    rows = (
        bars
        if bars is not None
        else [*_flat(1, 90, LAST), *_flat(2, 90, LAST), *_flat(3, 90, LAST)]
    )
    return cut_bench(
        securities=securities or THREE,
        listed=listed if listed is not None else _listed(100, 200, 300),
        bars=_bars(rows),
        settings=bench_settings(top, **given),
        **_ranks(ranks or TURNS),
    )


def test_the_settings_of_a_bench_are_the_rules_own_unless_given() -> None:
    settings = bench_settings(1000)
    assert settings.model_dump() == {
        "top": 1000,
        "margin_percent": bench_members.MARGIN_PERCENT,
        "slack_days": bench_members.SLACK_DAYS,
        "span_days": bench_members.SPAN_DAYS,
        "yearly_at_most": bench_members.YEARLY_AT_MOST,
        "left_out_codes": list(bench_members.LEFT_OUT_CODES),
        "move": bench_bars.MOVE,
        "apart": bench_bars.APART,
        "fall": bench_bars.FALL,
        "last_bars": bench_bars.LAST_BARS,
        "end_slack_days": bench_bars.END_SLACK_DAYS,
    }
    assert bench_settings(5, fall=0.75).fall == 0.75 and bench_name(settings) == "bench_top1000"
    with pytest.raises(ValueError, match="not a setting of a bench: falls"):
        bench_settings(5, falls=0.75)


def test_the_most_traded_on_each_rank_day_is_the_member_under_a_name_of_its_own() -> None:
    cut = _cut()
    assert cut.spells == {
        1: [(N(R1), N(R2))],
        2: [(N(R2), N(R3))],
        3: [(N(R3), None)],
    }
    # Two securities end with the letters AAA: each carries its number.
    assert cut.name_of == {1: "AAA#1", 2: "BBB", 3: "AAA#3"}
    assert cut.last_session == {1: N(LAST), 2: N(LAST), 3: N(LAST)}
    assert (cut.written_off, cut.left_out) == ({}, [])


def test_a_bench_of_two_and_a_member_that_stays_within_the_margin() -> None:
    assert _cut(top=2).spells == {
        1: [(N(R1), N(R3))],
        2: [(N(R1), None)],
        3: [(N(R3), None)],
    }
    # Top 1 with a margin of 100%: a member stays while it is in the first two.
    assert _cut(margin_percent=100).spells == {
        1: [(N(R1), N(R3))],
        2: [(N(R2), None)],
        3: [(N(R3), None)],
    }


def test_a_security_never_a_member_is_not_in_the_bench() -> None:
    cut = _cut(ranks={R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 3, 2]})
    assert cut.spells == {1: [(N(R1), None)]} and cut.name_of == {1: "AAA#1"}
    assert cut.report.members_ever == 1 and cut.report.bars == LAST - 90 + 1


def test_a_security_with_no_bar_on_the_rank_day_is_not_a_member_that_day() -> None:
    # Security 1's bars end before the second rank day; the ranks still place it first.
    rows = [*_flat(1, 90, R2 - 1), *_flat(2, 90, LAST), *_flat(3, 90, LAST)]
    cut = _cut(rows, ranks={R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]})
    assert cut.spells == {1: [(N(R1), N(R2))], 2: [(N(R2), None)]}
    # The bar has to be the rank day's own: bars that go on after a day without one do
    # not stand in for it.
    rows = [
        *_flat(1, 90, R2 - 1),
        *_flat(1, R2 + 1, LAST),
        *_flat(2, 90, LAST),
        *_flat(3, 90, LAST),
    ]
    cut = _cut(rows, ranks={R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]})
    assert cut.spells == {1: [(N(R1), N(R2)), (N(R3), None)], 2: [(N(R2), N(R3))]}


def test_a_security_that_changed_its_letters_carries_its_last() -> None:
    pieces = [
        SecurityPiece(symbol="OLD", asof=D(120), first_session=D(90), last_session=D(120), bars=31),
        SecurityPiece(
            symbol="NEW",
            asof=D(LAST),
            first_session=D(121),
            last_session=D(LAST),
            bars=LAST - 120,
        ),
    ]
    # Whichever order the pieces are written in.
    for order in (pieces, pieces[::-1]):
        renamed = THREE[0].model_copy(update={"pieces": order})
        cut = _cut(securities=[renamed, *THREE[1:]])
        # Nobody else ends with NEW, and the other AAA is now alone: no number on either.
        assert cut.name_of == {1: "NEW", 2: "BBB", 3: "AAA"}


def test_the_report_counts_each_rank_days_members_and_the_names_with_a_day_left_out() -> None:
    rows = [
        # Security 1: two days on the line. Security 2's bars start after the first rank
        # day and end before the third. Security 3's start after the first: one day on
        # the line.
        *_stepped(1, 90, LAST, {120: (100.0, 125.0), 140: (100.0, 150.0)}),
        *_flat(2, R1 + 1, R3 - 1),
        *_stepped(3, R1 + 1, LAST, {150: (100.0, 125.0)}),
    ]
    report = _cut(rows, top=3).report
    # One member on the first rank day, three on the second, two on the last.
    assert (report.members_a_day_fewest, report.members_a_day_most) == (1, 3)
    assert report.members_on_the_last_rank_day == 2
    assert (report.days_left_out, report.names_with_a_day_left_out) == (3, 2)


def test_a_security_whose_company_is_not_filing_by_the_day_is_not_a_member_that_day() -> None:
    late = [_security(1, "AAA", 100, 90, LAST, filed=(R2 + 5, 400)), *THREE[1:]]
    cut = _cut(securities=late, ranks={R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]})
    assert cut.spells == {1: [(N(R3), None)], 2: [(N(R1), N(R3))]}
    # The days of slack after its last report are the setting's.
    gone = [_security(1, "AAA", 100, 90, LAST, filed=(0, R1 - 1)), *THREE[1:]]
    days = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]}
    # Its last report is the day before the first rank day: 31 days of slack reach
    # the second rank day, and 30 do not.
    assert _cut(securities=gone, ranks=days, slack_days=R2 - R1 + 1).spells == {
        1: [(N(R1), N(R3))],
        2: [(N(R3), None)],
    }
    assert _cut(securities=gone, ranks=days, slack_days=R2 - R1).spells == {
        1: [(N(R1), N(R2))],
        2: [(N(R2), None)],
    }


def test_a_company_with_a_code_left_out_does_not_count() -> None:
    listed = pd.concat([_listed(100, sic="6221"), _listed(200, 300)], ignore_index=True)
    days = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]}
    assert _cut(listed=listed, ranks=days).spells == {2: [(N(R1), None)]}
    assert _cut(listed=listed, ranks=days, left_out_codes=[]).spells == {1: [(N(R1), None)]}
    assert _cut(listed=listed, ranks=days).report.companies_with_a_code_left_out == 1


def test_a_company_that_files_once_a_year_does_not_count() -> None:
    # Company 100: two reports two years apart. Told, and one a year at most.
    yearly = pd.DataFrame(
        {
            "symbol": ["T100"],
            "cik": [100],
            "first_filed": [D(-730)],
            "last_filed": [D(0)],
            "filings": [2],
            "sic": ["2834"],
        }
    )
    listed = pd.concat([yearly, _listed(200, 300)], ignore_index=True)
    days = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]}
    cut = _cut(listed=listed, ranks=days)
    assert cut.spells == {2: [(N(R1), None)]}
    assert (cut.report.companies_once_a_year, cut.report.companies_not_told) == (1, 2)
    # Asked for a longer stretch than it has, it is too new to tell and counts.
    assert _cut(listed=listed, ranks=days, span_days=800).spells == {1: [(N(R1), None)]}
    assert _cut(listed=listed, ranks=days, yearly_at_most=0.1).spells == {1: [(N(R1), None)]}


def _stepped(
    security: int, first: int, last: int, steps: dict[int, tuple[float, float]]
) -> list[Bar]:
    """Flat bars at 100, with the closes (as traded, adjusted) that ``steps`` give from
    a day on."""
    traded, adjusted = 100.0, 100.0
    rows: list[Bar] = []
    for day in range(first, last + 1):
        traded, adjusted = steps.get(day, (traded, adjusted))
        rows.append((security, day, traded, adjusted, 100.0))
    return rows


def test_a_members_day_with_a_move_the_traded_close_does_not_show_is_left_out() -> None:
    always_one = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]}
    rows = [
        # Day 150: the adjusted close rises a quarter, the close as traded does not move.
        *_stepped(1, 90, LAST, {150: (100.0, 125.0)}),
        # Security 2 has the same day and is never a member: its bars are not read.
        *_stepped(2, 90, LAST, {150: (100.0, 125.0)}),
        *_flat(3, 90, LAST),
    ]
    cut = _cut(rows, ranks=always_one)
    assert cut.left_out == [(1, N(150))]
    assert (cut.report.days_left_out, cut.report.names_with_a_day_left_out) == (1, 1)
    # The line is the setting's.
    assert _cut(rows, ranks=always_one, move=0.3).left_out == []
    assert _cut(rows, ranks=always_one, apart=0.3).left_out == []
    # Both members: both days, a security's together.
    assert _cut(rows, ranks=always_one, top=2).left_out == [(1, N(150)), (2, N(150))]


def test_a_member_whose_bars_end_after_a_fall_of_half_is_written_off() -> None:
    always_one = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 3, 2]}
    rows = [
        # Both closes halve on day 140, and the bars end on day 150.
        *_stepped(1, 90, 150, {140: (50.0, 50.0)}),
        *_stepped(2, 90, 150, {140: (50.0, 50.0)}),
        *_flat(3, 90, LAST),
    ]
    cut = _cut(rows, ranks=always_one)
    # Security 1 was a member on the last rank day of its bars; security 2 never was.
    assert cut.written_off == {1: N(150)}
    assert (cut.report.ends_inside_the_window, cut.report.ends_written_off) == (1, 1)
    assert cut.spells[1] == [(N(R1), N(R3))] and cut.spells[3] == [(N(R3), None)]
    # A halving is no fall of three quarters; and ten bars back the price was halved already.
    assert _cut(rows, ranks=always_one, fall=0.75).written_off == {}
    assert _cut(rows, ranks=always_one, last_bars=10).written_off == {}
    # The window ends where any security's bars do: a bench whose only member has ended
    # still has an end inside the window.
    alone = _cut(rows, ranks={R1: [1, 2, 3], R2: [1, 2, 3]})
    assert set(alone.spells) == {1} and alone.written_off == {1: N(150)}
    # With the window's end taken as near, the bars have not ended.
    assert _cut(rows, ranks=always_one, end_slack_days=LAST - 150).written_off == {}


def test_the_rules_read_only_the_bars_a_test_reads() -> None:
    always_one = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 3, 2]}
    filled = [
        # Its last traded bar is day 150. After it the feed fills five days with a
        # price that halves and no volume: no test reads them.
        *_stepped(1, 90, 150, {}),
        *[(1, day, 50.0, 50.0, 0.0) for day in range(151, 156)],
        *_flat(2, 90, LAST),
        *_flat(3, 90, LAST),
    ]
    cut = _cut(filled, ranks=always_one)
    assert (cut.written_off, cut.left_out) == ({}, [])
    assert cut.report.bars_not_traded == 5
    assert cut.report.bars == (155 - 90 + 1) + (LAST - 90 + 1)
    # A wild adjusted close on a day with no trades is no day left out either.
    wild = [
        *[
            (1, day, 100.0, 900.0 if day == 120 else 100.0, 0.0 if day == 120 else 100.0)
            for day in range(90, LAST + 1)
        ],
        *_flat(2, 90, LAST),
        *_flat(3, 90, LAST),
    ]
    assert _cut(wild, ranks=always_one).left_out == []


def test_the_report_counts_the_cut() -> None:
    report = _cut(top=2).report
    assert (report.securities, report.companies, report.rank_days, report.rank_rows) == (3, 3, 3, 9)
    assert (report.first_rank_day, report.last_rank_day) == (D(R1), D(R3))
    assert (report.members_ever, report.spells, report.names_with_their_number) == (3, 3, 2)
    assert (report.members_a_day_fewest, report.members_a_day_most) == (2, 2)
    assert report.members_on_the_last_rank_day == 2
    bars = 3 * (LAST - 90 + 1)
    assert (report.bars_read, report.bars, report.bars_not_traded) == (bars, bars, 0)
    assert (report.first_bar, report.last_bar) == (D(90), D(LAST))


def test_bars_out_of_order_and_an_owner_the_list_lacks_are_refused() -> None:
    swapped = [*_flat(2, 90, LAST), *_flat(1, 90, LAST), *_flat(3, 90, LAST)]
    with pytest.raises(ValueError, match="not in security then day order"):
        _cut(swapped)
    twice = [*_flat(1, 90, LAST), (1, LAST, 10.0, 10.0, 100.0)]
    with pytest.raises(ValueError, match="two bars of one day"):
        _cut(twice)
    with pytest.raises(ValueError, match="not in the company list"):
        _cut(listed=_listed(100, 200))


# ---------------------------------------------------------------- the tables of a cut


def _part(rows: list[tuple[int, int, float, float, int | None]]) -> pa.Table:
    """``rows``: (security, day, close, adjusted close, trade count)."""
    return pa.table(
        {
            "security_id": [row[0] for row in rows],
            "session": [D(row[1]) for row in rows],
            "close": [row[2] for row in rows],
            "volume": [1000.0 + row[1] for row in rows],
            "trade_count": [row[4] for row in rows],
            "adjusted_close": [row[3] for row in rows],
            "adjusted_volume": [2000.0 + row[1] for row in rows],
        },
        schema=SECURITY_ADJUSTED_BARS_SCHEMA,
    )


def test_the_history_is_every_bar_of_the_members_under_their_names() -> None:
    cut = _cut(ranks={R1: [3, 1, 2], R2: [1, 3, 2], R3: [1, 3, 2]})
    assert cut.name_of == {1: "AAA#1", 3: "AAA#3"}
    parts = [
        _part([(1, 90, 10.0, 5.0, 7), (1, 91, 11.0, 5.5, None), (2, 90, 99.0, 99.0, 1)]),
        _part([(3, 95, 30.0, 30.0, 3)]),
    ]
    table = bench_history_table(parts, cut)
    assert table.schema.names == [
        "symbol",
        "session",
        "close",
        "volume",
        "trade_count",
        "adjusted_close",
        "adjusted_volume",
        "asof",
    ]
    assert table.to_pylist() == [
        {
            "symbol": "AAA#1",
            "session": D(90),
            "close": 10.0,
            "volume": 1090.0,
            "trade_count": 7,
            "adjusted_close": 5.0,
            "adjusted_volume": 2090.0,
            "asof": D(LAST),
        },
        {
            "symbol": "AAA#1",
            "session": D(91),
            "close": 11.0,
            "volume": 1091.0,
            "trade_count": None,
            "adjusted_close": 5.5,
            "adjusted_volume": 2091.0,
            "asof": D(LAST),
        },
        {
            "symbol": "AAA#3",
            "session": D(95),
            "close": 30.0,
            "volume": 1095.0,
            "trade_count": 3,
            "adjusted_close": 30.0,
            "adjusted_volume": 2095.0,
            "asof": D(LAST),
        },
    ]


def test_the_asof_of_a_bar_is_its_securitys_last_session() -> None:
    ended = [_security(1, "AAA", 100, 90, 170), *THREE[1:]]
    cut = _cut(
        [*_flat(1, 90, 170), *_flat(2, 90, LAST), *_flat(3, 90, LAST)],
        securities=ended,
        top=3,
    )
    table = bench_history_table([_part([(1, 90, 10.0, 10.0, 1), (2, 90, 10.0, 10.0, 1)])], cut)
    assert table["asof"].to_pylist() == [D(170), D(LAST)]


def test_each_bar_carries_its_own_securitys_name_whatever_order_the_names_sort_in() -> None:
    letters = [
        _security(1, "ZZZ", 100, 90, LAST),
        _security(2, "MMM", 200, 90, LAST),
        _security(3, "AAA", 300, 90, LAST),
    ]
    cut = _cut(securities=letters, top=3)
    rows: list[tuple[int, int, float, float, int | None]] = [
        (3, 90, 3.0, 3.0, 1),
        (1, 90, 1.0, 1.0, 1),
        (2, 90, 2.0, 2.0, 1),
    ]
    table = bench_history_table([_part(rows)], cut)
    assert list(zip(table["symbol"].to_pylist(), table["close"].to_pylist(), strict=True)) == [
        ("AAA", 3.0),
        ("ZZZ", 1.0),
        ("MMM", 2.0),
    ]


def test_the_manifest_of_a_cut_says_it_in_days_and_names() -> None:
    always_one = {R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 3, 2]}
    rows = [
        # Security 1: a false move on day 120, both closes fall three quarters on day
        # 140 (the adjusted one from 125 to 31.25), and its last bar is on day 150.
        *_stepped(1, 90, 150, {120: (100.0, 125.0), 140: (25.0, 31.25)}),
        *_flat(2, 90, LAST),
        # Security 3: two false moves, said in day order.
        *_stepped(3, 90, LAST, {110: (100.0, 125.0), 105: (100.0, 150.0)}),
    ]
    settings = bench_settings(1, margin_percent=0)
    cut = _cut(rows, ranks=always_one)
    versions = {
        key: f"{key}-x"
        for kind in ("adjusted_bars", "securities", "ranks", "dividends", "listed_companies")
        for key in (kind, f"{kind}_content_hash")
    }
    manifest = module.bench_manifest(
        {**versions, "first_day": D(0), "last_day": D(LAST)}, settings, cut
    )
    assert (manifest.name, manifest.settings) == ("bench_top1", settings)
    assert (manifest.ranks, manifest.ranks_content_hash) == ("ranks-x", "ranks_content_hash-x")
    assert [(member.name, member.security_id, member.spells) for member in manifest.members] == [
        ("AAA#1", 1, [(D(R1), D(R3))]),
        ("AAA#3", 3, [(D(R3), None)]),
    ]
    assert [(end.name, end.last_bar) for end in manifest.written_off] == [("AAA#1", D(150))]
    assert [(out.name, out.day) for out in manifest.left_out] == [
        ("AAA#1", D(120)),
        ("AAA#3", D(105)),
        ("AAA#3", D(110)),
    ]


def test_no_bar_of_a_member_is_an_empty_history() -> None:
    table = bench_history_table([_part([(2, 90, 99.0, 99.0, 1)])], _cut(ranks={R1: [1]}))
    assert table.num_rows == 0 and table.schema.names[0] == "symbol"
    assert bench_history_table([], _cut()).num_rows == 0


# ====================================================================== the build

MEMBERS = {
    "KKK#2": [(date(2019, 9, 2), date(2019, 12, 2))],
    "PPP#4": [(date(2019, 12, 2), None)],
    "SSS": [(date(2019, 9, 2), None)],
}
# The securities' numbers, and how many bars each has.
NUMBER = {"KKK#2": 2, "PPP#4": 4, "SSS": 5}
BARS = {"KKK#2": 110, "PPP#4": 66, "SSS": 152}
# PPP#4's adjusted close doubles on this day and its close as traded does not.
FALSE_MOVE = ("PPP#4", date(2019, 12, 20))
Made = tuple[str, str, str, str]


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def made(db_session: Session, base_path: Path) -> Made:
    return _make(db_session, base_path)


def _make(db_session: Session, base_path: Path) -> Made:
    """The 2019 world on disk and registered: its adjusted bars, its ranks, and the
    securities and the dividends those were made from."""
    lookups = world._lookups(
        db_session,
        base_path,
        sec=world._Sec(rows=world.ROWS_2019, today=world.TODAY_2019),
        answers=world._answers_2019(),
        quarters=("2019q2", "2019q4"),
    )
    built = world._build(db_session, base_path, lookups)
    assert built.status == "created" and built.dataset_version_id is not None, built.errors
    securities = built.dataset_version_id
    pulled = records_world._build(
        db_session, base_path, securities, records_world._Provider(dividends_world._items())
    )
    assert pulled.status == "created" and pulled.dataset_version_id is not None, pulled.errors
    adjusted = BarLookupsService(
        db_session,
        base_path=base_path,
        source=dividends_world._Provider(),
        feed="sip",
        pause_seconds=0,
    ).build_adjusted(securities=securities, now_utc=NOW)
    assert adjusted.status == "created" and adjusted.dataset_version_id is not None
    dividends = SecurityDividendsService(db_session, base_path=base_path).build(
        records=pulled.dataset_version_id, adjusted=adjusted.dataset_version_id, now_utc=NOW
    )
    assert dividends.status == "created" and dividends.dataset_version_id is not None
    pair = SecurityAdjustedBarsService(db_session, base_path=base_path).build(
        dividends=dividends.dataset_version_id, now_utc=NOW
    )
    assert pair.status == "created" and pair.dataset_version_id is not None, pair.errors
    ranks = SecurityRanksService(db_session, base_path=base_path).build(
        securities=securities, now_utc=NOW
    )
    assert ranks.status == "created" and ranks.dataset_version_id is not None, ranks.errors
    return (
        pair.dataset_version_id,
        ranks.dataset_version_id,
        securities,
        dividends.dataset_version_id,
    )


def _build(session: Session, base_path: Path, made: Made, top: int = 2, **options: Any) -> Any:
    settings = bench_settings(top, **options.pop("given", {}))
    asked = {"adjusted_bars": made[0], "ranks": made[1], **options.pop("asked", {})}
    return BenchService(session, base_path=base_path).build(
        settings=settings, now_utc=NOW, **asked, **options
    )


def _of_a_bench(session: Session, dataset_key: str | None = None) -> list[DatasetVersions]:
    rows = session.query(DatasetVersions).filter(DatasetVersions.source == BENCH_SOURCE)
    if dataset_key is not None:
        rows = rows.filter(DatasetVersions.dataset_name == dataset_key)
    return list(rows)


def _nothing_on_disk(base_path: Path) -> bool:
    return not any(
        path.is_file()
        for folder in ("daily_history", "dividend_dates")
        for path in (base_path / folder).rglob("*")
    )


def _row_of(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _pair_rows(base_path: Path, version_id: str, security: int) -> list[dict[str, Any]]:
    repository = ParquetSecurityAdjustedBarsRepository(base_path=base_path)
    rows: list[dict[str, Any]] = []
    for name in repository.part_names(version_id):
        rows.extend(repository.read_part(version_id, name).to_pylist())
    return [row for row in rows if row["security_id"] == security]


def test_the_world_is_the_one_the_expected_members_were_read_off(
    db_session: Session, base_path: Path, made: Made
) -> None:
    ranks = ParquetSecurityRanksRepository(base_path=base_path).read_table(made[1])
    ordered = ranks.sort_by([("rank_day", "ascending"), ("rank", "ascending")]).to_pylist()
    found: dict[date, list[int]] = {}
    for row in ordered:
        found.setdefault(row["rank_day"], []).append(row["security_id"])
    # Security 1's bars end in August and security 2's in November: each is still
    # ranked on a day it has no bar on. Security 4's company first reports in November.
    assert found == {
        date(2019, 9, 2): [1, 5, 2],
        date(2019, 10, 1): [1, 5, 2],
        date(2019, 11, 1): [5, 2],
        date(2019, 12, 2): [4, 5, 2],
    }


def test_a_bench_is_a_daily_history_of_its_members_bars_with_its_dividend_dates(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    assert result.status == "created" and result.errors == []
    assert (result.name, result.securities, result.dividends) == ("bench_top2", made[2], made[3])

    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    assert history.content_hash == result.daily_history_content_hash
    assert (history.index_name, history.feed) == ("bench_top2", "sip")
    assert (history.first_day, history.last_day) == (world.START, world.END)
    frame = history.frame.sort_values(["symbol", "session"], ignore_index=True)
    assert frame.groupby("symbol").size().to_dict() == BARS
    for name, number in NUMBER.items():
        mine = frame[frame["symbol"] == name]
        theirs = _pair_rows(base_path, made[0], number)
        for column in ("session", "close", "volume", "adjusted_close", "adjusted_volume"):
            assert mine[column].tolist() == [row[column] for row in theirs], (name, column)
        # The day the name's letters are its letters: its last session.
        assert set(mine["asof"]) == {theirs[-1]["session"]}

    dates = load_dividend_dates(db_session, result.dividend_dates, base_path=base_path)
    assert dates.content_hash == result.dividend_dates_content_hash
    assert (dates.daily_history, dates.daily_history_content_hash) == (
        result.daily_history,
        history.content_hash,
    )
    # The dates the rule gives the members' securities, under the members' names.
    dividends = ParquetSecurityDividendsRepository(base_path=base_path).read_table(made[3])
    every, _ = security_dividend_dates(dividends.to_pandas())
    number_of = {number: name for name, number in NUMBER.items()}
    expected = sorted(
        (number_of[row.security_id], row.session, row.verdict)
        for row in every.itertuples()
        if row.security_id in number_of
    )
    found = sorted(
        zip(dates.frame["symbol"], dates.frame["session"], dates.frame["verdict"], strict=True)
    )
    assert found == expected and len(found) == 13
    report = result.report
    assert (report.dividend_dates, report.names_with_dividend_dates) == (13, 3)
    assert (
        report.dividend_dates_confirmed,
        report.dividend_dates_price_only,
        report.dividend_dates_too_small,
    ) == (11, 1, 1)


def test_the_manifest_beside_the_bars_says_who_is_a_member_and_what_is_set_aside(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    text = ParquetDailyHistoryRepository(base_path=base_path).read_manifest(result.daily_history)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == result.manifest_sha256
    manifest = BenchManifest.model_validate_json(text)
    assert manifest.name == "bench_top2" and manifest.settings == bench_settings(2)
    assert {member.name: member.spells for member in manifest.members} == MEMBERS
    assert {member.name: member.security_id for member in manifest.members} == NUMBER
    assert manifest.written_off == []
    assert [(out.name, out.day) for out in manifest.left_out] == [FALSE_MOVE]
    assert (manifest.first_day, manifest.last_day) == (world.START, world.END)
    assert (manifest.adjusted_bars, manifest.ranks) == (made[0], made[1])
    assert (manifest.securities, manifest.dividends) == (made[2], made[3])
    for said, version in (
        (manifest.adjusted_bars_content_hash, made[0]),
        (manifest.ranks_content_hash, made[1]),
        (manifest.securities_content_hash, made[2]),
        (manifest.dividends_content_hash, made[3]),
        (manifest.listed_companies_content_hash, manifest.listed_companies),
    ):
        assert said == _row_of(db_session, version).metadata_json["content_hash"]

    report = result.report
    assert (report.securities, report.rank_days, report.rank_rows, report.bars_read) == (
        5,
        4,
        11,
        413,
    )
    assert (report.members_ever, report.spells, report.names_with_their_number) == (3, 3, 2)
    assert (report.bars, report.bars_not_traded) == (328, 0)
    # KKK#2's bars end in November, with no fall: an end, and not one written off.
    assert (report.ends_inside_the_window, report.ends_written_off) == (1, 0)
    assert (report.days_left_out, report.names_with_a_day_left_out) == (1, 1)


def test_both_versions_are_registered_as_a_benchs_with_what_they_were_made_of(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = _row_of(db_session, result.daily_history)
    assert (history.dataset_name, history.source) == ("daily_history", BENCH_SOURCE)
    assert (history.validation_status, history.symbol_coverage) == ("validated", 3)
    assert (history.date_coverage_start, history.date_coverage_end) == (world.START, world.END)
    said = history.metadata_json
    assert said["dataset_lifecycle"] == DAILY_HISTORY_LIFECYCLE
    assert (said["index"], said["bench"], said["feed"]) == ("bench_top2", "bench_top2", "sip")
    assert said["content_hash"] == result.daily_history_content_hash
    assert said["manifest_sha256"] == result.manifest_sha256
    assert said["settings"] == bench_settings(2).model_dump(mode="json")
    manifest = BenchManifest.model_validate_json(
        ParquetDailyHistoryRepository(base_path=base_path).read_manifest(result.daily_history)
    )
    # A reset keeps what a built version was made from.
    assert said["source_versions"] == [
        made[0],
        made[1],
        made[2],
        made[3],
        manifest.listed_companies,
    ]
    assert said["rows"] == 328 and said["report"] == json.loads(result.report.model_dump_json())

    dates = _row_of(db_session, result.dividend_dates)
    assert (dates.dataset_name, dates.source) == ("dividend_dates", BENCH_SOURCE)
    assert (dates.validation_status, dates.symbol_coverage) == ("validated", 3)
    said = dates.metadata_json
    assert said["dataset_lifecycle"] == DIVIDEND_DATES_LIFECYCLE
    assert said["content_hash"] == result.dividend_dates_content_hash
    assert (said["daily_history"], said["daily_history_content_hash"]) == (
        result.daily_history,
        result.daily_history_content_hash,
    )
    assert said["source_versions"] == [result.daily_history, made[3]] and said["rows"] == 13
    assert len(_of_a_bench(db_session)) == 2


def test_a_plan_writes_nothing_and_gives_the_hashes_a_build_will(
    db_session: Session, base_path: Path, made: Made
) -> None:
    planned = _build(db_session, base_path, made, plan_only=True)
    assert planned.status == "planned"
    assert (planned.daily_history, planned.dividend_dates) == (None, None)
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []

    built = _build(db_session, base_path, made)
    assert built.status == "created"
    for field in ("daily_history_content_hash", "manifest_sha256", "dividend_dates_content_hash"):
        assert getattr(planned, field) == getattr(built, field) is not None
    assert planned.report == built.report


def test_a_second_build_of_the_same_bench_writes_nothing(
    db_session: Session, base_path: Path, made: Made
) -> None:
    first = _build(db_session, base_path, made)
    again = _build(db_session, base_path, made)
    assert again.status == "up_to_date"
    assert (again.daily_history, again.dividend_dates) == (
        first.daily_history,
        first.dividend_dates,
    )
    assert len(_of_a_bench(db_session)) == 2


def test_another_bench_is_two_more_versions_and_the_first_is_still_found(
    db_session: Session, base_path: Path, made: Made
) -> None:
    two = _build(db_session, base_path, made)
    one = _build(db_session, base_path, made, top=1)
    assert one.status == "created" and one.name == "bench_top1"
    assert one.daily_history != two.daily_history and one.dividend_dates != two.dividend_dates
    manifest = BenchManifest.model_validate_json(
        ParquetDailyHistoryRepository(base_path=base_path).read_manifest(one.daily_history)
    )
    assert {member.name: member.spells for member in manifest.members} == {
        "PPP#4": [(date(2019, 12, 2), None)],
        "SSS": [(date(2019, 9, 2), date(2019, 12, 2))],
    }
    # The first is not the newest bench any more, and is found all the same.
    assert _build(db_session, base_path, made).status == "up_to_date"
    assert _build(db_session, base_path, made, top=1).status == "up_to_date"
    assert len(_of_a_bench(db_session)) == 4


def test_the_same_bars_with_another_manifest_are_another_bench(
    db_session: Session, base_path: Path, made: Made
) -> None:
    first = _build(db_session, base_path, made)
    # A line no day of the world is on: the same members and bars, no day left out.
    other = _build(db_session, base_path, made, given={"move": 5.0})
    assert other.status == "created"
    assert other.daily_history_content_hash == first.daily_history_content_hash
    assert other.manifest_sha256 != first.manifest_sha256
    assert other.daily_history != first.daily_history
    assert other.report.days_left_out == 0
    # The same dates, and a table of its own that names its own history.
    assert other.dividend_dates_content_hash == first.dividend_dates_content_hash
    assert other.dividend_dates != first.dividend_dates
    dates = load_dividend_dates(db_session, other.dividend_dates, base_path=base_path)
    assert dates.daily_history == other.daily_history


def test_a_history_left_without_its_dates_gets_the_dates_alone(
    db_session: Session, base_path: Path, made: Made
) -> None:
    first = _build(db_session, base_path, made)
    db_session.delete(_row_of(db_session, first.dividend_dates))
    db_session.flush()

    again = _build(db_session, base_path, made)
    assert again.status == "created"
    assert again.daily_history == first.daily_history
    assert again.dividend_dates not in (None, first.dividend_dates)
    assert len(_of_a_bench(db_session, DAILY_HISTORY_DATASET.dataset_key)) == 1
    dates = load_dividend_dates(db_session, again.dividend_dates, base_path=base_path)
    assert dates.daily_history == first.daily_history


# ------------------------------------------------------------------ what is refused


def test_versions_that_are_not_what_a_bench_is_cut_from_are_refused(
    db_session: Session, base_path: Path, made: Made
) -> None:
    def refused(**asked: str) -> str:
        result = _build(db_session, base_path, made, asked=asked)
        assert result.status == "refused" and result.daily_history is None
        return str(result.errors[0])

    assert "not registered" in refused(adjusted_bars="security_adjusted_bars_x")
    assert "not registered" in refused(ranks="security_ranks_x")
    assert "not security adjusted bars" in refused(adjusted_bars=made[1])
    assert "not security ranks" in refused(ranks=made[0])
    row = _row_of(db_session, made[1])
    row.validation_status = "quarantined"
    db_session.flush()
    assert "not validated" in refused()
    row.validation_status = "validated"
    db_session.flush()
    assert _build(db_session, base_path, made, plan_only=True).status == "planned"
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


@pytest.mark.parametrize(
    ("at", "key", "said"),
    [
        (1, "securities", "of the same securities"),
        (1, "securities_content_hash", "of the same securities"),
        (0, "dividends_content_hash", "the dividends registered now hold other rows"),
        (0, "securities_content_hash", "of the same securities"),
        (0, "content_hash", "registered without"),
    ],
)
def test_versions_that_are_not_of_one_set_of_securities_are_refused(
    db_session: Session, base_path: Path, made: Made, at: int, key: str, said: str
) -> None:
    row = _row_of(db_session, made[at])
    row.metadata_json = {**row.metadata_json, key: None if key == "content_hash" else "another"}
    db_session.flush()

    result = _build(db_session, base_path, made)
    assert result.status == "refused" and said in result.errors[0]
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


def test_securities_that_changed_since_the_bars_were_made_are_refused(
    db_session: Session, base_path: Path, made: Made
) -> None:
    for at in (0, 1):
        row = _row_of(db_session, made[at])
        row.metadata_json = {**row.metadata_json, "securities_content_hash": "another"}
    db_session.flush()

    result = _build(db_session, base_path, made)
    assert result.status == "refused"
    assert "the securities registered now hold other bars" in result.errors[0]


def test_securities_that_reach_the_holdout_are_refused(
    db_session: Session, base_path: Path, made: Made, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "HOLDOUT_START", world.END)

    result = _build(db_session, base_path, made)
    assert result.status == "refused" and "holdout" in result.errors[0]
    assert _nothing_on_disk(base_path)


def test_a_bench_of_no_security_and_a_bench_with_no_member_are_refused(
    db_session: Session, base_path: Path, made: Made
) -> None:
    none = _build(db_session, base_path, made, top=0)
    assert none.status == "refused" and "one security or more" in none.errors[0]
    # No company of the world has the code: with every code left out but its own, all count.
    empty = _build(db_session, base_path, made, given={"left_out_codes": ["2834"]})
    assert empty.status == "refused" and "no security is a member" in empty.errors[0]
    assert empty.report is not None and empty.report.members_ever == 0
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


# ------------------------------------------------------------------ files that changed


def _rewrite(path: Path, change: Any) -> None:
    with pq.ParquetFile(path) as file:
        table = file.read()
    pq.write_table(change(table), path)


def _with(table: pa.Table, name: str, at: int, value: Any) -> pa.Table:
    """``table`` with one value of one column changed."""
    column = table[name].to_pylist()
    assert column[at] != value
    column[at] = value
    place = table.schema.get_field_index(name)
    field = table.schema.field(name)
    return table.set_column(place, field, pa.array(column, type=field.type))


def test_ranks_that_are_not_the_ones_registered_are_not_read(
    db_session: Session, base_path: Path, made: Made
) -> None:
    root = ParquetSecurityRanksRepository(base_path=base_path).version_root(made[1])
    (path,) = list(root.rglob("*.parquet"))
    _rewrite(path, lambda table: _with(table, "window_bars", 0, 1))

    with pytest.raises(ValueError, match="security ranks .* does not hold the ranks"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


def test_bars_that_are_not_the_ones_registered_are_not_read(
    db_session: Session, base_path: Path, made: Made
) -> None:
    repository = ParquetSecurityAdjustedBarsRepository(base_path=base_path)
    (name,) = repository.part_names(made[0])
    path = repository.part_path(made[0], name)
    _rewrite(path, lambda table: _with(table, "volume", 3, 1.0))

    with pytest.raises(ValueError, match="security adjusted bars .* do not hold the\\s+rows"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


def test_dividends_that_are_not_the_ones_registered_are_not_read(
    db_session: Session, base_path: Path, made: Made
) -> None:
    root = ParquetSecurityDividendsRepository(base_path=base_path).version_root(made[3])
    (path,) = list(root.rglob("*.parquet"))
    _rewrite(path, lambda table: _with(table, "records", 0, 9))

    with pytest.raises(ValueError, match="security dividends .* does not hold the rows"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


@pytest.mark.parametrize(
    ("dataset", "said"),
    [(DAILY_HISTORY_DATASET, "bench history"), (DIVIDEND_DATES_DATASET, "bench dividend dates")],
)
def test_a_version_that_does_not_read_back_is_not_registered(
    db_session: Session,
    base_path: Path,
    made: Made,
    monkeypatch: pytest.MonkeyPatch,
    dataset: Any,
    said: str,
) -> None:
    write_table = module.write_table

    def faulty(table: pa.Table, asked: Any, *where: Any, **how: Any) -> None:
        # One row is lost on the way to disk.
        write_table(table.slice(1) if asked is dataset else table, asked, *where, **how)

    monkeypatch.setattr(module, "write_table", faulty)

    with pytest.raises(ValueError, match=f"{said} .* does not read\\s+back"):
        _build(db_session, base_path, made)
    assert not any((base_path / dataset.dataset_key).rglob("*.parquet"))
    assert _of_a_bench(db_session, dataset.dataset_key) == []
    # The same command, with nothing in its way, makes what is missing.
    monkeypatch.undo()
    assert _build(db_session, base_path, made).status == "created"
    assert len(_of_a_bench(db_session)) == 2


def test_a_manifest_that_does_not_read_back_is_not_registered(
    db_session: Session, base_path: Path, made: Made, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_plan = module.staged.write_plan

    def faulty(dataset: Any, base: Any, version: str, text: str) -> Path:
        return write_plan(dataset, base, version, text + " ")

    monkeypatch.setattr(module.staged, "write_plan", faulty)

    with pytest.raises(ValueError, match="the manifest does not read back"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _of_a_bench(db_session) == []


# ====================================================================== the 500's builders


def _register_as_the_500s(
    session: Session, dataset: Any, source: str, lifecycle: str, version_id: str, **stored: Any
) -> None:
    """A version the 500's own build made, a day before ``NOW``. Its file is not needed:
    a builder asks the registry which build was its last. ``stored``: what else that
    build keeps with a version; a daily history keeps the index its names are of, and
    finds its last build by it."""
    DatasetRegistrationService(session=session).register(
        DatasetVersion(
            dataset_version_id=version_id,
            dataset_name=dataset.dataset_key,
            created_at=NOW - timedelta(days=1),
            source=source,
            price_basis=PriceBasis.RAW,
            interval=BarInterval.ONE_DAY,
            schema_version=dataset.schema_version,
            symbol_coverage=1,
            date_coverage_start=world.START,
            date_coverage_end=world.END,
            validation_status="validated",
            checksum="0" * 64,
            source_manifest={"pipeline": source},
            metadata_json={"dataset_lifecycle": lifecycle, "content_hash": "f" * 64, **stored},
        )
    )
    session.flush()


def test_the_500s_builders_do_not_take_a_bench_for_their_own_last_build(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = DailyHistoryService(db_session, base_path=base_path)
    dates = DividendDatesService(db_session, base_path=base_path)
    # The bench's two versions are the only ones of their kinds: neither is theirs.
    assert history.latest_build() is None and dates.latest_build() is None

    _register_as_the_500s(
        db_session,
        DAILY_HISTORY_DATASET,
        DAILY_HISTORY_SOURCE,
        DAILY_HISTORY_LIFECYCLE,
        "dh_500",
        index="sp500",
    )
    _register_as_the_500s(
        db_session,
        DIVIDEND_DATES_DATASET,
        DIVIDEND_DATES_SOURCE,
        DIVIDEND_DATES_LIFECYCLE,
        "dd_500",
    )
    # Older than the bench's, and still the last build of each.
    assert history.latest_build() == ("dh_500", "f" * 64)
    assert dates.latest_build() == ("dd_500", "f" * 64)
    # And a bench does not take theirs for its own.
    assert _build(db_session, base_path, made).status == "up_to_date"
    assert _build(db_session, base_path, made).daily_history == result.daily_history


def test_the_registry_finds_the_newest_version_of_a_builder_and_all_of_them(
    db_session: Session, base_path: Path, made: Made
) -> None:
    two = _build(db_session, base_path, made)
    one = _build(db_session, base_path, made, top=1)
    _register_as_the_500s(
        db_session,
        DAILY_HISTORY_DATASET,
        DAILY_HISTORY_SOURCE,
        DAILY_HISTORY_LIFECYCLE,
        "dh_500",
        index="sp500",
    )
    registry = DatasetVersionsRepository(db_session)
    asked: dict[str, Any] = {
        "dataset_name": DAILY_HISTORY_DATASET.dataset_key,
        "price_basis": PriceBasis.RAW,
    }

    of_a_bench = registry.list_validated_by_source(source=BENCH_SOURCE, **asked)
    assert {row.dataset_version_id for row in of_a_bench} == {two.daily_history, one.daily_history}
    mine = registry.get_latest_validated(source=DAILY_HISTORY_SOURCE, **asked)
    assert mine is not None and mine.dataset_version_id == "dh_500"
    newest = registry.get_latest_validated(**asked)
    assert newest is not None and newest.source == BENCH_SOURCE
    assert registry.get_latest_validated(source="nobody", **asked) is None
    # A version that is not validated is no build of anyone's.
    _row_of(db_session, "dh_500").validation_status = "quarantined"
    db_session.flush()
    assert registry.get_latest_validated(source=DAILY_HISTORY_SOURCE, **asked) is None
    assert registry.list_validated_by_source(source=DAILY_HISTORY_SOURCE, **asked) == []


# ====================================================================== read as a test reads


def test_a_bench_brings_its_members_its_ends_and_its_days_left_out(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    bench = load_bench(db_session, history, base_path=base_path)
    assert bench is not None
    assert bench.spells == MEMBERS and bench.failures == {}
    assert bench.left_out == (
        LeftOut(
            symbol=FALSE_MOVE[0],
            first=FALSE_MOVE[1],
            last=FALSE_MOVE[1],
            why=(
                "by the bench's rule: the adjusted close moves 8% or more on the day and "
                "stands 10% or more from the move of the close as traded"
            ),
        ),
    )
    assert bench.manifest.name == "bench_top2"


def test_a_history_that_is_not_a_benchs_brings_nothing(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    row = _row_of(db_session, result.daily_history)
    # As the 500's build registers one: its own source, and no manifest named.
    said = {key: value for key, value in row.metadata_json.items() if key != "manifest_sha256"}
    row.source, row.metadata_json = DAILY_HISTORY_SOURCE, said
    db_session.flush()
    assert load_bench(db_session, history, base_path=base_path) is None


def test_a_manifest_that_cannot_be_trusted_is_not_read(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    row = _row_of(db_session, result.daily_history)
    registered = dict(row.metadata_json)

    def refused(said: str) -> None:
        db_session.flush()
        with pytest.raises(BenchLoadError, match=said):
            load_bench(db_session, history, base_path=base_path)
        row.source, row.metadata_json = BENCH_SOURCE, registered

    row.source = DAILY_HISTORY_SOURCE
    refused("with a bench's\\s+manifest, or as a bench's without one")
    row.metadata_json = {**registered, "manifest_sha256": None}
    refused("with a bench's\\s+manifest, or as a bench's without one")
    row.metadata_json = {**registered, "manifest_sha256": "0" * 64}
    refused("not the one it was registered with")

    repository = ParquetDailyHistoryRepository(base_path=base_path)
    path = repository.version_root(result.daily_history) / "_plan.json"
    text = path.read_text(encoding="utf-8")

    def on_disk(change: Any, said: str) -> None:
        changed = change(json.loads(text))
        written = json.dumps(changed)
        path.write_text(written, encoding="utf-8")
        sha = hashlib.sha256(written.encode("utf-8")).hexdigest()
        row.metadata_json = {**registered, "manifest_sha256": sha}
        refused(said)

    on_disk(lambda found: {**found, "name": "bench_top9"}, "its manifest\\s+is of 'bench_top9'")
    on_disk(lambda found: {**found, "last_day": "2019-12-30"}, "its manifest is of")
    on_disk(lambda found: {**found, "members": "nobody"}, "cannot be read \\(1 error")
    on_disk(
        lambda found: {**found, "written_off": [{"name": "ZZZ", "last_bar": "2019-11-29"}]},
        "1 name\\(s\\) that are no\\s+member's: ZZZ",
    )
    path.unlink()
    refused("has no manifest under")
    db_session.flush()


def test_a_missing_bench_row_is_said(db_session: Session, base_path: Path, made: Made) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    db_session.delete(_row_of(db_session, result.daily_history))
    db_session.flush()
    with pytest.raises(BenchLoadError, match="not registered"):
        load_bench(db_session, history, base_path=base_path)


def _manifest(**given: Any) -> BenchManifest:
    said: dict[str, Any] = {
        "name": "bench_top1",
        "settings": bench_settings(1),
        "first_day": D(0),
        "last_day": D(LAST),
        "members": [
            BenchMember(name="AAA", security_id=1, spells=[(D(R1), D(R2)), (D(R3), None)]),
            BenchMember(name="BBB", security_id=2, spells=[(D(R2), D(R3))]),
        ],
        "written_off": [BenchEnd(name="BBB", last_bar=D(170))],
        "left_out": [
            BenchLeftOutDay(name="AAA", day=D(150)),
            BenchLeftOutDay(name="AAA", day=D(151)),
        ],
        **{
            key: "x"
            for kind in ("adjusted_bars", "securities", "ranks", "dividends", "listed_companies")
            for key in (kind, f"{kind}_content_hash")
        },
    }
    manifest: BenchManifest = BenchManifest.model_validate({**said, **given})
    return manifest


def test_a_manifest_is_read_in_the_shapes_a_test_reads_the_500s_in() -> None:
    manifest = _manifest()
    bench = bench_of(manifest)
    assert bench.spells == {"AAA": [(D(R1), D(R2)), (D(R3), None)], "BBB": [(D(R2), D(R3))]}
    assert bench.failures == {"BBB": D(170)}
    why = why_left_out(manifest)
    assert bench.left_out == (
        LeftOut("AAA", D(150), D(150), why),
        LeftOut("AAA", D(151), D(151), why),
    )
    # The line said is the bench's own.
    other = _manifest(settings=bench_settings(1, move=0.25, apart=0.5))
    assert "moves 25% or more" in why_left_out(other) and "stands 50% or more" in why_left_out(
        other
    )


@pytest.mark.parametrize(
    ("given", "said"),
    [
        (
            {
                "members": [
                    BenchMember(name="AAA", security_id=1),
                    BenchMember(name="AAA", security_id=2),
                ],
                "written_off": [],
                "left_out": [],
            },
            "two members one name",
        ),
        ({"written_off": [BenchEnd(name="CCC", last_bar=D(170))]}, "no\\s+member's: CCC"),
        ({"left_out": [BenchLeftOutDay(name="DDD", day=D(150))]}, "no\\s+member's: DDD"),
    ],
)
def test_a_manifest_that_names_a_stranger_or_one_name_twice_is_refused(
    given: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        bench_of(_manifest(**given))


def test_a_test_handed_a_bench_reads_the_benchs_own_and_handed_the_500_the_lists_by_hand(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    source = history_screen_source(
        db_session, daily_history=result.daily_history, base_path=base_path
    )
    assert source.history.dataset_version_id == result.daily_history
    assert source.spells == MEMBERS and source.failures == {}
    assert [(out.symbol, out.first, out.last) for out in source.left_out] == [
        (FALSE_MOVE[0], FALSE_MOVE[1], FALSE_MOVE[1])
    ]
    assert source.failures is not FAILURES and source.left_out is not LEFT_OUT

    # A manifest that cannot be trusted stops the test before anything is read.
    row = _row_of(db_session, result.daily_history)
    row.metadata_json = {**row.metadata_json, "manifest_sha256": "0" * 64}
    db_session.flush()
    with pytest.raises(HistoryScreenError, match="not the one it was registered with"):
        history_screen_source(db_session, daily_history=result.daily_history, base_path=base_path)


def test_a_bench_lays_out_as_a_test_lays_a_history_out(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    bench = load_bench(db_session, history, base_path=base_path)
    assert bench is not None
    sessions = world._sessions(date(2019, 6, 3), world.END)

    names, without_bars, not_read = history_names(history, sessions, failures=bench.failures)
    symbols = [name.symbol for name in names]
    assert (symbols, without_bars, not_read) == (["KKK#2", "PPP#4", "SSS"], [], 0)
    assert [len(name) for name in names] == [BARS[symbol] for symbol in symbols]

    members = members_in_force(bench.spells, symbols, sessions)
    at = {day: index for index, day in enumerate(sessions)}
    first, turn = at[date(2019, 9, 2)], at[date(2019, 12, 2)]
    # Nobody before the first rank day; then KKK#2 and SSS; PPP#4 takes KKK#2's place.
    assert not members[:first].any()
    assert members[first:turn].tolist() == [[True, False, True]] * (turn - first)
    assert members[turn:].tolist() == [[False, True, True]] * (len(sessions) - turn)

    out, spans = left_out_sessions(
        bench.left_out, names, sessions, longest_hold=2, reach_bars=0, reach_sessions=3
    )
    day = at[FALSE_MOVE[1]]
    (span,) = spans
    assert (span.first_session, span.last_session) == (day - 2, day + 4)
    assert np.flatnonzero(out[:, 1]).tolist() == list(range(day - 2, day + 5))
    assert not out[:, [0, 2]].any()


def test_the_dividend_dates_of_a_cut_are_those_of_its_members_alone() -> None:
    # Two securities with one confirmed dividend each; only security 1 is a member.
    rows = pd.DataFrame(
        {
            "security_id": [1, 2],
            "session": [D(120), D(120)],
            "verdict": ["confirmed", "confirmed"],
            "symbol": ["AAA", "BBB"],
            "by_stretch": [False, False],
            "owner_id": [None, None],
            "part": [0.01, 0.01],
            "allowance": [0.001, 0.001],
            "close_before": [10.0, 10.0],
            "cash": [0.1, 0.1],
            "records": [1, 1],
            "special": [False, False],
        }
    )
    cut = _cut(ranks={R1: [1, 2, 3], R2: [1, 2, 3], R3: [1, 2, 3]})
    table, counts = bench_dividend_dates(rows, cut)
    assert table.to_pylist() == [
        {
            "symbol": "AAA#1",
            "session": D(120),
            "verdict": "confirmed",
            "part": 0.01,
            "allowance": 0.001,
            "close_before": 10.0,
            "cash": 0.1,
            "records": 1,
            "special": False,
        }
    ]
    assert counts == {
        "dividend_dates": 1,
        "dividend_dates_confirmed": 1,
        "dividend_dates_price_only": 0,
        "dividend_dates_too_small": 0,
        "names_with_dividend_dates": 1,
    }


# ====================================================================== the index's names


def _lettered(number: int, *pieces: tuple[str, int, int], in_index: bool = False) -> Security:
    """A security whose bars come from these lookups: the letters, the first day, the last."""
    first, last = min(piece[1] for piece in pieces), max(piece[2] for piece in pieces)
    one = _security(number, pieces[0][0], 10 * number, first, last)
    made: Security = one.model_copy(
        update={
            "in_index": in_index,
            "pieces": [
                SecurityPiece(
                    symbol=letters,
                    asof=D(last),
                    first_session=D(first),
                    last_session=D(last),
                    bars=last - first + 1,
                )
                for letters, first, last in pieces
            ],
        }
    )
    return made


def test_a_name_is_the_indexs_by_the_securities_word_or_by_its_letters_in_a_stay() -> None:
    manifest = _manifest()  # AAA is security 1, BBB security 2
    plain = [_lettered(1, ("AAA", 100, 200)), _lettered(2, ("BBB", 100, 200))]
    assert index_names(manifest, plain, {}) == frozenset()
    # The securities' own word, whatever letters the index knew it by.
    owned = [_lettered(1, ("AAA", 100, 200), in_index=True), plain[1]]
    assert index_names(manifest, owned, {}) == {"AAA"}
    assert index_names(manifest, owned, {"OLD": [(D(0), None)]}) == {"AAA"}
    # Its letters, over days that overlap a stay of those letters in the index.
    assert index_names(manifest, plain, {"BBB": [(D(150), D(160))]}) == {"BBB"}
    assert index_names(manifest, plain, {"BBB": [(D(0), None)]}) == {"BBB"}
    assert index_names(manifest, owned, {"BBB": [(D(150), D(160))]}) == {"AAA", "BBB"}
    # A security of the table that is no member of the bench is nobody's name.
    more = [*plain, _lettered(3, ("CCC", 100, 200), in_index=True)]
    assert index_names(manifest, more, {"CCC": [(D(0), None)]}) == frozenset()


@pytest.mark.parametrize(
    ("stay", "the_indexs"),
    [
        # The ticker left on the bars' first day: it was no member on any of them.
        ((D(0), D(100)), False),
        ((D(0), D(101)), True),
        # It came in on the bars' last day, and the day after.
        ((D(200), None), True),
        ((D(201), None), False),
        ((D(201), D(300)), False),
        ((D(120), D(121)), True),
    ],
)
def test_a_stay_overlaps_the_bars_from_its_first_day_to_the_day_before_it_left(
    stay: tuple[date, date | None], the_indexs: bool
) -> None:
    plain = [_lettered(1, ("AAA", 100, 200)), _lettered(2, ("BBB", 100, 200))]
    found = index_names(_manifest(), plain, {"BBB": [(D(300), D(310)), stay]})
    assert found == ({"BBB"} if the_indexs else frozenset())


def test_every_lookup_a_securitys_bars_come_from_is_read_and_under_its_own_letters() -> None:
    manifest = _manifest()
    # Security 2 traded as OLD to day 149 and as BBB from day 150.
    changed = [_lettered(1, ("AAA", 100, 200)), _lettered(2, ("BBB", 150, 200), ("OLD", 100, 149))]
    assert index_names(manifest, changed, {"OLD": [(D(0), D(120))]}) == {"BBB"}
    # A stay of OLD after it stopped trading as OLD is another company's.
    assert index_names(manifest, changed, {"OLD": [(D(150), None)]}) == frozenset()
    # And a stay of BBB before it took those letters.
    assert index_names(manifest, changed, {"BBB": [(D(0), D(150))]}) == frozenset()
    assert index_names(manifest, changed, {"BBB": [(D(0), D(151))]}) == {"BBB"}
    # Letters no lookup of its carries say nothing of it.
    assert index_names(manifest, changed, {"XXX": [(D(0), None)]}) == frozenset()


def test_a_member_whose_security_the_table_does_not_hold_is_refused() -> None:
    with pytest.raises(ValueError, match="member BBB is security 2, which the\\s+securities"):
        index_names(_manifest(), [_lettered(1, ("AAA", 100, 200))], {})


def _stays(*lines: str, index_name: str = "test500") -> Any:
    return world.parse_membership_csv(["ticker,start_date,end_date", *lines], index_name=index_name)


def test_the_index_names_of_a_stored_bench_are_read_from_its_securities_and_the_member_file(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    bench = load_bench(db_session, history, base_path=base_path)
    assert bench is not None and set(bench.spells) == {"KKK#2", "PPP#4", "SSS"}

    def names(constituents: Any) -> frozenset[str]:
        return load_index_names(db_session, bench, constituents=constituents, base_path=base_path)

    # The world's own index names AAA and ZZZ: no member of this bench.
    assert names(world.INDEX) == frozenset()
    # KKK#2 has bars from 2019-07-01: a stay of KKK to August overlaps them. Another
    # security traded as KKK too, and is no member of the bench. PPP#4's bars begin on
    # 2019-10-01, the day PPP left.
    given = _stays("KKK,2019-01-01,2019-08-01", "PPP,2019-01-01,2019-10-01")
    assert names(given) == {"KKK#2"}
    assert names(_stays("PPP,2019-01-01,2019-10-02", "SSS,2019-12-31,")) == {"PPP#4", "SSS"}
    # A stay that ended before its bars begin is another company's.
    assert names(_stays("SSS,2000-01-03,2016-01-04")) == frozenset()
    # And one that began after its last bar: KKK#2's is on 2019-11-29.
    assert names(_stays("KKK,2019-12-02,")) == frozenset()
    assert names(_stays("KKK,2019-11-29,")) == {"KKK#2"}


def test_index_names_are_not_read_from_securities_that_cannot_be_trusted(
    db_session: Session, base_path: Path, made: Made
) -> None:
    result = _build(db_session, base_path, made)
    history = load_daily_history(db_session, result.daily_history, base_path=base_path)
    bench = load_bench(db_session, history, base_path=base_path)
    assert bench is not None

    def changed(**update: Any) -> Any:
        return replace(bench, manifest=bench.manifest.model_copy(update=update))

    def names(given: Any, constituents: Any = world.INDEX) -> frozenset[str]:
        return load_index_names(db_session, given, constituents=constituents, base_path=base_path)

    with pytest.raises(BenchLoadError, match="bench bench_top2: dataset version nowhere is not"):
        names(changed(securities="nowhere"))
    with pytest.raises(BenchLoadError, match="was cut from securities .* they are now"):
        names(changed(securities_content_hash="0" * 64))
    with pytest.raises(BenchLoadError, match="made for the index\\s+'test500', and the member"):
        names(bench, _stays("KKK,2019-01-01,", index_name="another"))
    stranger = BenchMember(name="XXX", security_id=99, spells=[(date(2019, 9, 2), None)])
    with pytest.raises(BenchLoadError, match="member XXX is security 99"):
        names(changed(members=[*bench.manifest.members, stranger]))


def test_the_event_tests_source_brings_the_index_names_only_when_asked(
    db_session: Session, base_path: Path, made: Made, monkeypatch: pytest.MonkeyPatch
) -> None:
    from autonomous_trading_platform.application.services import event_test_service
    from autonomous_trading_platform.application.services.event_test_service import (
        EventTestError,
        event_test_source,
    )

    result = _build(db_session, base_path, made)
    asked = {
        "daily_history": result.daily_history,
        "dividend_dates": result.dividend_dates,
        "base_path": base_path,
    }
    assert event_test_source(db_session, **asked).of_index is None
    given = _stays("SSS,2019-06-03,")
    source = event_test_source(db_session, index_names=True, constituents=given, **asked)
    assert source.of_index == frozenset({"SSS"})
    assert set(source.prices.spells) == {"KKK#2", "PPP#4", "SSS"}
    # Securities made for another index than the member file's: the test's own refusal.
    other = _stays("SSS,2019-06-03,", index_name="another")
    with pytest.raises(EventTestError, match="and the member file here is of 'another'"):
        event_test_source(db_session, index_names=True, constituents=other, **asked)
    # An earnings dates table is handed on with them as a dividend dates table is (a
    # stand-in for the table: this world has none).
    monkeypatch.setattr(
        event_test_service, "load_earnings_dates", lambda session, version, base_path: version
    )
    of_earnings = event_test_source(
        db_session,
        daily_history=result.daily_history,
        earnings_dates="earnings_dates_x",
        index_names=True,
        constituents=given,
        base_path=base_path,
    )
    handed: Any = of_earnings.dates
    assert handed == "earnings_dates_x" and of_earnings.events == "earnings"
    assert of_earnings.of_index == frozenset({"SSS"})
