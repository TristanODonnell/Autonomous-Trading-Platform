"""The gap between the names a dividend is predicted for and the other payers."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from autonomous_trading_platform.research.event_test.gap import (
    MIN_BASKET,
    Books,
    daily_gap,
    gap_luck,
    gap_reach,
    measure_gap,
    month_books,
    one_placebo,
    placebo_of,
    planted_check,
    traded_at_turns,
    why_not_held,
    written_off,
)
from autonomous_trading_platform.research.event_test.predicted_month import PredictedMonths
from autonomous_trading_platform.research.signal_screen.statistics import (
    FLIP_BLOCK_SESSIONS,
    MIN_FLIP_BLOCKS,
)
from tests.research.event_test.world import (
    A_CYCLE,
    CYCLE,
    FIRST_KNOWN,
    FOUND,
    MONTH,
    MONTHS,
    SESSIONS,
    SYMBOLS,
)
from tests.research.event_test.world import first_session as _first_session
from tests.research.event_test.world import made_up_returns as _returns

# --------------------------------------------------------------------- who is held


def test_each_known_month_holds_its_cycle_on_one_side_and_the_other_payers_on_the_other():
    books = month_books(FOUND, _returns())
    assert books.months == tuple(range(14, 40))
    assert set(books.on_names) == {A_CYCLE} and set(books.off_names) == {2 * A_CYCLE}
    for place in (14, 15, 16, 39):
        day = _first_session(place) + 3
        assert (books.on[day] == (place % 3 == CYCLE)).all()
        assert (books.off[day] == ((CYCLE >= 0) & (place % 3 != CYCLE))).all()
    # Nobody is held before the first known month, and a name that never pays never is.
    assert not books.on[: _first_session(14)].any() and not books.off[: _first_session(14)].any()
    assert not (books.on | books.off)[:, CYCLE < 0].any()
    assert not (books.on & books.off).any()
    held = books.on | books.off
    assert (np.isfinite(books.sensitivity) == held).all()


def test_a_holding_lasts_the_whole_month_whatever_happens_in_it():
    returns = _returns()
    first, stop = _first_session(20), _first_session(21)
    in_force = returns.in_force.copy()
    has_bar = returns.has_bar.copy()
    sensitivity = returns.sensitivity.copy()
    in_force[first:stop, 0] = False  # it leaves the index on the month's first session
    has_bar[first:stop, 1] = False  # it stops trading
    sensitivity[first - 1 : stop, 2] = np.nan  # its sensitivity is lost after the decision
    books = month_books(
        FOUND, replace(returns, in_force=in_force, has_bar=has_bar, sensitivity=sensitivity)
    )
    held = (books.on | books.off)[first:stop]
    assert held[:, :3].all()


def test_a_name_is_not_held_without_its_entry_or_its_sensitivity_at_the_decision():
    returns = _returns()
    first, stop = _first_session(20), _first_session(21)
    in_force = returns.in_force.copy()
    has_bar = returns.has_bar.copy()
    sensitivity = returns.sensitivity.copy()
    in_force[first - 1, 0] = False  # not counted on the entry's session
    has_bar[first - 1, 1] = False  # no bar to trade at
    sensitivity[first - 2, 2] = np.nan  # no sensitivity where the month is decided
    sensitivity[first - 2, 3] = 1.7
    books = month_books(
        FOUND, replace(returns, in_force=in_force, has_bar=has_bar, sensitivity=sensitivity)
    )
    held = books.on | books.off
    assert not held[first:stop, :3].any() and held[first:stop, 3:90].all()
    # The month before and the month after hold them as ever.
    assert held[first - 1, :3].all() and held[stop, :3].all()
    # The sensitivity a holding is entered with is the decision's, for the whole month.
    assert (books.sensitivity[first:stop, 3] == 1.7).all()
    assert books.sensitivity[first - 1, 3] == 1.0 and books.sensitivity[stop, 3] == 1.0


def test_months_laid_on_other_sessions_or_names_are_refused():
    with pytest.raises(ValueError, match="not laid on these sessions"):
        month_books(replace(FOUND, session_month=FOUND.session_month[:-1]), _returns())
    with pytest.raises(ValueError, match="not laid on these sessions"):
        month_books(replace(FOUND, predicted=FOUND.predicted[:, :-1]), _returns())


def test_returns_of_different_shapes_are_refused():
    returns = _returns()
    with pytest.raises(ValueError, match="in_force must be sessions x names"):
        replace(returns, in_force=returns.in_force[:, :-1])
    with pytest.raises(ValueError, match="one move a session"):
        replace(returns, market=returns.market[:-1])
    with pytest.raises(ValueError, match="sessions x names"):
        replace(returns, moves=returns.moves[0])


# --------------------------------------------------------------------- the gap of a day


def test_the_gap_is_the_mean_residual_of_one_side_less_the_others():
    returns = _returns(seed=3)
    slopes = np.random.default_rng(4).uniform(0.5, 1.5, returns.moves.shape)
    returns = replace(returns, sensitivity=slopes)
    books = month_books(FOUND, returns)
    gap = daily_gap(books, returns)
    day = _first_session(22) + 5
    decided = _first_session(22) - 2
    residual = returns.moves[day] - slopes[decided] * returns.market[day]
    on, off = CYCLE == 22 % 3, (CYCLE >= 0) & (CYCLE != 22 % 3)
    assert gap.on_mean[day] == pytest.approx(residual[on].mean())
    assert gap.off_mean[day] == pytest.approx(residual[off].mean())
    assert gap.gap[day] == pytest.approx(residual[on].mean() - residual[off].mean())
    assert (gap.on_names[day], gap.off_names[day]) == (A_CYCLE, 2 * A_CYCLE)
    assert gap.counted[day] and not gap.counted[: _first_session(14)].any()
    assert gap.counted.sum() == len(SESSIONS) - _first_session(14)


def test_a_name_with_no_move_that_day_is_left_out_of_its_baskets_mean():
    returns = _returns(seed=5)
    day = _first_session(22) + 5
    moves = returns.moves.copy()
    on = np.flatnonzero(CYCLE == 22 % 3)
    moves[day, on[0]] = np.nan
    gap = daily_gap(month_books(FOUND, returns), replace(returns, moves=moves))
    residual = moves[day] - returns.market[day]
    assert gap.on_names[day] == A_CYCLE - 1
    assert gap.on_mean[day] == pytest.approx(residual[on[1:]].mean())


def test_a_day_with_a_thin_basket_or_no_market_is_not_counted():
    returns = _returns()
    books = month_books(FOUND, returns)
    assert MIN_BASKET == 20
    assert not daily_gap(books, returns, min_basket=A_CYCLE + 1).counted.any()
    assert daily_gap(books, returns, min_basket=A_CYCLE).counted.any()
    day = _first_session(22) + 5
    market = returns.market.copy()
    market[day] = np.nan
    gap = daily_gap(books, replace(returns, market=market))
    assert not gap.counted[day] and gap.counted[day - 1] and gap.counted[day + 1]
    with pytest.raises(ValueError, match="at least one name"):
        daily_gap(books, returns, min_basket=0)


def test_a_planted_drift_lifts_the_gap_by_exactly_itself():
    returns = _returns(seed=6)
    books = month_books(FOUND, returns)
    plain, planted = daily_gap(books, returns), daily_gap(books, returns, plant=0.0004)
    counted = plain.counted
    assert (planted.counted == counted).all()
    assert planted.gap[counted] - plain.gap[counted] == pytest.approx(0.0004)
    assert planted.off_mean[counted] == pytest.approx(plain.off_mean[counted])


def test_a_failures_first_session_after_its_last_loses_everything():
    moves = np.full((6, 3), 0.01)
    out = written_off(moves, [None, 2, 5])
    assert out[3, 1] == -1.0 and (out[:, 0] == 0.01).all()
    assert (np.delete(out[:, 1], 3) == 0.01).all()
    # A failure on the last session has no session after it to lose on.
    assert (out[:, 2] == 0.01).all() and (moves == 0.01).all()
    with pytest.raises(ValueError, match="one last session a name"):
        written_off(moves, [None, 2])


def test_a_name_that_always_does_well_cancels_over_its_turns_on_both_sides():
    """Every payer sits on both sides in turn. What a name earns whatever the month is
    not in the gap."""
    returns = _returns(noise=0.0)
    lucky = np.zeros(len(SYMBOLS))
    lucky[CYCLE == 0] = 0.002  # the whole first cycle earns 20 bp a session, always
    lucky[5] += 0.01
    moves = returns.moves + lucky
    returns = replace(returns, moves=moves, market=np.nanmean(moves, axis=1))
    gap = daily_gap(month_books(FOUND, returns), returns).gap
    # Whole turns of three months only: 24 of the 26 known months.
    whole = (MONTH >= 14) & (MONTH < 38)
    sizes = np.array([(place == MONTH).sum() for place in range(14, 38)])
    by_month = np.array([gap[place == MONTH].mean() for place in range(14, 38)])
    assert abs(by_month.reshape(8, 3).mean()) < 1e-12
    # A month longer than its neighbours leaves a little: far under what was added.
    assert abs(gap[whole].mean()) < 0.002 * 0.05 and sizes.min() != sizes.max()


# --------------------------------------------------------------------- the edge and its luck


def test_the_edge_is_the_mean_gap_and_a_drift_in_the_dividend_month_is_found():
    returns = _returns(seed=7, drift=0.0005)
    gap = daily_gap(month_books(FOUND, returns), returns).gap
    measure = measure_gap(gap, flips=4000, seed=1)
    assert measure.tested and measure.edge == pytest.approx(float(np.nanmean(gap)))
    assert measure.sessions == int(np.isfinite(gap).sum())
    assert measure.blocks == -(-measure.sessions // FLIP_BLOCK_SESSIONS)
    assert measure.flips == 4000 and measure.luck is not None and len(measure.luck) == 4000
    # 5 bp a session on a third of the payers against the rest: the gap is the drift.
    assert measure.edge == pytest.approx(0.0005, abs=0.0002)
    assert measure.p_value is not None and measure.p_value < 0.01


def test_with_nothing_there_the_p_value_is_as_often_low_as_luck_makes_it():
    low = 0
    worlds = 60
    for seed in range(worlds):
        returns = _returns(seed=100 + seed)
        measure = measure_gap(
            daily_gap(month_books(FOUND, returns), returns).gap, flips=1000, seed=1
        )
        assert measure.p_value is not None
        low += measure.p_value <= 0.10
    # About 6 of 60. Twelve or more would be luck called an edge.
    assert 1 <= low <= 11


def test_luck_is_as_wide_as_the_sizes_of_the_weeks_say_whatever_their_signs():
    returns = _returns(seed=8)
    gap = daily_gap(month_books(FOUND, returns), returns).gap
    values = gap[np.isfinite(gap)]
    parts = np.add.reduceat(values, np.arange(0, len(values), FLIP_BLOCK_SESSIONS))
    expected = float(np.sqrt((parts**2).sum()) / len(values))
    measure = measure_gap(gap, flips=10_000, seed=1)
    assert measure.luck is not None
    assert float(measure.luck.std()) == pytest.approx(expected, rel=0.03)
    # Every week's gap turned the same way: an edge far from luck, and luck no wider.
    one_way = np.where(np.isfinite(gap), np.abs(gap), np.nan)
    turned = measure_gap(one_way, flips=10_000, seed=1)
    assert turned.luck is not None and turned.edge is not None
    assert turned.edge > 3 * float(turned.luck.std())


def test_too_few_weeks_are_not_tested():
    gap = np.full(len(SESSIONS), np.nan)
    gap[: FLIP_BLOCK_SESSIONS * (MIN_FLIP_BLOCKS - 1)] = 0.001
    short = measure_gap(gap, flips=100, seed=1)
    assert not short.tested and short.edge is None and short.luck is None
    assert short.reason is not None and "fewer than 8 blocks" in short.reason
    assert gap_reach(short, cells=1, q=0.10) is None
    gap[: FLIP_BLOCK_SESSIONS * MIN_FLIP_BLOCKS] = 0.001
    assert measure_gap(gap, flips=100, seed=1).tested
    empty = measure_gap(np.full(10, np.nan), flips=100, seed=1)
    assert not empty.tested and empty.sessions == 0


def test_what_a_run_could_see_is_read_from_luck_alone():
    returns = _returns(seed=9)
    measure = measure_gap(daily_gap(month_books(FOUND, returns), returns).gap, flips=4000, seed=1)
    reach = gap_reach(measure, cells=1, q=0.10)
    assert reach is not None and measure.luck is not None
    assert reach.passes_alone is not None and reach.found_4_in_5 is not None
    # One cell at 10%: an edge has to clear all but a tenth of luck's draws.
    assert float((measure.luck >= reach.passes_alone).mean()) == pytest.approx(0.10, abs=0.002)
    assert reach.found_4_in_5 > reach.passes_alone > 0
    # More cells, a higher bar.
    four = gap_reach(measure, cells=4, q=0.10)
    assert four is not None and four.passes_alone is not None
    assert four.passes_alone > reach.passes_alone


# --------------------------------------------------------------------- the placebo


def test_a_placebo_hands_every_payers_months_to_another_payer():
    rng = np.random.default_rng(3)
    placebo = placebo_of(FOUND, rng)
    payers = CYCLE >= 0
    # The months of the first cycle are still somebody's, as many times as before.
    assert sorted(map(bytes, placebo.predicted[:, payers].T)) == sorted(
        map(bytes, FOUND.predicted[:, payers].T)
    )
    assert (placebo.predicted[:, ~payers] == FOUND.predicted[:, ~payers]).all()
    assert (placebo.payer == FOUND.payer).all() and (placebo.known == FOUND.known).all()
    # About two names in three are on another cycle now.
    moved = (placebo.predicted[:, payers] != FOUND.predicted[:, payers]).any(axis=0)
    assert 0.45 < moved.mean() < 0.85
    another = placebo_of(FOUND, rng)
    assert (another.predicted != placebo.predicted).any()


def test_a_placebo_needs_two_payers():
    one = PredictedMonths(
        months=FOUND.months,
        session_month=FOUND.session_month,
        paid=FOUND.paid[:, :1],
        predicted=FOUND.predicted[:, :1],
        payer=FOUND.payer[:, :1],
        known=FOUND.known,
    )
    with pytest.raises(ValueError, match="at least two payers"):
        placebo_of(one, np.random.default_rng(0))


def test_a_placebo_shows_luck_even_where_the_dividend_month_pays():
    """Both placebo baskets hold the same share of names truly in their month, so a
    real drift is on both sides of the placebo's gap."""
    returns = _returns(seed=10, drift=0.0005)
    real = measure_gap(daily_gap(month_books(FOUND, returns), returns).gap, flips=2000, seed=1)
    assert real.edge is not None and real.luck is not None
    rng = np.random.default_rng(11)
    edges = []
    for _ in range(30):
        books = month_books(placebo_of(FOUND, rng), returns)
        measure = measure_gap(daily_gap(books, returns).gap, flips=2000, seed=1)
        assert measure.edge is not None
        edges.append(measure.edge)
    assert abs(float(np.mean(edges))) < 0.25 * real.edge
    assert max(edges) < real.edge


