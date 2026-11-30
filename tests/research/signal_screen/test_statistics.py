"""The edge, the sign flip and Benjamini-Hochberg, with the screen's own controls.

The controls are the screen's M1: on made-up data where the answer is known, noise
must not be found and a planted edge must be. The noise is the hard kind: returns move
together within a day, the condition holds on runs of whole days, slow rows follow
their own past, and markets have calm and stormy stretches.
"""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.statistics import (
    FLIP_BLOCK_SESSIONS,
    MIN_FIRINGS,
    MIN_FLIP_BLOCKS,
    MIN_GROUP_FIRINGS,
    benjamini_hochberg,
    flip_block_for,
    flip_signs,
    name_edges,
    p_value_of,
    screen_cell,
    sessions_apart_for,
)

SESSIONS, SLOTS, NAMES = 120, 6, 8
APART = 5
FLIPS = 400


def _cell(condition, returns, *, direction=1, apart=APART, flips=FLIPS, **more):
    return screen_cell(
        condition, returns, direction=direction, apart=apart, flips=flips, seed=11, **more
    )


def _event_days(rng) -> np.ndarray:
    """Runs of days: a day is an event day with chance 0.2, and tends to stay one."""
    days = np.zeros(SESSIONS, dtype=bool)
    state = False
    for index in range(SESSIONS):
        state = rng.random() < (0.75 if state else 0.0625)
        days[index] = state
    return days


