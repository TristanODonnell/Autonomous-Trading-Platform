"""What a bench reads off its members' bars: the days left out and the ends written
off (``universe/services/bench_bars.py``).

Every line of each rule is held at its boundary, with numbers that are exact in
floating point (a move of a quarter, a fall of a half), so "on the line" means on it.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from autonomous_trading_platform.universe.services.bench_bars import (
    APART,
    END_SLACK_DAYS,
    FALL,
    LAST_BARS,
    MOVE,
    LastBars,
    bars_read,
    false_moves,
    last_bars,
    written_off,
)

# ------------------------------------------------------------------ the bars a test reads


def test_a_bar_is_read_when_it_has_trades_and_a_price() -> None:
    closes = np.array([10.0, 10.0, 0.0, -1.0, np.nan, np.inf, 10.0])
    volumes = np.array([5.0, 0.0, 5.0, 5.0, 5.0, 5.0, np.nan])
    assert bars_read(closes, volumes).tolist() == [True, False, False, False, False, False, False]


def test_the_closes_and_the_volumes_are_one_length() -> None:
    with pytest.raises(ValueError, match="same length"):
        bars_read(np.array([1.0, 2.0]), np.array([1.0]))


# ------------------------------------------------------------------ the days left out


def _moves(rows: list[tuple[int, int, float, float]], **settings: Any) -> list[bool]:
    """``rows``: (security, day, close as traded, adjusted close)."""
    columns = [np.array(column) for column in zip(*rows, strict=True)]
    found: list[bool] = false_moves(*columns, **settings).tolist()
    return found


def test_the_settings_are_the_line_the_hand_list_was_drawn_by() -> None:
    assert (MOVE, APART) == (0.08, 0.10)


def test_a_move_of_the_adjusted_close_that_the_traded_close_does_not_show_is_left_out() -> None:
    # Day 2: the adjusted close rises a quarter, the close as traded falls a quarter.
    rows = [(7, 1, 100.0, 100.0), (7, 2, 75.0, 125.0), (7, 3, 75.0, 125.0)]
    assert _moves(rows) == [False, True, False]


def test_a_move_both_closes_show_is_not_left_out() -> None:
    rows = [(7, 1, 100.0, 50.0), (7, 2, 125.0, 62.5), (7, 3, 100.0, 50.0)]
    assert _moves(rows) == [False, False, False]


def test_a_plain_split_is_not_left_out() -> None:
    # 2 for 1 on day 2: the close as traded halves, the adjusted close does not move.
    rows = [(7, 1, 100.0, 50.0), (7, 2, 50.0, 50.0)]
    assert _moves(rows) == [False, False]


def test_a_split_with_a_real_move_that_day_is_left_out_too() -> None:
    # 2 for 1 and a real rise of a quarter: on the line, and no day is judged by hand.
    rows = [(7, 1, 100.0, 50.0), (7, 2, 62.5, 62.5)]
    assert _moves(rows) == [False, True]


@pytest.mark.parametrize(
    ("adjusted", "expected"),
    [(125.0, True), (124.0, False), (75.0, True), (76.0, False)],
)
def test_the_adjusted_move_is_on_the_line_or_past_it_either_way(
    adjusted: float, expected: bool
) -> None:
    # The traded close is far from every adjusted close tried: only the move decides.
    rows = [(7, 1, 100.0, 100.0), (7, 2, 400.0, adjusted)]
    assert _moves(rows, move=0.25, apart=0.5) == [False, expected]


@pytest.mark.parametrize(
    ("traded", "expected"),
    [(75.0, True), (76.0, False), (175.0, True), (174.0, False)],
)
def test_the_two_moves_stand_apart_by_the_line_or_more_either_way(
    traded: float, expected: bool
) -> None:
    # The adjusted close rises a quarter; the traded close stands half apart, or less.
    rows = [(7, 1, 100.0, 100.0), (7, 2, traded, 125.0)]
    assert _moves(rows, move=0.25, apart=0.5) == [False, expected]


def test_a_securitys_first_bar_is_never_left_out() -> None:
    # Security 8's first bar stands far from security 7's last: not a move of either.
    rows = [(7, 1, 100.0, 100.0), (7, 2, 100.0, 100.0), (8, 1, 10.0, 500.0), (8, 2, 10.0, 500.0)]
    assert _moves(rows) == [False, False, False, False]


def test_each_securitys_moves_are_its_own() -> None:
    rows = [
        (7, 1, 100.0, 100.0),
        (7, 2, 75.0, 125.0),
        (8, 1, 100.0, 100.0),
        (8, 2, 100.0, 100.0),
        (8, 3, 75.0, 125.0),
    ]
    assert _moves(rows) == [False, True, False, False, True]


def test_no_bar_and_one_bar_have_no_move() -> None:
    nothing = np.zeros(0)
    assert false_moves(nothing, nothing, nothing, nothing).tolist() == []
    assert _moves([(7, 1, 100.0, 100.0)]) == [False]


@pytest.mark.parametrize(
    ("rows", "said"),
    [
        ([(7, 2, 1.0, 1.0), (7, 1, 1.0, 1.0)], "day order"),
        ([(7, 1, 1.0, 1.0), (7, 1, 1.0, 1.0)], "day order"),
        ([(7, 1, 1.0, 1.0), (8, 1, 1.0, 1.0), (7, 2, 1.0, 1.0)], "not together"),
        ([(7, 1, 0.0, 1.0), (7, 2, 1.0, 1.0)], "positive number"),
        ([(7, 1, 1.0, 1.0), (7, 2, 1.0, float("nan"))], "positive number"),
    ],
)
def test_bars_a_move_cannot_be_read_off_are_refused(
    rows: list[tuple[int, int, float, float]], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        _moves(rows)


def test_the_columns_of_the_bars_are_one_length() -> None:
    two, one = np.array([1.0, 2.0]), np.array([1.0])
    with pytest.raises(ValueError, match="same length"):
        false_moves(np.array([7, 7]), np.array([1, 2]), one, two)
    with pytest.raises(ValueError, match="same length"):
        false_moves(np.array([7, 7]), np.array([1]), two, two)


# ------------------------------------------------------------------ where the bars end


def _ends(rows: list[tuple[int, int, float]], **settings: Any) -> list[tuple[int, int, float]]:
    """``rows``: (security, day, adjusted close). Each end: (security, last day, change)."""
    columns = [np.array(column) for column in zip(*rows, strict=True)]
    found = last_bars(*columns, **settings)
    return list(
        zip(found.security_id.tolist(), found.last_day.tolist(), found.change.tolist(), strict=True)
    )


def test_the_settings_are_a_fall_of_half_over_a_quarter_of_bars() -> None:
    assert (FALL, LAST_BARS, END_SLACK_DAYS) == (0.5, 63, 10)


def test_the_change_is_of_the_last_bar_against_the_one_so_many_bars_before() -> None:
    rows = [(7, 1, 400.0), (7, 2, 200.0), (7, 3, 100.0), (7, 5, 50.0)]
    # Two bars back from the last one is day 2's: 50 over 200.
    assert _ends(rows, back=2) == [(7, 5, -0.75)]
    assert _ends(rows, back=1) == [(7, 5, -0.5)]
    assert _ends(rows, back=3) == [(7, 5, -0.875)]


def test_a_security_with_fewer_bars_is_read_from_its_first() -> None:
    rows = [(7, 1, 400.0), (7, 2, 100.0)]
    assert _ends(rows, back=63) == [(7, 2, -0.75)]
    assert _ends([(7, 4, 400.0)], back=63) == [(7, 4, 0.0)]


def test_each_securitys_end_is_its_own() -> None:
    rows = [(7, 1, 100.0), (7, 2, 50.0), (9, 1, 10.0), (9, 3, 20.0), (9, 4, 40.0), (8, 6, 5.0)]
    # Security 9 looks two bars back to its own first bar, never into security 7's.
    assert _ends(rows, back=2) == [(7, 2, -0.5), (9, 4, 3.0), (8, 6, 0.0)]


def test_no_bar_is_no_end() -> None:
    nothing = np.zeros(0)
    found = last_bars(nothing, nothing, nothing)
    assert (len(found.security_id), len(found.last_day), len(found.change)) == (0, 0, 0)


@pytest.mark.parametrize(
    ("rows", "settings", "said"),
    [
        ([(7, 2, 1.0), (7, 1, 1.0)], {}, "day order"),
        ([(7, 1, 1.0), (8, 1, 1.0), (7, 2, 1.0)], {}, "not together"),
        ([(7, 1, 1.0), (7, 2, -1.0)], {}, "positive number"),
        ([(7, 1, 1.0), (7, 2, float("inf"))], {}, "positive number"),
        ([(7, 1, 1.0)], {"back": 0}, "one or more"),
    ],
)
def test_bars_an_end_cannot_be_read_off_are_refused(
    rows: list[tuple[int, int, float]], settings: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        _ends(rows, **settings)


def test_the_securities_and_the_closes_of_an_end_are_one_length() -> None:
    with pytest.raises(ValueError, match="same length"):
        last_bars(np.array([7, 7]), np.array([1, 2]), np.array([1.0]))
    with pytest.raises(ValueError, match="same length"):
        last_bars(np.array([7, 7]), np.array([1]), np.array([1.0, 2.0]))


# ------------------------------------------------------------------ the ends written off

# Rank days 100, 130, 160, 190; the window's last session is day 400.
RANK_DAYS = np.array([100, 130, 160, 190])
WINDOW_LAST = 400


def _end(security: int, last_day: int, change: float) -> LastBars:
    return LastBars(
        security_id=np.array([security]),
        last_day=np.array([last_day]),
        change=np.array([change]),
    )


def _off(
    last_day: int,
    change: float,
    spells: list[tuple[int, int | None]],
    **settings: Any,
) -> dict[int, int]:
    settings.setdefault("window_last", WINDOW_LAST)
    return written_off(_end(7, last_day, change), {7: spells}, RANK_DAYS, **settings)


def test_a_member_whose_bars_end_after_a_fall_of_half_is_written_off() -> None:
    assert _off(170, -0.8, [(100, None)]) == {7: 170}


@pytest.mark.parametrize(("change", "expected"), [(-0.5, True), (-0.49, False), (-1.0, True)])
def test_a_fall_of_half_or_more_is_written_off_and_a_smaller_one_is_not(
    change: float, expected: bool
) -> None:
    assert (_off(170, change, [(100, None)]) == {7: 170}) is expected


def test_the_fall_asked_for_is_the_one_given() -> None:
    assert _off(170, -0.25, [(100, None)], fall=0.25) == {7: 170}
    assert _off(170, -0.25, [(100, None)], fall=0.26) == {}


@pytest.mark.parametrize("change", [0.0, 0.5, 0.8, 3.0])
def test_bars_that_end_after_a_rise_are_never_written_off(change: float) -> None:
    # A company bought above its price ends its bars after a rise, often of half or
    # more: its holder keeps the last close.
    assert _off(170, change, [(100, None)]) == {}


@pytest.mark.parametrize(("last_day", "expected"), [(389, True), (390, False), (400, False)])
def test_bars_end_inside_the_window_when_they_stop_more_than_the_slack_before_its_end(
    last_day: int, expected: bool
) -> None:
    assert (_off(last_day, -0.8, [(100, None)]) == {7: last_day}) is expected


def test_the_slack_asked_for_is_the_one_given() -> None:
    assert _off(395, -0.8, [(100, None)], end_slack_days=4) == {7: 395}
    assert _off(396, -0.8, [(100, None)], end_slack_days=4) == {}


@pytest.mark.parametrize(
    ("spells", "expected"),
    [
        # The last bar is on day 170: its last rank day is 160, the one before is 130.
        ([(160, None)], True),  # a member on the last rank day only
        ([(130, 160)], True),  # on the one before only: in force when the month was entered
        ([(100, 130)], False),  # left two rank days before the end
        ([(190, None)], False),  # came in after the bars ended
        ([(100, 130), (160, 190)], True),  # a second spell reaches the end
        ([], False),  # never a member
    ],
)
def test_only_a_member_on_the_last_rank_day_of_its_bars_or_the_one_before_is_written_off(
    spells: list[tuple[int, int | None]], expected: bool
) -> None:
    assert (_off(170, -0.8, spells) == {7: 170}) is expected


def test_a_last_bar_on_a_rank_day_is_asked_on_that_day() -> None:
    # The last bar is on rank day 160 itself: 160 and 130 are asked, 100 is not.
    assert _off(160, -0.8, [(160, None)]) == {7: 160}
    assert _off(160, -0.8, [(130, 160)]) == {7: 160}
    assert _off(160, -0.8, [(100, 130)]) == {}


def test_bars_that_end_before_the_second_rank_day_are_asked_on_the_first_alone() -> None:
    assert _off(110, -0.8, [(100, None)]) == {7: 110}
    # Before every rank day: there is no rank day to have been a member on.
    assert _off(90, -0.8, [(100, None)]) == {}


def test_each_end_is_read_on_its_own() -> None:
    ends = LastBars(
        security_id=np.array([7, 8, 9]),
        last_day=np.array([170, 170, 140]),
        change=np.array([-0.8, -0.1, -0.9]),
    )
    spells: dict[int, list[tuple[int, int | None]]] = {
        7: [(100, None)],
        8: [(100, None)],
        9: [(130, None)],
    }
    found = written_off(ends, spells, RANK_DAYS, window_last=WINDOW_LAST)
    assert found == {7: 170, 9: 140}


@pytest.mark.parametrize(
    ("settings", "said"),
    [
        ({"fall": 0.0}, "more than nothing"),
        ({"fall": 1.5}, "at most all"),
        ({"end_slack_days": -1}, "not negative"),
    ],
)
def test_settings_that_are_no_rule_are_refused(settings: dict[str, Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        _off(170, -0.8, [(100, None)], **settings)


def test_rank_days_that_do_not_rise_are_refused() -> None:
    with pytest.raises(ValueError, match="not rising"):
        written_off(
            _end(7, 170, -0.8), {7: [(100, None)]}, np.array([130, 100]), window_last=WINDOW_LAST
        )


def test_the_whole_of_the_price_is_a_fall_that_can_be_asked_for() -> None:
    assert _off(170, -1.0, [(100, None)], fall=1.0) == {7: 170}
    assert _off(170, -0.99, [(100, None)], fall=1.0) == {}
