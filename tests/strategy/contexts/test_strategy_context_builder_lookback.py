"""The calendar window a live strategy's history is read from holds its bars.

``lookback_calendar_days`` turns a look-back in 5-minute bars into calendar days. These
tests hold it to the exchange's own calendar: on every trading day from 2007 on, the
window must contain that many bars of whole sessions before the day, early closes
counted at their real length. They also pin what must not move (the window of every
look-back of up to four sessions) and show the fault the rule replaced.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import uuid4

import exchange_calendars as ec
import numpy as np
import pytest

from autonomous_trading_platform.common.annualisation import BARS_PER_DAY
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.strategy.contexts.strategy_context_builder import (
    StrategyContextBuilder,
    lookback_calendar_days,
)
from autonomous_trading_platform.strategy.contracts.strategy_context import StrategyContext
from tests.strategy.contexts.test_strategy_context_builder_splits import _Reader

# A fixed stretch, so the test reads the same sessions whenever it runs. It holds the
# two-day storm closure of 2012 and 45 early closes.
_CALENDAR_START = "2006-01-03"
_CALENDAR_END = "2026-11-27"
# Sessions left behind the first day checked, so the longest look-back has its history.
_HISTORY_SESSIONS = 300

_SESSIONS_CHECKED = (5, 6, 8, 10, 12, 15, 21, 42, 63, 126, 189, 252)


def _window_before_the_change(lookback_bars: int) -> int:
    """The rule as it stood: sessions subtracted as if they were calendar days."""
    if lookback_bars <= 78:
        return lookback_bars * 2 + 14
    return max(lookback_bars // 78 + 5, 10)


class _Sessions:
    """The exchange's sessions with the number of 5-minute bars each one holds."""

    def __init__(self) -> None:
        calendar = ec.get_calendar("XNYS", start=_CALENDAR_START, end=_CALENDAR_END)
        self.days: list[date] = [session.date() for session in calendar.sessions]
        self.opens: list[datetime] = [
            calendar.session_open(s).to_pydatetime() for s in calendar.sessions
        ]
        self.bars: list[int] = [
            int((calendar.session_close(s) - calendar.session_open(s)).total_seconds() // 300)
            for s in calendar.sessions
        ]
        self._ordinals = np.array([day.toordinal() for day in self.days])
        # _bars_through[i] is the bars in every session before self.days[i].
        self._bars_through = np.concatenate([[0], np.cumsum(self.bars)])

    def open_of(self, day: date) -> datetime:
        return self.opens[self.days.index(day)]

    def bars_in_window(self, index: int, calendar_days: int) -> int:
        """Bars of whole sessions from ``calendar_days`` before session ``index`` up to
        the day before it: what a strategy has at that session's first bar."""
        first = int(np.searchsorted(self._ordinals, self._ordinals[index] - calendar_days))
        return int(self._bars_through[index] - self._bars_through[first])

    def days_short(self, lookback_bars: int, calendar_days: int) -> int:
        """On how many of the checked trading days the window holds too few bars."""
        return sum(
            self.bars_in_window(index, calendar_days) < lookback_bars
            for index in range(_HISTORY_SESSIONS, len(self.days))
        )


@pytest.fixture(scope="module")
def sessions() -> _Sessions:
    return _Sessions()


def test_the_calendar_is_the_one_the_tests_assume(sessions: _Sessions) -> None:
    assert max(sessions.bars) == BARS_PER_DAY
    assert sorted(set(sessions.bars)) == [42, 78]  # an early close ends at 13:00
    assert sessions.bars.count(42) == 45
    # 2012-10-29 and 2012-10-30: closed for a storm, on no holiday list.
    assert date(2012, 10, 29) not in sessions.days
    assert date(2012, 10, 30) not in sessions.days


@pytest.mark.parametrize("lookback_sessions", _SESSIONS_CHECKED)
def test_the_window_holds_the_bars_on_every_trading_day(
    sessions: _Sessions, lookback_sessions: int
) -> None:
    lookback_bars = lookback_sessions * BARS_PER_DAY
    assert sessions.days_short(lookback_bars, lookback_calendar_days(lookback_bars)) == 0


def test_the_window_holds_the_bars_for_counts_between_whole_sessions(
    sessions: _Sessions,
) -> None:
    # One bar over a whole number of sessions is the count that needs one session more.
    for lookback_bars in (313, 391, 1_639, 4_915, 9_829, 19_657):
        assert sessions.days_short(lookback_bars, lookback_calendar_days(lookback_bars)) == 0


def test_the_window_holds_two_sessions_more_than_asked(sessions: _Sessions) -> None:
    # Room for a closure nobody scheduled: the storm of 2012 shut the exchange two days.
    for lookback_sessions in _SESSIONS_CHECKED:
        lookback_bars = lookback_sessions * BARS_PER_DAY
        window = lookback_calendar_days(lookback_bars)
        assert sessions.days_short(lookback_bars + 2 * BARS_PER_DAY, window) == 0, lookback_sessions


def test_the_rule_before_the_change_fell_short(sessions: _Sessions) -> None:
    """What the change repairs, measured by the same count the tests above use."""
    checked = len(sessions.days) - _HISTORY_SESSIONS

    def short(lookback_sessions: int) -> int:
        lookback_bars = lookback_sessions * BARS_PER_DAY
        return sessions.days_short(lookback_bars, _window_before_the_change(lookback_bars))

    assert short(4) == 0  # four sessions were always served
    assert 0 < short(5) < checked  # five were not, around holidays
    assert short(15) == checked  # fifteen never were
    assert short(21) == checked
    assert short(252) == checked


def test_look_backs_of_up_to_four_sessions_read_the_window_they_always_did() -> None:
    for lookback_bars in range(1, 4 * BARS_PER_DAY + 1):
        assert lookback_calendar_days(lookback_bars) == _window_before_the_change(lookback_bars)


def test_a_longer_look_back_never_reads_a_shorter_window() -> None:
    # From one session up. Below it the window is wide for another reason (see the rule).
    days = [lookback_calendar_days(bars) for bars in range(BARS_PER_DAY + 1, 20_000)]
    assert all(later >= earlier for earlier, later in zip(days, days[1:], strict=False))
    # And it is never narrower than the old one, which was too narrow.
    assert all(
        lookback_calendar_days(bars) >= _window_before_the_change(bars)
        for bars in range(BARS_PER_DAY + 1, 20_000)
    )


# ---------------------------------------------------------------------------
# Through the builder: a strategy with a month of look-back gets its context
# ---------------------------------------------------------------------------

_SYMBOL = "NVDA"
_VERSION = "v-month"
_MONTH_OF_BARS = 21 * BARS_PER_DAY


def _session_bars(
    sessions: _Sessions, first: date, last: date
) -> list[tuple[datetime, float, int]]:
    """One bar for every 5 minutes of every session from ``first`` to ``last``."""
    rows: list[tuple[datetime, float, int]] = []
    for day, opened, count in zip(sessions.days, sessions.opens, sessions.bars, strict=True):
        if first <= day <= last:
            rows.extend(
                (opened + timedelta(minutes=5 * slot), 100.0, 1_000) for slot in range(count)
            )
    return rows


def _builder(reader: _Reader, lookback_bars: int) -> StrategyContextBuilder:
    return StrategyContextBuilder(
        market_bar_reader=reader,  # type: ignore[arg-type]
        bars_dataset=RAW_BARS_DATASET,
        lookback_bars=lookback_bars,
        dataset_version=_VERSION,
    )


def _build(builder: StrategyContextBuilder, at: datetime) -> StrategyContext | None:
    return builder.build(
        run_id=uuid4(),
        strategy_id="month-look-back",
        symbol=_SYMBOL,
        bar_timestamp=at,
        evaluation_timestamp=at,
    )


def test_a_month_of_look_back_gets_its_context_across_the_winter_holidays(
    sessions: _Sessions,
) -> None:
    # The first bar of 2025-01-02: behind it lie New Year's Day, Christmas, an early
    # close on Christmas Eve, Thanksgiving and the early close after it.
    rows = _session_bars(sessions, date(2024, 9, 3), date(2025, 1, 2))
    reader = _Reader({_VERSION: {_SYMBOL: rows}})
    first_bar_of_the_day = sessions.open_of(date(2025, 1, 2))

    context = _build(_builder(reader, _MONTH_OF_BARS), first_bar_of_the_day)

    assert context is not None
    assert len(context.bars) == _MONTH_OF_BARS
    before = [stamp for stamp, _, _ in rows if stamp < first_bar_of_the_day]
    assert [bar.timestamp for bar in context.bars] == before[-_MONTH_OF_BARS:]
    assert context.bars[-1].timestamp.date() == date(2024, 12, 31)
    # 21 sessions of bars reach back 22 sessions here: two of them closed early.
    assert context.bars[0].timestamp.date() == date(2024, 11, 29)
    # The window asked of the reader starts before the first bar handed over.
    _, _, window_start, window_end = reader.calls[-1]
    assert window_start <= date(2024, 11, 29)
    assert window_end == date(2025, 1, 2)
    # The rule before the change asked for 26 days, from 2024-12-07: not enough.
    assert window_end - timedelta(days=_window_before_the_change(_MONTH_OF_BARS)) > date(
        2024, 11, 29
    )


def test_no_context_when_the_history_is_shorter_than_the_look_back(
    sessions: _Sessions,
) -> None:
    rows = _session_bars(sessions, date(2024, 12, 16), date(2025, 1, 2))
    reader = _Reader({_VERSION: {_SYMBOL: rows}})
    first_bar_of_the_day = sessions.open_of(date(2025, 1, 2))

    assert _build(_builder(reader, _MONTH_OF_BARS), first_bar_of_the_day) is None


def test_a_name_missing_a_third_of_its_bars_gets_no_context_on_a_month(
    sessions: _Sessions,
) -> None:
    """The stated limit: the window is sized for a name with a bar in every slot."""
    rows = _session_bars(sessions, date(2024, 9, 3), date(2025, 1, 2))
    thin = [row for index, row in enumerate(rows) if index % 3 != 0]
    reader = _Reader({_VERSION: {_SYMBOL: thin}})
    first_bar_of_the_day = sessions.open_of(date(2025, 1, 2))

    assert _build(_builder(reader, _MONTH_OF_BARS), first_bar_of_the_day) is None