def _noise(rng, planted: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """A condition that holds for every name and slot on event days, and returns that
    share a strong day move. Nothing links the two unless ``planted`` is added."""
    events = _event_days(rng)
    condition = np.broadcast_to(events[:, None, None], (SESSIONS, SLOTS, NAMES)).astype(float)
    day_move = rng.normal(0.0, 1.0, (SESSIONS, 1, 1))
    name_move = rng.normal(0.0, 0.5, (SESSIONS, 1, NAMES))
    returns = day_move + name_move + rng.normal(0.0, 0.3, (SESSIONS, SLOTS, NAMES))
    return condition, returns + planted * condition


def _bar_shuffle_p_value(condition, returns, rng, shuffles: int = 200) -> float:
    """What shuffling single bars would say: every bar its own piece of evidence."""
    fired = condition.ravel() > 0
    values = returns.ravel()
    real = values[fired].mean()
    luck = np.array([rng.permutation(values)[fired].mean() for _ in range(shuffles)])
    return float((1 + (luck >= real).sum()) / (1 + shuffles))


def _walk(rng, sessions: int, names: int, *, storms: bool = False):
    """Made-up log prices with nothing to find, and their daily moves. ``storms``: the
    size of a day's move drifts, the same for every name, as markets do."""
    scale: np.ndarray | float = 1.0
    if storms:
        log_vol = np.zeros(sessions)
        shocks = rng.normal(0.0, 0.12, sessions)
        for t in range(1, sessions):
            log_vol[t] = 0.98 * log_vol[t - 1] + shocks[t]
        scale = np.exp(log_vol)[:, None]
    moves = scale * rng.normal(0.0, 0.015, (sessions, names))
    return np.cumsum(moves, axis=0), moves


def _held(level: np.ndarray, hold: int) -> tuple[np.ndarray, np.ndarray]:
    """For a decision on session b, entered at the close of b + 1: the return held
    ``hold`` sessions, and the one-session return (the first of the ``hold`` it is made
    of)."""
    sessions = level.shape[0]
    returns = np.full(level.shape, np.nan)
    returns[: sessions - hold - 1] = level[hold + 1 :] - level[1 : sessions - hold]
    steps = np.full(level.shape, np.nan)
    steps[: sessions - 2] = level[2:] - level[1 : sessions - 1]
    return returns, steps


def _rose(level: np.ndarray, memory: int) -> np.ndarray:
    """Holds where the name rose over the last ``memory`` sessions."""
    condition = np.full(level.shape, np.nan)
    condition[memory:] = (level[memory:] - level[:-memory] > 0).astype(float)
    return condition


def _fell_hard(level: np.ndarray, moves: np.ndarray, memory: int) -> np.ndarray:
    """Holds where the name fell over ``memory`` sessions by more than 1.5 of its usual
    moves, the usual move measured over the 60 sessions to today: it fires in storms."""
    condition = np.full(level.shape, np.nan)
    # Row t - 59: the standard deviation of the 60 moves to session t.
    usual = np.lib.stride_tricks.sliding_window_view(moves, 60, axis=0).std(axis=-1)
    fall = level[60:] - level[60 - memory : -memory]
    condition[60:] = (fall < -1.5 * usual[1:] * np.sqrt(memory)).astype(float)
    return condition


def _tails(cells) -> tuple[float, float]:
    """The share of p-values at or under 0.05, and at or over 0.95."""
    p_values = np.array([cell.p_value for cell in cells])
    return float(np.mean(p_values <= 0.05)), float(np.mean(p_values >= 0.95))


# --------------------------------------------------------------------- the controls


def test_noise_is_found_about_as_often_as_the_p_value_says():
    found = tested = 0
    runs = 300
    for seed in range(runs):
        condition, returns = _noise(np.random.default_rng(1000 + seed))
        result = _cell(condition, returns)
        if not result.tested:
            # The event days of this draw sit in too few weeks to test.
            assert "blocks of 5 sessions" in result.reason
            continue
        tested += 1
        found += result.p_value <= 0.05
    assert tested >= 180
    # 5% is the honest rate; these runs put it between 1% and 10% with room to spare.
    assert 0.01 <= found / tested <= 0.10, found / tested


def test_shuffling_single_bars_is_fooled_by_the_same_noise():
    found = 0
    runs = 60
    for seed in range(runs):
        rng = np.random.default_rng(1000 + seed)
        condition, returns = _noise(rng)
        assert condition.any()
        if _bar_shuffle_p_value(condition, returns, rng) <= 0.05:
            found += 1
    # One time in twenty is honest. It calls noise an edge at least three times as
    # often (measured: 16 of these 60), because it counts every bar of a day that
    # moved together as separate evidence.
    assert found / runs > 0.15, found / runs


def test_a_planted_edge_is_found_with_its_size_and_only_in_its_direction():
    found = tested = 0
    edges = []
    for seed in range(40):
        condition, returns = _noise(np.random.default_rng(5000 + seed), planted=1.5)
        result = _cell(condition, returns)
        if not result.tested:
            continue
        tested += 1
        found += result.p_value <= 0.01
        firing_share = condition.mean()
        edges.append(result.edge / (1.5 * (1 - firing_share)))
        wrong_way = _cell(condition, returns, direction=-1)
        assert wrong_way.p_value > 0.5
        assert wrong_way.edge == pytest.approx(-result.edge)
    assert tested >= 20
    assert found / tested >= 0.9, found / tested
    # Against other days, which hold event days too, the edge is the planted size
    # times the share of days that are not event days.
    assert np.mean(edges) == pytest.approx(1.0, abs=0.15)


def test_a_condition_that_only_fires_at_a_good_time_of_day_is_not_an_edge():
    rng = np.random.default_rng(42)
    returns = rng.normal(0.0, 0.2, (SESSIONS, SLOTS, NAMES))
    returns[:, 0, :] += 1.0  # the first slot of every day pays, whatever the indicator says
    condition = np.zeros((SESSIONS, SLOTS, NAMES))
    condition[:, 0, :] = rng.random((SESSIONS, NAMES)) < 0.5  # fires at the open only
    result = _cell(condition, returns)
    assert result.after_firing - result.all_bars > 0.7  # looks like an edge against all bars
    assert abs(result.edge) < 0.05  # and is none against the same slot on other days
    assert result.p_value > 0.05
    # The pay of the first slot is not luck either: each slot's own mean is taken off
    # before the signs are flipped. Left in, luck would reach five times as far.
    assert result.luck_high < 0.03


def test_a_steady_drift_is_not_counted_as_luck():
    """Names that drift, each by its own amount, and a condition that holds for a
    stretch of each name's history. The edge compares a name with its own other days,
    so the drift is not in it; it must not be in the measure of luck either."""
    rng = np.random.default_rng(3)
    sessions, names, hold = 400, 60, 5
    moves = rng.normal(0.0, 0.01, (sessions, names))
    drift = np.where(np.arange(names) % 2 == 0, 0.002, -0.002)
    condition = np.zeros((sessions, names))
    for name in range(names):
        start = int(rng.integers(0, sessions - 100))
        condition[start : start + 100, name] = 1.0

    def cell(daily_moves):
        returns, steps = _held(np.cumsum(daily_moves, axis=0), hold)
        return _cell(condition, returns, apart=20, hold_sessions=hold, steps=steps)

    still, drifting = cell(moves), cell(moves + drift)
    assert drifting.by_day
    assert drifting.luck_high == pytest.approx(still.luck_high, rel=0.10)
    assert drifting.edge == pytest.approx(still.edge, abs=0.2 * still.luck_high)


# --------------------------------------------------------------------- what was wrong before
#
# Until 2026-11-27 luck was measured by pairing each session's firings with another
# session's returns. Three faults were found on noise, each a test here.


def test_other_days_are_twice_the_horizon_and_past_the_indicators_memory():
    assert sessions_apart_for(horizon_sessions=0, memory_sessions=1) == 5
    assert sessions_apart_for(horizon_sessions=5, memory_sessions=2) == 10
    # Longer than the memory and the horizon together, with the entry's day.
    assert sessions_apart_for(horizon_sessions=1, memory_sessions=20) == 22
    assert sessions_apart_for(horizon_sessions=10, memory_sessions=50) == 61
    assert sessions_apart_for(horizon_sessions=21, memory_sessions=252) == 274
    # A long horizon on a short memory: twice the horizon is the longer.
    assert sessions_apart_for(horizon_sessions=21, memory_sessions=5) == 42


def test_other_days_as_near_as_the_memory_lean_a_row_against_its_own_past():
    """Noise, and a condition that holds where a name rose over the last 60 sessions.
    Other days only 60 sessions away include days inside that rise, which the names
    were picked for: the firings look worse than their other days, by about 17 bp
    here. Far enough away (the rule: 81 sessions), the lean is gone."""
    memory, hold = 60, 20
    ruled = sessions_apart_for(horizon_sessions=hold, memory_sessions=memory)
    assert ruled == 81
    near, far = [], []
    for seed in range(6):
        level, _ = _walk(np.random.default_rng(seed), 400, 300)
        returns, steps = _held(level, hold)
        condition = _rose(level, memory)
        for apart, edges in ((memory, near), (ruled, far)):
            cell = _cell(condition, returns, apart=apart, flips=50, hold_sessions=hold, steps=steps)
            edges.append(cell.edge)
    assert np.mean(near) < -0.0008
    assert abs(np.mean(far)) < 0.0008


def test_a_slow_row_on_noise_is_found_as_often_as_the_p_value_says():
    """A row that follows a 60-session move, held 20 sessions, on 400 sessions. The
    shuffle put 14.5% of noise under 0.05 and 12.5% over 0.95: the row has about four
    blocks as long as its memory, and the real pairing was compared only with pairings
    in which every block moved."""
    memory, hold = 60, 20
    apart = sessions_apart_for(horizon_sessions=hold, memory_sessions=memory)
    cells = []
    for seed in range(300):
        level, _ = _walk(np.random.default_rng(7000 + seed), 400, 100)
        returns, steps = _held(level, hold)
        cells.append(
            _cell(_rose(level, memory), returns, apart=apart, hold_sessions=hold, steps=steps)
        )
    assert all(cell.tested and cell.by_day for cell in cells)
    low, high = _tails(cells)
    assert 0.01 <= low <= 0.10 and 0.01 <= high <= 0.10, (low, high)


def test_a_row_that_fires_in_stormy_stretches_is_found_as_often_as_the_p_value_says():
    """Noise with calm and stormy stretches, and a condition that holds after a large
    fall: it fires in the storms, where moves are large either way. Laid on calm days
    those firings found small moves, so the shuffle put 9 to 12% of such noise in each
    tail. A flipped sign leaves every return on its own day."""
    memory = 20
    apart = sessions_apart_for(horizon_sessions=5, memory_sessions=60)
    by_day, by_session = [], []
    for seed in range(300):
        level, moves = _walk(np.random.default_rng(7000 + seed), 400, 100, storms=True)
        condition = _fell_hard(level, moves, memory)
        returns, steps = _held(level, 5)
        by_day.append(_cell(condition, returns, apart=apart, hold_sessions=5, steps=steps))
        returns, _ = _held(level, 1)
        by_session.append(_cell(condition, returns, apart=apart, hold_sessions=1))
    for cells in (by_day, by_session):
        assert all(cell.tested for cell in cells)
        low, high = _tails(cells)
        assert low <= 0.10 and high <= 0.10, (low, high)


# --------------------------------------------------------------------- luck, counted by hand


def _weights_by_hand(condition, returns, *, apart: int) -> np.ndarray:
    """What each return counts for in the edge, one firing at a time: 1 for the firing
    itself, and that 1 taken off again in equal shares from its own other days (the
    same name, every session at least ``apart`` away that has a return). All over the
    number of firings compared."""
    sessions, names = condition.shape
    fired = np.isfinite(condition) & (np.nan_to_num(condition) > 0)
    counted = np.isfinite(returns)
    weight = np.zeros((sessions, names))
    compared = 0
    for name in range(names):
        for a in range(sessions):
            if not (fired[a, name] and counted[a, name]):
                continue
            others = [
                b
                for b in range(sessions)
                if min(abs(a - b), sessions - abs(a - b)) >= apart and counted[b, name]
            ]
            if not others:
                continue
            compared += 1
            weight[a, name] += 1.0
            for b in others:
                weight[b, name] -= 1.0 / len(others)
    return weight / compared


def _parts_by_hand(condition, returns, steps, *, apart: int, hold: int) -> np.ndarray:
    """Each session's part of the edge, one decision at a time: what its return counts
    for, on the return with the name's own mean taken off. With ``steps``, each
    decision's weight is laid on the ``hold`` days it is held over instead."""
    sessions, names = condition.shape
    weight = _weights_by_hand(condition, returns, apart=apart)
    parts = np.zeros(sessions)
    laid_on = returns if steps is None else steps
    mean = np.nanmean(laid_on, axis=0)
    for b in range(sessions):
        for name in range(names):
            days = [b] if steps is None else range(b, min(b + hold, sessions))
            for day in days:
                if np.isfinite(laid_on[day, name]):
                    parts[day] += weight[b, name] * (laid_on[day, name] - mean[name])
    return parts


def _p_value_by_hand(
    parts: np.ndarray, *, block: int, edge: float, direction: int = 1
) -> tuple[float, float]:
    """Every way to give the blocks a sign, but the real one: the p-value and the
    largest sum."""
    sums = np.add.reduceat(parts, np.arange(0, len(parts), block))
    luck = [
        direction * float(np.dot(signs, sums))
        for signs in itertools.product((1, -1), repeat=len(sums))
        if any(sign < 0 for sign in signs)
    ]
    at_least = sum(value >= edge for value in luck)
    return (1 + at_least) / (1 + len(luck)), max(luck)


def _small_case(seed: int, hold: int):
    rng = np.random.default_rng(seed)
    level = np.cumsum(rng.normal(0.0, 0.01, (60, 6)), axis=0)
    returns, steps = _held(level, hold)
    condition = (rng.random((60, 6)) < 0.4).astype(float)
    condition[rng.random((60, 6)) < 0.05] = np.nan  # no indicator value
    returns[rng.random((60, 6)) < 0.05] = np.nan  # not measured
    steps[[7, 23, 41], [1, 4, 2]] = np.nan  # three days without a one-session return
    return condition, returns, steps


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_luck_per_session_matches_every_sign_pattern_counted_by_hand(seed):
    condition, returns, _ = _small_case(seed, hold=1)
    result = _cell(condition, returns, apart=6, flips=10_000, hold_sessions=1)
    parts = _parts_by_hand(condition, returns, None, apart=6, hold=1)
    p_value, top = _p_value_by_hand(parts, block=5, edge=result.edge)
    # 12 weeks: 4,096 sign patterns, each used once, the real one left out.
    assert (result.flips, result.flip_blocks, result.flip_block_sessions) == (4095, 12, 5)
    assert not result.by_day
    assert result.p_value == pytest.approx(p_value, abs=1e-12)
    assert result.luck_top == pytest.approx(top, abs=1e-12)
    # Per session the parts are the edge itself, less what the names' means gave it.
    assert parts.sum() == pytest.approx(result.edge, abs=0.2 * top)
    # Predicted to fall: the same parts with the sign turned, and the pattern left out
    # is still the real one.
    falls = _cell(condition, returns, direction=-1, apart=6, flips=10_000, hold_sessions=1)
    p_value, top = _p_value_by_hand(parts, block=5, edge=falls.edge, direction=-1)
    assert falls.edge == pytest.approx(-result.edge)
    assert falls.p_value == pytest.approx(p_value, abs=1e-12)
    assert falls.luck_top == pytest.approx(top, abs=1e-12)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_luck_per_day_matches_every_sign_pattern_counted_by_hand(seed):
    """A return held 3 sessions: each decision's weight is on the 3 days it is held
    over, so a day's part has every decision still open on it, and no day is in two
    parts."""
    condition, returns, steps = _small_case(seed, hold=3)
    result = _cell(condition, returns, apart=6, flips=10_000, hold_sessions=3, steps=steps)
    parts = _parts_by_hand(condition, returns, steps, apart=6, hold=3)
    p_value, top = _p_value_by_hand(parts, block=5, edge=result.edge)
    assert (result.flips, result.flip_blocks, result.flip_block_sessions) == (4095, 12, 5)
    assert result.by_day
    assert result.p_value == pytest.approx(p_value, abs=1e-12)
    assert result.luck_top == pytest.approx(top, abs=1e-12)
    # Without steps the same cell is flipped per session, in blocks of four holds: 60
    # sessions hold five of those, too few to test.
    blocked = _cell(condition, returns, apart=6, flips=10_000, hold_sessions=3)
    assert not blocked.tested
    assert blocked.reason == (
        "the firings sit in 5 of the blocks of 12 sessions: at least 8 are needed"
    )


def test_the_parts_per_day_add_up_to_the_edge():
    """A return held h sessions is h one-session returns added up, so the edge is the
    same weights laid on one-session returns. (Exactly, where nothing is missing and no
    mean is taken off: the sum here leaves the means in.)"""
    rng = np.random.default_rng(5)
    level = np.cumsum(rng.normal(0.0, 0.01, (60, 6)), axis=0)
    returns, steps = _held(level, 4)
    condition = (rng.random((60, 6)) < 0.4).astype(float)
    result = _cell(condition, returns, apart=7, flips=10_000, hold_sessions=4, steps=steps)

    weight = _weights_by_hand(condition, returns, apart=7)
    # The weights of one name add up to nothing: its own average return cancels.
    np.testing.assert_allclose(weight.sum(axis=0), 0.0, atol=1e-15)
    total = 0.0
    for b in range(60):
        for day in range(b, min(b + 4, 58)):
            total += float((weight[b] * (level[day + 2] - level[day + 1])).sum())
    assert total == pytest.approx(result.edge, abs=1e-12)
    assert float((weight * np.nan_to_num(returns)).sum()) == pytest.approx(result.edge, abs=1e-12)


def test_luck_is_per_day_only_where_the_days_held_have_their_one_session_returns():
    """A name with days missing has moves in its held returns that no one-session
    return holds: per day, luck would leave them out. Under 98% of the days held, the
    parts stay per session."""
    level, _ = _walk(np.random.default_rng(6), 400, 20)
    returns, steps = _held(level, 5)
    condition = _rose(level, 20)
    whole = _cell(condition, returns, apart=26, hold_sessions=5, steps=steps)
    assert whole.by_day and whole.step_coverage == 1.0
    assert (whole.flip_block_sessions, whole.flip_blocks) == (5, 80)

    # One name in twenty without its one-session returns: 95% of the days held.
    gaps = steps.copy()
    gaps[:, 0] = np.nan
    thin = _cell(condition, returns, apart=26, hold_sessions=5, steps=gaps)
    assert not thin.by_day and thin.step_coverage == pytest.approx(0.95)
    assert (thin.flip_block_sessions, thin.flip_blocks) == (20, 20)
    assert thin.edge == whole.edge
    # A few days of one name: still per day.
    gaps = steps.copy()
    gaps[100:130, 0] = np.nan
    assert _cell(condition, returns, apart=26, hold_sessions=5, steps=gaps).by_day

    # Not asked where no steps are given, or the return is not held over several sessions.
    assert _cell(condition, returns, apart=26, hold_sessions=5).step_coverage is None
    one, first = _held(level, 1)
    assert _cell(condition, one, apart=22, hold_sessions=1, steps=first).step_coverage is None


def test_few_blocks_have_every_sign_pattern_once():
    listed = flip_signs(blocks=10, flips=10_000, seed=1)
    assert listed.shape == (1023, 10) and set(np.unique(listed)) == {-1, 1}
    assert len({tuple(row) for row in listed}) == 1023  # no two the same
    assert not (listed == 1).all(axis=1).any()  # the real one is not among them
    # The same whatever the seed: there is nothing to draw.
    np.testing.assert_array_equal(listed, flip_signs(blocks=10, flips=10_000, seed=2))
    # Asked for exactly as many as there are: still every one once.
    exact = flip_signs(blocks=10, flips=1023, seed=1)
    assert len({tuple(row) for row in exact}) == 1023
    # One pattern too many to list: drawn.
    assert flip_signs(blocks=10, flips=1022, seed=1).shape == (1022, 10)

    drawn = flip_signs(blocks=40, flips=500, seed=1)
    assert drawn.shape == (500, 40) and set(np.unique(drawn)) == {-1, 1}
    np.testing.assert_array_equal(drawn, flip_signs(blocks=40, flips=500, seed=1))
    assert not np.array_equal(drawn, flip_signs(blocks=40, flips=500, seed=2))
    assert abs(drawn.mean()) < 0.05  # as many of one sign as the other
    with pytest.raises(ValueError, match="positive"):
        flip_signs(blocks=0, flips=10, seed=1)


def test_the_p_value_counts_the_real_pairing_and_a_tie_against_the_edge():
    luck = np.array([-1.0, 0.5, 2.0, 3.0])
    assert p_value_of(luck, 2.0) == pytest.approx(3 / 5)  # 2.0 and 3.0, and the real one
    assert p_value_of(luck, 2.5) == pytest.approx(2 / 5)
    assert p_value_of(luck, 9.0) == pytest.approx(1 / 5)  # above every draw: not zero
    assert p_value_of(luck, -9.0) == 1.0


def test_a_short_history_cannot_claim_a_small_p_value():
    """60 sessions are 12 weeks: 4,096 sign patterns. An edge above every one of them
    has a p-value of 1 in 4,096, however many draws were asked for."""
    condition = np.zeros((60, 4, 5))
    condition[np.random.default_rng(9).random(60) < 0.5] = 1.0
    returns = np.where(condition > 0, 1.0, -1.0)
    result = _cell(condition, returns, flips=100_000)
    assert result.tested and result.flips == 4095
    assert result.p_value == pytest.approx(1 / 4096)


def test_a_block_is_a_week_per_day_and_four_holds_per_session():
    assert FLIP_BLOCK_SESSIONS == 5
    assert flip_block_for(hold_sessions=21, by_day=True) == 5
    assert flip_block_for(hold_sessions=0, by_day=False) == 5
    assert flip_block_for(hold_sessions=1, by_day=False) == 5
    assert flip_block_for(hold_sessions=5, by_day=False) == 20
    assert flip_block_for(hold_sessions=10, by_day=False) == 40


# --------------------------------------------------------------------- the cell


def test_the_cell_reports_counts_means_and_hit_rates():
    condition = np.zeros((SESSIONS, SLOTS, NAMES))
    returns = np.full((SESSIONS, SLOTS, NAMES), -0.01)
    condition[::4] = 1.0  # every fourth day
    returns[::4] = 0.03
    returns[1, 0, 0] = np.nan  # not measured
    condition[2, 0, 0] = np.nan  # no indicator value
    result = _cell(condition, returns)
    assert result.tested
    assert result.observations == SESSIONS * SLOTS * NAMES - 2
    assert result.firings == 30 * SLOTS * NAMES
    assert result.after_firing == pytest.approx(0.03)
    assert result.all_bars == pytest.approx((30 * 0.03 - 90 * 0.01) / 120, abs=1e-4)
    # Other days are every session 5 or more away: 111 of them, 27 with the 0.03.
    assert result.on_other_days == pytest.approx((27 * 0.03 - 84 * 0.01) / 111, abs=1e-4)
    assert result.hit_rate == 1.0
    assert result.hit_rate_on_other_days == pytest.approx(27 / 111, abs=1e-3)
    assert result.edge == pytest.approx(0.03 - result.on_other_days)
    assert result.luck_low < 0 < result.luck_high
    assert result.p_value == pytest.approx(1 / (1 + FLIPS))  # no draw did as well
    assert (result.flips, result.flip_blocks, result.flip_block_sessions) == (FLIPS, 24, 5)
    assert result.sessions_apart == APART and not result.by_day
    # Predicted to fall: the same returns are all misses after a firing, and hits on
    # the other days.
    falls = _cell(condition, returns, direction=-1)
    assert falls.hit_rate == 0.0
    assert falls.hit_rate_on_other_days == pytest.approx(84 / 111, abs=1e-3)
    assert falls.edge == pytest.approx(-result.edge)
    assert falls.p_value > 0.99


def test_groups_change_nothing_the_cell_reports_but_their_own_edges():
    """Found in the stage 2 run's result file (2026-11-29): with groups given, the hit
    rate on other days read a number left over from the last group (0.0005 where 0.51
    was right). Every real run gives groups, the two halves. No test gave groups and
    looked at that number closely; the edge, luck and the p-value were never touched."""
    rng = np.random.default_rng(7)
    returns = rng.normal(0.0003, 0.01, (SESSIONS, SLOTS, NAMES))
    condition = (rng.random((SESSIONS, SLOTS, NAMES)) < 0.3).astype(float)
    first_half = np.arange(SESSIONS) < SESSIONS // 2
    plain = _cell(condition, returns)
    grouped = _cell(condition, returns, groups={"first": first_half, "second": ~first_half})
    assert set(grouped.group_edges) == {"first", "second"}
    for field in (
        "observations",
        "firings",
        "after_firing",
        "on_other_days",
        "all_bars",
        "edge",
        "luck_low",
        "luck_high",
        "luck_top",
        "p_value",
        "hit_rate",
        "hit_rate_on_other_days",
        "flips",
        "flip_blocks",
        "sessions_apart",
    ):
        assert getattr(grouped, field) == getattr(plain, field), field
    # A share of returns, near the share of all returns that rose.
    assert grouped.hit_rate_on_other_days == pytest.approx(float((returns > 0).mean()), abs=0.03)


def test_the_edge_is_also_reported_on_named_groups_of_sessions():
    rng = np.random.default_rng(8)
    condition = (rng.random((SESSIONS, SLOTS, NAMES)) < 0.3).astype(float)
    returns = rng.normal(0.0, 0.1, (SESSIONS, SLOTS, NAMES))
    first_half = np.arange(SESSIONS) < SESSIONS // 2
    returns[first_half] += 1.0 * condition[first_half]  # an edge in the first half only
    groups = {"first": first_half, "second": ~first_half, "one_day": np.arange(SESSIONS) == 0}
    quiet = condition.copy()
    quiet[0] = 0.0
    quiet[0, 0, : MIN_GROUP_FIRINGS - 1] = 1.0  # one day with too few firings
    result = _cell(quiet, returns, groups=groups)
    # The condition holds on 3 bars in 10, so the other days its firings are laid on
    # hold the planted return 3 times in 10 too: the edge reads 1.0 x (1 - 0.3).
    assert result.group_edges["first"] == pytest.approx(0.7, abs=0.05)
    assert result.group_edges["second"] == pytest.approx(0.0, abs=0.05)
    assert result.group_edges["one_day"] is None
    # The whole is between its parts, and a fall is the same numbers with the sign turned.
    assert result.group_edges["second"] < result.edge < result.group_edges["first"]
    falls = _cell(quiet, returns, direction=-1, groups=groups)
    assert falls.group_edges["first"] == pytest.approx(-result.group_edges["first"])
    assert _cell(quiet, returns).group_edges == {}
    with pytest.raises(ValueError, match="one flag per session"):
        _cell(quiet, returns, groups={"bad": first_half[:5]})


def _name_edge_by_hand(condition, returns, name, direction, apart):
    """One firing at a time: its return less the mean of the returns the same slot has
    on the sessions at least ``apart`` away; then the mean over the firings."""
    sessions, slots = condition.shape[:2]
    differences = []
    for a in range(sessions):
        for slot in range(slots):
            if not (condition[a, slot, name] > 0 and np.isfinite(returns[a, slot, name])):
                continue
            others = [
                returns[b, slot, name]
                for b in range(sessions)
                if min(abs(a - b), sessions - abs(a - b)) >= apart
                and np.isfinite(returns[b, slot, name])
            ]
            if others:
                differences.append(returns[a, slot, name] - np.mean(others))
    return direction * np.mean(differences)


def test_each_names_own_edge_matches_the_pairs_counted_by_hand():
    rng = np.random.default_rng(21)
    shape = (40, 4, 5)
    condition = (rng.random(shape) < 0.3).astype(float)
    returns = rng.normal(0.0, 1.0, shape)
    returns[:, :, 1] += 2.0 * condition[:, :, 1]  # an edge in one name
    returns[rng.random(shape) < 0.1] = np.nan
    condition[rng.random(shape) < 0.05] = np.nan
    condition[:, :, 4] = 0.0
    condition[0, 0, 4] = 1.0  # a name that hardly fires
    for apart in (1, 3, 7):
        for direction in (1, -1):
            edges = name_edges(condition, returns, direction=direction, apart=apart)
            assert edges.shape == (5,)
            for name in range(4):
                by_hand = _name_edge_by_hand(condition, returns, name, direction, apart)
                assert edges[name] == pytest.approx(by_hand, abs=1e-12)
            assert np.isnan(edges[4])
    edges = name_edges(condition, returns, direction=1, apart=3)
    assert edges[1] == pytest.approx(2.0 * (1 - 0.3), abs=0.25)
    assert np.abs(edges[[0, 2, 3]]).max() < 0.5
    # Other days further off than the history is long: none to compare with.
    assert np.isnan(name_edges(condition, returns, direction=1, apart=21)).all()


def test_the_cells_edge_is_the_mean_over_firings_of_each_less_its_own_other_days():
    """One name, so the cell and the name are the same thing: the cell's edge, counted
    one firing at a time, is that name's."""
    rng = np.random.default_rng(4)
    condition = (rng.random((SESSIONS, SLOTS, 1)) < 0.3).astype(float)
    returns = rng.normal(0.0, 1.0, (SESSIONS, SLOTS, 1)) + 0.5 * condition
    returns[rng.random((SESSIONS, SLOTS, 1)) < 0.1] = np.nan
    for apart in (5, 9):
        result = _cell(condition, returns, apart=apart)
        by_hand = _name_edge_by_hand(condition, returns, 0, 1, apart)
        assert result.edge == pytest.approx(by_hand, abs=1e-12)
        assert name_edges(condition, returns, direction=1, apart=apart)[0] == pytest.approx(
            result.edge, abs=1e-12
        )


def _part_histories(rng, sessions: int, names: int) -> np.ndarray:
    """True where a name is counted: the first half of the names throughout, the rest
    over a stretch of a quarter to two thirds of the history (they join or leave)."""
    counted = np.ones((sessions, names), dtype=bool)
    for name in range(names // 2, names):
        length = int(rng.integers(sessions // 4, 2 * sessions // 3))
        first = int(rng.integers(0, sessions - length))
        counted[:, name] = False
        counted[first : first + length, name] = True
    return counted


def test_a_names_own_average_return_does_not_move_the_edge_or_luck():
    """Whatever is added to every return of one name: the edge and its luck are the
    same. Names on part of the history, returns missing here and there."""
    rng = np.random.default_rng(12)
    level, _ = _walk(rng, 300, 30)
    returns, steps = _held(level, 5)
    condition = _rose(level, 20)
    counted = _part_histories(rng, 300, 30)
    # The last name is counted on 20 sessions only, and fires on every one of them.
    counted[:, 29] = False
    counted[100:120, 29] = True
    condition[100:120, 29] = 1.0
    for grid in (returns, steps, condition):
        grid[~counted] = np.nan
    returns[rng.random(returns.shape) < 0.02] = np.nan

    def cell(shift, by_day):
        given = {"steps": steps + shift / 5} if by_day else {}
        return _cell(condition, returns + shift, apart=26, hold_sessions=5, **given)

    # No firing of that name has a day 26 sessions away: it is in neither side of the
    # edge, whatever it returns.
    assert np.isfinite(returns[:, 29]).sum() >= 15
    without = returns.copy()
    without[:, 29] = np.nan
    whole = _cell(condition, returns, apart=26, hold_sessions=5)
    assert whole.firings > _cell(condition, without, apart=26, hold_sessions=5).firings
    assert whole.edge == pytest.approx(
        _cell(condition, without, apart=26, hold_sessions=5).edge, abs=1e-12
    )
    assert np.isnan(name_edges(condition, returns, direction=1, apart=26)[29])

    shift = rng.normal(0.0, 0.01, (1, 30))  # 100 bp a holding period: far more than the edge
    for by_day in (True, False):
        plain, shifted = cell(0.0, by_day), cell(shift, by_day)
        assert plain.tested and plain.by_day is by_day
        assert shifted.edge == pytest.approx(plain.edge, abs=1e-12)
        assert shifted.luck_high == pytest.approx(plain.luck_high, abs=1e-12)
        assert shifted.p_value == plain.p_value
        for name, edge in enumerate(name_edges(condition, returns, direction=1, apart=26)):
            moved = name_edges(condition, returns + shift, direction=1, apart=26)[name]
            assert np.isnan(edge) or moved == pytest.approx(edge, abs=1e-12)


def test_names_with_a_short_history_and_a_lower_return_are_not_an_edge():
    """Noise in which the names on part of the history earn 10 bp a day less than the
    rest, as names that leave an index do. Nothing follows a firing. Taken over every
    pair of a firing and another day (the engine before 2026-11-27), a name with a
    long history weighs more among the other days than among the firings, and the mix
    of names reads as an edge."""
    memory, hold = 20, 5
    apart = sessions_apart_for(horizon_sessions=hold, memory_sessions=memory)
    edges, pooled = [], []
    for seed in range(8):
        rng = np.random.default_rng(300 + seed)
        moves = rng.normal(0.0, 0.015, (400, 80))
        moves[:, 40:] -= 0.0010
        level = np.cumsum(moves, axis=0)
        returns, steps = _held(level, hold)
        condition = _rose(level, memory)
        counted = _part_histories(rng, 400, 80)
        for grid in (returns, steps, condition):
            grid[~counted] = np.nan
        result = _cell(condition, returns, apart=apart, hold_sessions=hold, steps=steps)
        edges.append(result.edge)

        # The same firings, every pair pooled.
        fired = np.nan_to_num(condition) > 0
        measured = np.isfinite(returns)
        value = np.nan_to_num(returns)
        pair_sum = pair_count = 0.0
        for name in range(80):
            for a in np.flatnonzero(fired[:, name] & measured[:, name]):
                gap = np.abs(np.arange(400) - a)
                far = (np.minimum(gap, 400 - gap) >= apart) & measured[:, name]
                pair_sum += value[far, name].sum()
                pair_count += far.sum()
        pooled.append(value[fired & measured].mean() - pair_sum / pair_count)
    # Luck is about 5 bp wide here: the mean of eight draws is within 3 bp of nothing.
    assert abs(np.mean(edges)) < 0.0003
    assert np.mean(pooled) < -0.0004


# --------------------------------------------------------------------- what is not tested


def test_too_few_firings_are_not_tested():
    condition = np.zeros((SESSIONS, SLOTS, NAMES))
    condition[0, 0, : MIN_FIRINGS - 25] = 1.0
    returns = np.ones((SESSIONS, SLOTS, NAMES))
    result = _cell(condition, returns)
    assert not result.tested
    assert result.reason == f"fewer than {MIN_FIRINGS} firings"
    assert result.p_value is None and result.firings == MIN_FIRINGS - 25


def test_firings_in_too_few_weeks_are_not_tested():
    returns = np.random.default_rng(1).normal(0.0, 1.0, (SESSIONS, SLOTS, NAMES))
    # Seven weeks with a firing: one short.
    condition = np.zeros((SESSIONS, SLOTS, NAMES))
    condition[np.arange(MIN_FLIP_BLOCKS - 1) * 10] = 1.0
    result = _cell(condition, returns)
    assert not result.tested and result.firings == 7 * SLOTS * NAMES
    assert result.reason == (
        "the firings sit in 7 of the blocks of 5 sessions: at least 8 are needed"
    )
    # An eighth week: tested.
    condition[75] = 1.0
    assert _cell(condition, returns).tested


def test_returns_that_do_not_vary_are_not_tested():
    """A return that is the same every time (a decision whose entry is the bar it is
    measured at: nothing, always) gives luck nothing to act on."""
    condition = (np.random.default_rng(3).random((SESSIONS, SLOTS, NAMES)) < 0.3).astype(float)
    result = _cell(condition, np.zeros((SESSIONS, SLOTS, NAMES)))
    assert not result.tested and result.firings > MIN_FIRINGS
    assert result.reason == (
        "the returns vary in 0 of the blocks of 5 sessions: at least 8 are needed"
    )
    # The same for a name at a slot every session, whatever it is: each position's own
    # mean is taken off, and nothing is left.
    steady = np.broadcast_to(
        np.random.default_rng(4).normal(0.0, 1.0, (1, SLOTS, NAMES)), (SESSIONS, SLOTS, NAMES)
    )
    assert "vary in 0 of the blocks" in _cell(condition, steady).reason
    # One return that differs, and every block has a part: the others are now off
    # their position's mean.
    moved = steady.copy()
    moved[0, 0, 0] += 1.0
    assert _cell(condition, moved).tested

    # Returns that vary in seven weeks only, about a mean of nothing: one week short.
    half = np.random.default_rng(5).normal(0.0, 1.0, (17, SLOTS, NAMES))
    returns = np.zeros((SESSIONS, SLOTS, NAMES))
    returns[:17], returns[18:35] = half, -half[::-1]
    result = _cell(condition, returns)
    assert not result.tested
    assert result.reason == (
        "the returns vary in 7 of the blocks of 5 sessions: at least 8 are needed"
    )
    returns[35], returns[36] = half[0], -half[0]
    assert _cell(condition, returns).tested


def test_a_history_too_short_for_its_other_days_is_not_tested():
    rng = np.random.default_rng(2)
    condition = (rng.random((59, 4, 5)) < 0.3).astype(float)
    returns = rng.normal(0.0, 1.0, (59, 4, 5))
    result = _cell(condition, returns, apart=20)
    assert not result.tested
    assert result.reason == (
        "59 sessions are too few for other days 20 sessions away: at least 60 are needed"
    )
    longer = np.concatenate([condition, condition[:1]])
    assert _cell(longer, np.concatenate([returns, returns[:1]]), apart=20).tested


def test_firings_with_no_other_day_to_lie_on_are_not_tested():
    condition = np.zeros((SESSIONS, SLOTS, NAMES))
    condition[10:12] = 1.0
    returns = np.full((SESSIONS, SLOTS, NAMES), np.nan)
    returns[8:14] = 0.01  # measured only within four sessions of the firings
    result = _cell(condition, returns)
    assert not result.tested and result.reason == "no firing has another day to lie on"


def test_the_cell_refuses_mismatched_inputs():
    grid = np.zeros((SESSIONS, SLOTS, NAMES))
    with pytest.raises(ValueError, match="condition and returns must be the same shape"):
        _cell(grid, grid[:, :1])
    with pytest.raises(ValueError, match="steps and returns must be the same shape"):
        _cell(grid, grid, steps=grid[:, :1], hold_sessions=5)
    with pytest.raises(ValueError, match="direction"):
        _cell(grid, grid, direction=0)
    for wrong in ({"apart": 0}, {"flips": 0}, {"hold_sessions": -1}):
        with pytest.raises(ValueError, match="must be positive"):
            _cell(grid, grid, **wrong)


# --------------------------------------------------------------------- many tests


def test_benjamini_hochberg_on_the_papers_kind_of_example():
    p_values = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216]
    # Thresholds at 5%: 0.005, 0.010, 0.015, ... Only the first two are under theirs.
    assert benjamini_hochberg(p_values, q=0.05) == [True, True] + [False] * 8


def test_benjamini_hochberg_steps_up():
    # 0.02 is above its own threshold (0.0125) and passes because the fourth value is
    # under the fourth threshold (0.05).
    assert benjamini_hochberg([0.04, 0.02, 0.03, 0.021], q=0.05) == [True, True, True, True]
    # With 0.06 last, the third value (0.03, threshold 0.0375) is the largest that
    # passes, and it carries the two below it.
    assert benjamini_hochberg([0.06, 0.02, 0.03, 0.021], q=0.05) == [False, True, True, True]
    # Each above its own threshold (0.0125, 0.025, 0.0375, 0.05): none passes.
    assert benjamini_hochberg([0.06, 0.03, 0.04, 0.026], q=0.05) == [False] * 4


def test_untested_cells_do_not_pass_and_are_not_counted():
    with_gaps = benjamini_hochberg([None, 0.02, float("nan"), 0.04], q=0.05)
    assert with_gaps == [False, True, False, True]  # two tested: thresholds 0.025, 0.05
    # Counted as four tested, 0.02 would have missed its threshold of 0.0125.
    assert benjamini_hochberg([0.9, 0.02, 0.9, 0.04], q=0.05) == [False] * 4
    assert benjamini_hochberg([], q=0.05) == []
    assert benjamini_hochberg([None], q=0.05) == [False]
    with pytest.raises(ValueError, match="between 0 and 1"):
        benjamini_hochberg([0.01], q=1.0)