def test_a_drift_planted_on_placebos_is_found_as_often_as_the_reach_says():
    check = planted_check(
        FOUND, _returns(seed=12), placebos=40, flips=1000, seed=5, cells=1, q=0.10
    )
    assert (check.placebos, check.tested) == (40, 40)
    by = {planted.multiple: planted for planted in check.planted}
    assert sorted(by) == [0.5, 1.0, 1.5]
    # Four times in five, by what the reach is: 32 of 40 expected at its own size.
    assert by[1.0].expected == pytest.approx(32.0, abs=0.5)
    assert by[0.5].expected < by[1.0].expected < by[1.5].expected
    for planted in check.planted:
        assert abs(planted.found - planted.expected) <= 8, planted
    assert by[0.5].found <= by[1.0].found <= by[1.5].found
    # With nothing planted, about a tenth pass: the control at 10% on one cell.
    assert check.expected_unplanted == pytest.approx(4.0, abs=0.2)
    assert check.passing_unplanted <= 9


def test_the_same_seed_draws_the_same_placebos():
    returns = _returns(seed=13)
    kwargs = {"placebos": 6, "flips": 500, "cells": 1, "q": 0.10}
    first = planted_check(FOUND, returns, seed=5, **kwargs)
    assert first == planted_check(FOUND, returns, seed=5, **kwargs)
    assert planted_check(FOUND, returns, seed=5, placebos=0, flips=500, cells=1, q=0.10).tested == 0
    with pytest.raises(ValueError, match="not negative"):
        planted_check(FOUND, returns, seed=5, placebos=-1, flips=500, cells=1, q=0.10)


