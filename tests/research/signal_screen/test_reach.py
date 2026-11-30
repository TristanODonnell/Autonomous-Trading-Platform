"""What a screen could see: the arithmetic on luck's draws, and the pieces of the
planted check. The whole of it on a daily history is in
``tests/application/services/test_history_screen_service.py``."""

from __future__ import annotations

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.reach import (
    FOUND_SHARE,
    Reach,
    a_year,
    allowed_draws,
    drift_after,
    found_share,
    moved_to_other_names,
    placebos_a_row,
    reach_of,
)
from autonomous_trading_platform.research.signal_screen.statistics import (
    benjamini_hochberg,
    p_value_of,
    screen_cell,
)

Q = 0.10


def test_how_many_draws_may_reach_an_edge_that_still_passes_alone():
    # 10,000 draws among 416 cells: p must be at most 0.1 / 416 = 0.00024, and
    # (1 + 1) / 10,001 is the largest that is. Among 20: (1 + 49) / 10,001.
    assert allowed_draws(draws=10_000, cells=416, q=Q) == 1
    assert allowed_draws(draws=10_000, cells=20, q=Q) == 49
    assert allowed_draws(draws=10_000, cells=1, q=Q) == 999
    # Too few draws for the control: the smallest p-value, 1 / 2,001, is over 0.1 / 416.
    assert allowed_draws(draws=2_000, cells=416, q=Q) == -1
    for draws, cells, q in ((0, 5, Q), (100, 0, Q), (100, 5, 0.0), (100, 5, 1.0)):
        with pytest.raises(ValueError):
            allowed_draws(draws=draws, cells=cells, q=q)


@pytest.mark.parametrize("cells", [1, 3, 7, 20, 64, 416])
@pytest.mark.parametrize("draws", [255, 1_000, 10_000])
def test_the_allowed_draws_are_exactly_what_the_control_passes(draws, cells):
    """The control itself is asked: one cell with ``reached`` draws at or above its
    edge, among cells that show nothing."""
    allowed = allowed_draws(draws=draws, cells=cells, q=Q)

    def passes(reached: int) -> bool:
        p = (1 + reached) / (1 + draws)
        return benjamini_hochberg([p] + [1.0] * (cells - 1), q=Q)[0]

    if allowed >= 0:
        assert passes(allowed)
    assert not passes(allowed + 1)


def test_the_reach_is_read_from_the_draws():
    rng = np.random.default_rng(4)
    luck = rng.permutation(np.arange(1, 10_001) / 1e6)  # 1 to 10,000, in millionths
    reach = reach_of(luck, cells=20, q=Q)
    # 49 draws may reach the edge: it has to clear the 50th largest, 9,951.
    assert reach.passes_alone == pytest.approx(9_951e-6)
    assert reach.found_4_in_5 == pytest.approx(9_951e-6 - np.percentile(luck, 20))
    assert reach.luck_sd == pytest.approx(luck.std())
    # Fewer cells, a lower threshold; more, a higher one.
    assert reach_of(luck, cells=5, q=Q).passes_alone < reach.passes_alone
    assert reach_of(luck, cells=416, q=Q).passes_alone == pytest.approx(9_999e-6)
    # Too few draws to pass among so many cells, whatever the edge.
    assert reach_of(luck[:2_000], cells=416, q=Q) == Reach(None, None, luck[:2_000].std())


def test_an_edge_of_the_size_reported_is_found_four_times_in_five():
    luck = np.random.default_rng(8).normal(0, 0.001, 10_000)
    reach = reach_of(luck, cells=40, q=Q)
    share = found_share(luck, threshold=reach.passes_alone, edge=reach.found_4_in_5)
    assert share == pytest.approx(FOUND_SHARE, abs=0.001)
    # An edge of exactly the threshold is a coin toss, and no edge is nearly never found.
    assert found_share(luck, threshold=reach.passes_alone, edge=reach.passes_alone) == (
        pytest.approx(0.5, abs=0.02)
    )
    assert found_share(luck, threshold=reach.passes_alone, edge=0.0) < 0.01


def _case(rng, planted: float):
    """Twelve names, 300 sessions of noise, a condition holding a fifth of the time,
    and ``planted`` added to every return after it."""
    condition = (rng.random((300, 12)) < 0.2).astype(float)
    returns = rng.normal(0.0, 0.01, (300, 12)) + planted * condition
    return condition, returns


@pytest.mark.parametrize("cells", [1, 6, 40])
def test_the_run_holds_a_cell_to_exactly_the_edge_its_reach_gave(cells):
    """The engine's own p-value passes alone when, and only when, the edge is above
    the number read from the draws: on noise and on planted edges of every size."""
    rng = np.random.default_rng(31)
    sides = set()
    for planted in np.linspace(0.0, 0.004, 41):
        condition, returns = _case(rng, planted)
        result = screen_cell(
            condition, returns, direction=1, apart=5, flips=2_000, seed=7, keep_luck=True
        )
        reach = reach_of(result.luck, cells=cells, q=Q)
        passes = benjamini_hochberg([result.p_value] + [1.0] * (cells - 1), q=Q)[0]
        assert passes == (result.edge > reach.passes_alone)
        sides.add(passes)
    assert sides == {True, False}  # both were met


