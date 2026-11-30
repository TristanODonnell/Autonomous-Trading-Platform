"""Each name's sensitivity to the market, from the past only, and the residual return
that takes the market's move off at it."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.history import (
    build_history_bars,
    build_history_panel,
)
from autonomous_trading_platform.research.signal_screen.panel import Horizon, forward_grid
from autonomous_trading_platform.research.signal_screen.sensitivity import (
    MIN_DAYS,
    WINDOW,
    daily_moves,
    market_moves,
    market_sensitivity,
    sensitivity_grid,
)


def _sessions(count: int) -> list[date]:
    return [date(2020, 1, 1) + timedelta(days=index) for index in range(count)]


def _moves(sessions: int, slopes: np.ndarray, *, seed: int = 3) -> np.ndarray:
    """Daily moves of names that each take ``slopes`` of one common move, plus their
    own noise. The slopes average 1, so the mean of the names is that common move."""
    rng = np.random.default_rng(seed)
    common = rng.normal(0.0, 0.01, sessions)
    moves = common[:, None] * slopes + rng.normal(0.0, 0.004, (sessions, len(slopes)))
    moves[0] = np.nan  # no session before the first
    return moves


SLOPES = np.array([0.4, 0.7, 1.0, 1.0, 1.3, 1.6] * 5)  # thirty names, mean 1


def test_a_names_sensitivity_is_the_slope_of_its_moves_on_the_markets():
    moves = _moves(400, SLOPES)
    found = market_sensitivity(moves, np.ones(moves.shape, dtype=bool))
    assert found.shape == moves.shape
    # A year of days: each slope is found to within a tenth.
    assert np.abs(found[-1] - SLOPES).max() < 0.1
    # By hand for one name on the last session: the slope over the window ending there.
    market = moves[-WINDOW:].mean(axis=1)
    own, other = moves[-WINDOW:, 4], market
    by_hand = np.cov(own, other, bias=True)[0, 1] / other.var()
    assert found[-1, 4] == pytest.approx(by_hand, rel=1e-9)


def test_nothing_after_the_session_is_read():
    moves = _moves(400, SLOPES)
    in_force = np.ones(moves.shape, dtype=bool)
    before = market_sensitivity(moves, in_force)
    later = moves.copy()
    later[301:] = later[301:] * -3.0 + 0.02  # everything after session 300 is different
    after = market_sensitivity(later, in_force)
    assert np.array_equal(before[:301], after[:301], equal_nan=True)
    assert not np.allclose(before[330:], after[330:], equal_nan=True)


def test_too_few_days_or_no_bars_is_not_known():
    moves = _moves(400, SLOPES)
    moves[:, 7] = np.nan  # a name with no bars at all
    moves[200:, 8] = np.nan  # a name whose bars stop
    found = market_sensitivity(moves, np.ones(moves.shape, dtype=bool))
    # Session t has t days with both moves (the first has none): known from MIN_DAYS on.
    assert np.isnan(found[:MIN_DAYS, 0]).all() and np.isfinite(found[MIN_DAYS:, 0]).all()
    assert np.isnan(found[:, 7]).all()
    # The window of session 199 + k still holds WINDOW - k of the name's days.
    last_known = 199 + (WINDOW - MIN_DAYS)
    assert np.isfinite(found[last_known, 8]) and np.isnan(found[last_known + 1 :, 8]).all()


def test_the_market_is_the_names_in_force_and_needs_five_of_them():
    moves = _moves(300, SLOPES)
    wild = moves.copy()
    wild[:, 0] = 0.5  # a name that is not a member moves the market of no one
    in_force = np.ones(moves.shape, dtype=bool)
    in_force[:, 0] = False
    assert np.allclose(market_moves(wild, in_force)[1:], moves[1:, 1:].mean(axis=1))
    few = np.zeros(moves.shape, dtype=bool)
    few[:, :4] = True
    assert np.isnan(market_moves(moves, few)).all()
    assert np.isnan(market_sensitivity(moves, few)).all()
    with pytest.raises(ValueError, match="sessions x names"):
        market_moves(moves, in_force[:, :5])


def test_a_market_that_does_not_move_says_nothing():
    moves = np.zeros((300, 6))  # every name flat: the market is flat
    assert np.isnan(market_sensitivity(moves, np.ones(moves.shape, dtype=bool))).all()
    with pytest.raises(ValueError, match="at least 2"):
        market_sensitivity(moves, np.ones(moves.shape, dtype=bool), window=1)


def _panel(closes: np.ndarray, *, first_observed: int, skip: dict[int, set[int]] | None = None):
    """A daily-history panel of made-up closes (sessions x names); ``skip``: for a
    name, the sessions it has no bar on."""
    sessions = _sessions(len(closes))
    names = []
    for index in range(closes.shape[1]):
        keep = [s for s in range(len(sessions)) if s not in (skip or {}).get(index, set())]
        names.append(
            build_history_bars(
                symbol=f"N{index:02d}",
                days=[sessions[s] for s in keep],
                close=closes[keep, index],
                volume=np.full(len(keep), 1_000.0),
                sessions=sessions,
                failures={},
            )
        )
    in_force = np.ones(closes.shape, dtype=bool)
    panel = build_history_panel(
        names=names, sessions=sessions, first_observed=first_observed, in_force=in_force
    )
    return panel, names, in_force


def test_daily_moves_are_close_over_close_and_none_across_a_missing_bar():
    rng = np.random.default_rng(5)
    closes = 100 * np.cumprod(1 + rng.normal(0, 0.01, (40, 6)), axis=0)
    _, names, _ = _panel(closes, first_observed=10, skip={2: {20}})
    moves = daily_moves(names, 40)
    assert np.isnan(moves[0]).all()
    assert moves[15, 3] == pytest.approx(closes[15, 3] / closes[14, 3] - 1)
    # No bar on session 20: no move into it, and none out of it.
    assert np.isnan(moves[20, 2]) and np.isnan(moves[21, 2]) and np.isfinite(moves[22, 2])
    with pytest.raises(ValueError, match="not laid on"):
        daily_moves(names, 41)


def test_the_residual_return_takes_off_the_market_at_the_names_own_sensitivity():
    moves = _moves(330, SLOPES[:12] / SLOPES[:12].mean(), seed=9)
    closes = 100 * np.cumprod(1 + np.nan_to_num(moves), axis=0)
    panel, names, in_force = _panel(closes, first_observed=WINDOW)
    slopes = market_sensitivity(daily_moves(names, len(closes)), in_force)
    grid = sensitivity_grid(slopes, WINDOW)
    assert grid.shape == panel.shape and np.array_equal(grid[:, 0, :], slopes[WINDOW:])

    for held in (1, 5):
        plain = forward_grid(panel, Horizon("sessions", held))
        assert plain.residual is None
        with_it = forward_grid(panel, Horizon("sessions", held), sensitivity=grid)
        # The same raw and excess returns; the market they imply, times the sensitivity.
        assert np.array_equal(with_it.raw, plain.raw, equal_nan=True)
        assert np.array_equal(with_it.excess, plain.excess, equal_nan=True)
        market = plain.raw - plain.excess
        assert np.allclose(with_it.residual, plain.raw - grid * market, equal_nan=True)
        # A name that takes more than the market's move keeps some of it in its excess
        # return and not in its residual: over the names, the residual varies less.
        seen = np.isfinite(with_it.residual)
        assert with_it.residual[seen].std() < 0.9 * plain.excess[seen].std()

    with pytest.raises(ValueError, match="one number per place"):
        forward_grid(panel, Horizon("sessions", 1), sensitivity=grid[1:])