def test_the_first_session_of_the_history_is_never_a_held_day():
    assert date(2016, 1, 4) == SESSIONS[0]
    books = month_books(FOUND, _returns())
    assert not (books.on | books.off)[0].any()


# --------------------------------------------------------------------- read before a result


def test_luck_alone_works_out_no_edge_and_no_p_value():
    """What a run could see is read before its result: from luck, with no edge worked
    out to be read by mistake."""
    returns = _returns(seed=14, drift=0.0005)
    gap = daily_gap(month_books(FOUND, returns), returns).gap
    blind, full = gap_luck(gap, flips=2000, seed=1), measure_gap(gap, flips=2000, seed=1)
    assert blind.tested and blind.edge is None and blind.p_value is None
    assert full.edge is not None and full.p_value is not None
    assert blind.luck is not None and full.luck is not None
    assert (blind.luck == full.luck).all()
    assert (blind.sessions, blind.blocks, blind.flips) == (full.sessions, full.blocks, full.flips)
    assert gap_reach(blind, cells=1, q=0.10) == gap_reach(full, cells=1, q=0.10)


def test_what_kept_a_payer_out_is_counted_month_by_month():
    returns = _returns()
    members = np.ones_like(returns.in_force)
    months, payers = MONTHS - FIRST_KNOWN, 3 * A_CYCLE
    whole = why_not_held(FOUND, returns, members)
    assert whole == {
        "payers": months * payers,
        "left_out": 0,
        "no_bar_at_entry": 0,
        "no_sensitivity": 0,
        "held": months * payers,
    }

    first = _first_session(20)
    in_force = returns.in_force.copy()
    has_bar = returns.has_bar.copy()
    sensitivity = returns.sensitivity.copy()
    in_force[first - 1, 0] = False  # left out on the entry's session
    has_bar[first - 1, 1] = False  # no bar to trade at
    sensitivity[first - 2, 2] = np.nan  # no sensitivity where the month is decided
    members[first - 1, 3] = in_force[first - 1, 3] = False  # not an index member
    changed = replace(returns, in_force=in_force, has_bar=has_bar, sensitivity=sensitivity)
    counts = why_not_held(FOUND, changed, members)
    assert counts == {
        "payers": months * payers - 1,
        "left_out": 1,
        "no_bar_at_entry": 1,
        "no_sensitivity": 1,
        "held": months * payers - 4,
    }
    books = month_books(FOUND, changed)
    assert counts["held"] == sum(books.on_names) + sum(books.off_names)
    assert len(SYMBOLS) == members.shape[1]
    with pytest.raises(ValueError, match="members must be sessions x names"):
        why_not_held(FOUND, changed, members[:, :-1])