def test_the_draws_are_handed_back_only_when_asked_for():
    condition, returns = _case(np.random.default_rng(2), 0.001)
    plain = screen_cell(condition, returns, direction=1, apart=5, flips=500, seed=7)
    kept = screen_cell(condition, returns, direction=1, apart=5, flips=500, seed=7, keep_luck=True)
    assert plain.luck is None and len(kept.luck) == kept.flips == 500
    # Everything else is the same cell, and its numbers are the draws'.
    assert (plain.edge, plain.p_value, plain.luck_high) == (kept.edge, kept.p_value, kept.luck_high)
    assert kept.p_value == p_value_of(kept.luck, kept.edge)
    assert kept.luck_top == kept.luck.max()
    assert kept.luck_high == pytest.approx(np.percentile(kept.luck, 97.5))


def test_an_edge_a_holding_is_an_edge_a_year():
    assert a_year(0.0002, 1) == pytest.approx(0.0504)  # 2 bp a session: 5.04%
    assert a_year(0.0042, 21) == pytest.approx(0.0504)  # the same bar, held 21 sessions
    assert a_year(0.0002, 0) == pytest.approx(0.0504)  # within the session counts as one


def test_a_placebo_keeps_the_days_and_moves_every_names_firings_to_another():
    rng = np.random.default_rng(6)
    condition = (rng.random((50, 1, 9)) < 0.3).astype(float)
    condition[rng.random(condition.shape) < 0.1] = np.nan
    condition[:, :, 4] = 1.0  # one name unlike any other: where it went can be seen
    placebo = moved_to_other_names(condition, np.random.default_rng(11))
    assert placebo.shape == condition.shape
    # The names are the same columns in another order, and none is where it was.
    source = [
        next(
            j
            for j in range(9)
            if np.array_equal(placebo[..., i], condition[..., j], equal_nan=True)
        )
        for i in range(9)
    ]
    assert sorted(source) == list(range(9))
    assert all(i != j for i, j in enumerate(source))
    # So every session has as many firings as it had.
    assert np.array_equal(np.nansum(placebo, axis=2), np.nansum(condition, axis=2))
    # Another draw, another order; the same draw, the same.
    again = moved_to_other_names(condition, np.random.default_rng(11))
    assert np.array_equal(again, placebo, equal_nan=True)
    with pytest.raises(ValueError, match="two names"):
        moved_to_other_names(condition[..., :1], rng)


def test_up_to_one_placebo_a_row_is_drawn_as_it_always_was():
    """A reach with no more placebos than rows (library v2's, 16 of 52) draws the rows
    it drew before a row could have several, and leaves the draws after it where they
    were: its saved result can be made again."""
    for plants, rows in ((0, 5), (1, 1), (4, 4), (16, 52)):
        rng, before = np.random.default_rng(3), np.random.default_rng(3)
        each = placebos_a_row(plants, rows, rng)
        chosen = sorted(before.choice(rows, size=min(plants, rows), replace=False).tolist())
        assert np.flatnonzero(each).tolist() == chosen and set(each.tolist()) <= {0, 1}
        assert rng.random() == before.random()


def test_more_placebos_than_rows_are_spread_evenly_over_the_rows():
    rng = np.random.default_rng(3)
    assert placebos_a_row(20, 1, rng).tolist() == [20]
    assert placebos_a_row(12, 4, rng).tolist() == [3, 3, 3, 3]
    uneven = placebos_a_row(14, 4, rng)
    assert uneven.sum() == 14 and sorted(uneven.tolist()) == [3, 3, 4, 4]
    with pytest.raises(ValueError, match="plants cannot be negative"):
        placebos_a_row(-1, 4, rng)


def test_a_drift_after_a_firing_is_spread_over_the_sessions_it_is_held():
    fired = np.zeros((12, 2))
    fired[2, 0] = 1  # one firing
    fired[5, 1] = fired[6, 1] = 1  # two that overlap
    step, held = drift_after(fired, 3)
    # Held over the firing's session and the two after it: a third each.
    assert np.allclose(step[:, 0], [0, 0, 1 / 3, 1 / 3, 1 / 3, 0, 0, 0, 0, 0, 0, 0])
    # Overlapping holdings add up.
    assert np.allclose(step[:, 1], [0, 0, 0, 0, 0, 1 / 3, 2 / 3, 2 / 3, 1 / 3, 0, 0, 0])
    # The return held three sessions from a firing holds the whole drift of 1, and the
    # second of two overlapping ones more: the tail of the first is in it.
    assert held[2, 0] == pytest.approx(1.0)
    assert held[5, 1] == pytest.approx(5 / 3) and held[6, 1] == pytest.approx(5 / 3)
    # A held return and the one-session returns tell the same story everywhere.
    for session in range(12):
        assert np.allclose(held[session], step[session : session + 3].sum(axis=0))


def test_a_drift_held_one_session_or_within_it_is_the_firings_themselves():
    fired = (np.random.default_rng(3).random((20, 4)) < 0.3).astype(float)
    for hold in (0, 1):
        step, held = drift_after(fired, hold)
        assert np.array_equal(step, fired) and np.array_equal(held, fired)
