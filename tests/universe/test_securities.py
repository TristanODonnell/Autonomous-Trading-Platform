"""From a provider's answers to securities: the arithmetic. Small arrays made here:
nothing is read and nothing is asked."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from autonomous_trading_platform.universe.services.securities import (
    agreement,
    cut_stretches,
    fingerprints,
    group_pieces,
    month_anchors,
    traded_inside,
)

EPOCH = date(1970, 1, 1)


def _day(year: int, month: int, day: int) -> int:
    return (date(year, month, day) - EPOCH).days


def _volumes(*values: float) -> np.ndarray:
    return np.array(values, dtype="<f8")


def _bars(first: int, volumes: list[float], close: float = 5.0):
    days = np.arange(first, first + len(volumes), dtype=np.int32)
    closes = close + np.arange(len(volumes), dtype="<f8")
    return days, closes, np.array(volumes, dtype="<f8")


# --------------------------------------------------------------------- the cut


def _cut(volumes: np.ndarray, run: int, hole: int = 30, days: list[int] | None = None):
    """The cut of bars on days one after another, unless ``days`` says which."""
    on = np.arange(len(volumes)) if days is None else np.array(days)
    return cut_stretches(on.astype(np.int32), volumes, run, hole)


def test_an_answer_is_cut_where_enough_bars_running_have_no_volume():
    volumes = _volumes(1, 0, 0, 1, 0, 0, 0, 1, 0)
    # The run of three is a cut; the run of two stays inside its piece; the last bar,
    # with no volume, is not part of a piece.
    assert _cut(volumes, 3) == [(0, 4), (7, 8)]
    # No run is long enough: one piece, ended on its last traded bar.
    assert _cut(volumes, 4) == [(0, 8)]
    # Every run is a cut.
    assert _cut(volumes, 1) == [(0, 1), (3, 4), (7, 8)]


def test_a_piece_begins_and_ends_on_a_traded_bar():
    assert _cut(_volumes(0, 0, 1, 1, 0, 0), 2) == [(2, 4)]
    assert _cut(_volumes(0, 1, 0), 5) == [(1, 2)]


def test_an_answer_with_no_traded_bar_has_no_piece():
    assert _cut(_volumes(0, 0, 0), 2) == []
    assert _cut(_volumes(), 2) == []
    assert _cut(_volumes(1, 1), 2) == [(0, 2)]
    with pytest.raises(ValueError, match="run must be at least 1"):
        _cut(_volumes(1), 0)
    with pytest.raises(ValueError, match="hole must be at least 1"):
        _cut(_volumes(1), 1, hole=0)
    with pytest.raises(ValueError, match="one a bar"):
        cut_stretches(np.array([1, 2], dtype=np.int32), _volumes(1), 1, 30)


def test_an_answer_is_cut_where_enough_days_running_hold_no_bar():
    volumes = _volumes(1, 1, 1, 1, 1)
    # Days 3 to 12 hold no bar: ten days. A hole of ten is a cut, a hole of eleven not.
    days = [1, 2, 13, 14, 15]
    assert _cut(volumes, 3, hole=10, days=days) == [(0, 2), (2, 5)]
    assert _cut(volumes, 3, hole=11, days=days) == [(0, 5)]
    # A weekend is no hole.
    assert _cut(volumes, 3, hole=3, days=[1, 2, 5, 6, 7]) == [(0, 5)]


def test_a_hole_and_a_run_cut_the_same_answer_and_a_piece_still_ends_on_a_traded_bar():
    #          day: 1  2  3  4  5  | hole |  40 41 42 43 44 45 46
    volumes = _volumes(1, 0, 0, 0, 1, 0, 1, 0, 0, 0, 1, 0)
    days = [1, 2, 3, 4, 5, 6, 40, 41, 42, 43, 44, 45]
    # The run of three cuts 1 from 5; the hole cuts after day 6, whose bar has no
    # volume and so ends no piece; the second run cuts 40 from 44.
    assert _cut(volumes, 3, hole=30, days=days) == [(0, 1), (4, 5), (6, 7), (10, 11)]


def test_a_hole_inside_a_run_of_bars_with_no_volume_cuts_once():
    volumes = _volumes(1, 0, 0, 0, 0, 1, 1)
    days = [1, 2, 3, 50, 51, 52, 53]
    assert _cut(volumes, 3, hole=30, days=days) == [(0, 1), (5, 7)]
    # The run is too short to cut by itself: the hole inside it still does.
    assert _cut(volumes, 5, hole=30, days=days) == [(0, 1), (5, 7)]


def test_traded_bars_are_counted_inside_a_window_of_days_both_ends_included():
    days, _, volumes = _bars(100, [1, 0, 1, 1, 0, 1])
    assert traded_inside(days, volumes, 100, 105) == 4
    assert traded_inside(days, volumes, 102, 103) == 2
    assert traded_inside(days, volumes, 101, 101) == 0
    assert traded_inside(days, volumes, 200, 300) == 0


# --------------------------------------------------------------------- a bar as a number


def test_two_bars_have_one_number_only_when_day_close_and_volume_are_the_same():
    days, closes, volumes = _bars(_day(2020, 1, 2), [10, 20, 30])
    prints = fingerprints(days, closes, volumes)
    assert prints.dtype == np.uint64 and len(set(prints.tolist())) == 3
    assert fingerprints(days, closes, volumes).tolist() == prints.tolist()
    for changed in (
        fingerprints(days + 1, closes, volumes),
        fingerprints(days, closes + 0.01, volumes),
        fingerprints(days, closes, volumes + 1),
    ):
        assert not set(changed.tolist()) & set(prints.tolist())
    # A close and a volume changed for each other are another bar.
    assert fingerprints(days[:1], volumes[:1], closes[:1]).tolist() != prints[:1].tolist()
    assert fingerprints(days[:0], closes[:0], volumes[:0]).tolist() == []


def test_a_months_anchor_is_its_first_traded_bar():
    first = _day(2020, 1, 30)
    days, closes, volumes = _bars(first, [0, 3, 4, 5, 6])  # Jan 30, 31; Feb 1, 2, 3
    prints = fingerprints(days, closes, volumes)
    # January's first traded bar is the 31st; February's the 1st.
    assert month_anchors(days, volumes, prints).tolist() == [prints[1], prints[2]]
    assert month_anchors(days[:1], volumes[:1], prints[:1]).tolist() == []


def test_agreement_counts_the_days_both_have_and_the_bars_that_are_the_same():
    days, closes, volumes = _bars(100, [1, 1, 1, 1])
    a = (days[:3], fingerprints(days[:3], closes[:3], volumes[:3]))
    other_close = closes.copy()
    other_close[2] += 1
    b = (days[1:], fingerprints(days[1:], other_close[1:], volumes[1:]))
    # Both have days 101 and 102; they hold the same bar on 101 only.
    assert agreement(*a, *b) == (2, 1)
    assert agreement(*a, *a) == (3, 3)
    far = fingerprints(days + 50, closes, volumes)
    assert agreement(*a, days + 50, far) == (0, 0)


# --------------------------------------------------------------------- the making one


def _anchors(*values: int) -> np.ndarray:
    return np.array(values, dtype=np.uint64)


def test_pieces_that_share_an_anchor_and_are_the_same_are_one_group():
    asked: list[tuple[int, int]] = []

    def same(a: int, b: int) -> bool:
        asked.append((a, b))
        return True

    # 0 and 2 share two anchors; 1 shares none; 3 shares one with 2.
    groups, apart = group_pieces(
        [_anchors(10, 11, 12), _anchors(20), _anchors(11, 12, 13), _anchors(13)], same
    )
    assert groups == [0, 1, 0, 0] and apart == []
    # A pair is asked about once, however many anchors it shares.
    assert asked == [(0, 2), (2, 3)]


def test_pieces_that_share_an_anchor_and_are_not_the_same_stay_apart_and_are_listed():
    groups, apart = group_pieces([_anchors(10, 11), _anchors(11, 12)], lambda a, b: False)
    assert groups == [0, 1] and apart == [(0, 1)]


def test_a_group_is_named_by_its_lowest_piece_whatever_order_they_are_met_in():
    verdicts = {
        (0, 1): False,
        (0, 2): True,
        (1, 2): False,
        (0, 3): False,
        (1, 3): True,
        (2, 3): False,
    }

    def same(a: int, b: int) -> bool:
        return bool(verdicts[a, b])

    # One anchor is shared by all four: 0 and 2 are one security, 1 and 3 another.
    groups, apart = group_pieces([_anchors(7), _anchors(7), _anchors(7), _anchors(7)], same)
    assert groups == [0, 1, 0, 1] and apart == [(0, 1)]


def test_the_two_pieces_that_share_a_bar_are_compared_not_their_groups_names():
    asked: list[tuple[int, int]] = []

    def same(a: int, b: int) -> bool:
        asked.append((a, b))
        return True

    # 0 is short, 1 is long and holds 0's months, 2 holds only 1's later months: 2 is
    # compared with 1, which it shares a bar with, and not with 0, the group's name.
    groups, apart = group_pieces([_anchors(1, 2), _anchors(1, 2, 3, 4), _anchors(4)], same)
    assert groups == [0, 0, 0] and apart == []
    assert asked == [(0, 1), (1, 2)]


def test_the_groups_do_not_depend_on_the_order_the_pieces_come_in():
    held = [_anchors(1, 2), _anchors(2, 3), _anchors(3, 4), _anchors(9), _anchors(4, 9)]
    one = {frozenset(pair) for pair in ((0, 1), (1, 2), (3, 4))}

    def groups_of(order: list[int]) -> set[frozenset[int]]:
        def same(a: int, b: int) -> bool:
            return frozenset((order[a], order[b])) in one

        groups, _ = group_pieces([held[number] for number in order], same)
        found: dict[int, set[int]] = {}
        for place, group in enumerate(groups):
            found.setdefault(group, set()).add(order[place])
        return {frozenset(members) for members in found.values()}

    expected = {frozenset({0, 1, 2}), frozenset({3, 4})}
    for order in ([0, 1, 2, 3, 4], [4, 3, 2, 1, 0], [2, 4, 0, 3, 1]):
        assert groups_of(order) == expected


def test_no_piece_and_pieces_with_no_anchor():
    assert group_pieces([], lambda a, b: True) == ([], [])
    groups, apart = group_pieces([_anchors(), _anchors(5), _anchors()], lambda a, b: True)
    assert groups == [0, 1, 2] and apart == []