# --------------------------------------------------------------------- what trading costs


def test_the_part_of_a_basket_traded_at_a_turn_is_how_far_its_weights_move():
    books = month_books(FOUND, _returns())
    predicted, others = traded_at_turns(books, FOUND.session_month)
    # 26 held months, 25 turns. The predicted cycle is replaced whole each month; of
    # the two other cycles one stays.
    assert len(predicted) == len(others) == MONTHS - FIRST_KNOWN - 1
    assert predicted == pytest.approx(2.0) and others == pytest.approx(1.0)


def test_a_turn_is_two_held_months_next_to_each_other_with_both_baskets_filled():
    # Four names; the months 0, 1 and 3 are held, two sessions each, and month 2 is not.
    session_month = np.array([0, 0, 1, 1, 2, 2, 3, 3])
    on = np.zeros((8, 4), dtype=bool)
    off = np.zeros((8, 4), dtype=bool)
    on[0:2, [0, 1]] = True  # month 0: the first two predicted, the last two not
    off[0:2, [2, 3]] = True
    on[2:4, [1, 2, 3]] = True  # month 1: three predicted, and no other payer
    on[6:8, [0]] = True  # month 3
    off[6:8, [1]] = True
    books = Books(
        on=on,
        off=off,
        sensitivity=np.where(on | off, 1.0, np.nan),
        months=(0, 1, 3),
        on_names=(2, 3, 1),
        off_names=(2, 0, 1),
    )
    predicted, others = traded_at_turns(books, session_month)
    # One turn, month 0 to month 1 (1 to 3 has a month between). The first name is sold
    # (1/2), the second goes from 1/2 to 1/3, the last two are bought (1/3 each).
    assert predicted == pytest.approx([1 / 2 + 1 / 6 + 2 / 3])
    # The other basket is empty in month 1: nothing is said of its turn.
    assert len(others) == 1 and np.isnan(others).all()


def test_the_one_placebo_of_a_rehearsal_is_the_seeds_own_and_not_a_planted_one():
    first = one_placebo(FOUND, seed=5)
    assert (one_placebo(FOUND, seed=5).predicted == first.predicted).all()
    assert (one_placebo(FOUND, seed=6).predicted != first.predicted).any()
    # The planted check draws its placebos from another stream of the same seed.
    planted = placebo_of(FOUND, np.random.default_rng([5, 2]))
    assert (planted.predicted != first.predicted).any()
    assert (first.payer == FOUND.payer).all() and (first.predicted != FOUND.predicted).any()
