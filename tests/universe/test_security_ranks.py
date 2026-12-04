"""The ranks' arithmetic: which days are rank days, what a window holds, the middle of a
security's trading over it, and the order of the ranks."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from autonomous_trading_platform.universe.services.security_ranks import (
    MONTHS_BEFORE,
    RankWindow,
    middles,
    rank_windows,
    ranks,
)

EPOCH = date(1970, 1, 1)


def _number(day: date) -> int:
    return (day - EPOCH).days


def _weekdays(first: date, last: date) -> np.ndarray:
    days = []
    day = first
    while day <= last:
        if day.weekday() < 5:
            days.append(_number(day))
        day += timedelta(days=1)
    return np.array(days, dtype=np.int64)


SESSIONS = _weekdays(date(2016, 1, 4), date(2016, 6, 30))


def _at(day: date) -> int:
    return int(np.searchsorted(SESSIONS, _number(day)))


def test_a_rank_day_is_a_months_first_session_with_three_months_of_sessions_before_it() -> None:
    windows = rank_windows(SESSIONS)

    assert MONTHS_BEFORE == 3
    # January to March are read on the first session of April, and so on: 2016-05-01
    # is a Sunday, so May's rank day is the 2nd.
    assert [window.day for window in windows] == [
        _number(date(2016, 4, 1)),
        _number(date(2016, 5, 2)),
        _number(date(2016, 6, 1)),
    ]
    assert (windows[0].first, windows[0].past) == (0, _at(date(2016, 4, 1)))
    assert (windows[1].first, windows[1].past) == (_at(date(2016, 2, 1)), _at(date(2016, 5, 2)))
    assert windows[0].sessions == _at(date(2016, 4, 1))


def test_the_rank_day_itself_is_not_in_its_window() -> None:
    window = rank_windows(SESSIONS)[0]
    assert SESSIONS[window.past] == window.day
    dollars = np.full((1, len(SESSIONS)), 100.0)
    before = middles(dollars, window)

    # Whatever trades on the rank day and after it, the rank day's middle is the same.
    dollars[0, window.past :] = 1e12

    assert middles(dollars, window).tolist() == before.tolist() == [100.0]


def test_fewer_months_than_a_window_reads_give_no_rank_day() -> None:
    assert rank_windows(_weekdays(date(2016, 1, 4), date(2016, 3, 31))) == []
    assert rank_windows(np.array([], dtype=np.int64)) == []
    assert len(rank_windows(SESSIONS, months_before=1)) == 5


def test_sessions_that_begin_in_the_middle_of_a_month_make_the_first_window_shorter() -> None:
    late = _weekdays(date(2016, 1, 20), date(2016, 4, 29))

    windows = rank_windows(late)

    assert [window.day for window in windows] == [_number(date(2016, 4, 1))]
    assert windows[0].first == 0 and windows[0].sessions < rank_windows(SESSIONS)[0].sessions


def test_sessions_must_rise_each_once_and_a_window_reads_a_month_at_least() -> None:
    with pytest.raises(ValueError, match="rising"):
        rank_windows(np.array([5, 5, 6], dtype=np.int64))
    with pytest.raises(ValueError, match="rising"):
        rank_windows(SESSIONS[::-1])
    with pytest.raises(ValueError, match="at least 1"):
        rank_windows(SESSIONS, months_before=0)


def test_a_session_with_no_bar_is_a_day_of_nothing_traded() -> None:
    window = RankWindow(day=0, first=0, past=10)
    dollars = np.zeros((3, 12))
    dollars[0, :6] = 50.0  # a bar with volume on 6 of the 10 sessions: more than half
    dollars[1, :5] = 50.0  # on just half: the middle is half way down to nothing, a rank
    dollars[2, :4] = 50.0  # on 4 of the 10: its middle day traded nothing

    found = middles(dollars, window)

    assert found.tolist() == [50.0, 25.0, 0.0]
    assert ranks(found).tolist() == [1, 2, 0]

    # A window of an odd number of sessions has one middle day: 5 of the 9 is a rank,
    # 4 of the 9 is none.
    odd = middles(dollars[:, :9], RankWindow(day=0, first=0, past=9))

    assert odd.tolist() == [50.0, 50.0, 0.0]


def test_one_heavy_day_does_not_lift_a_quiet_name() -> None:
    window = RankWindow(day=0, first=0, past=9)
    dollars = np.full((2, 9), 10.0)
    dollars[1] = 20.0
    dollars[0, 4] = 1e9

    assert middles(dollars, window).tolist() == [10.0, 20.0]


def test_ranks_run_from_the_largest_and_of_two_equal_the_earlier_comes_first() -> None:
    found = ranks(np.array([5.0, 0.0, 9.0, 5.0, -1.0]))

    assert found.tolist() == [2, 0, 1, 3, 0]
    assert found.dtype == np.int32
    assert ranks(np.array([])).tolist() == []
    assert ranks(np.zeros(3)).tolist() == [0, 0, 0]
