"""How much of the market's move each name takes, from the past only.

The screen's ``excess`` return is the name's return less the mean return of the names in
force: it takes every name to move one for one with the market. Names do not. A name
that moves 1.5 times the market keeps half the market's move in its excess return, and a
row that picks such names (the most volatile, last month's losers) keeps it in every
firing at once. On the long daily history that is most of what luck is made of: 48
sessions of 2020 hold a third of the market's squared moves in nine years (research
plan, "The signal screen, library v2, on the SIP daily history").

The ``residual`` return takes off the market's move times the name's own sensitivity to
it (``panel.forward_grid``). The sensitivity of a name on a session is the slope of its
daily moves on the market's over the ``WINDOW`` sessions that end on that session: what
a decision reading that day's close could have worked out. Nothing after the session is
read.

- **A daily move**: the name's close over its close on the session before, less 1; none
  where the name has no bar on either.
- **The market's move**: the mean daily move of the names in force that session, as the
  market of ``panel.forward_grid`` is; none on a session with fewer than
  ``MIN_NAMES_FOR_MARKET`` of them.
- **Not known**: fewer than ``MIN_DAYS`` of the window's sessions have both moves, or
  the market did not move in them. The residual return of such a decision is not
  measured: no number is put in its place.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .bars import NameBars
from .panel import MIN_NAMES_FOR_MARKET

# Sessions the slope is taken over: a year.
WINDOW = 252
# Fewer sessions than this with both moves: the sensitivity is not known.
MIN_DAYS = 126


def daily_moves(names: Sequence[NameBars], sessions: int) -> np.ndarray:
    """``[session, name]``: each name's close over its close of the session before,
    less 1. NaN where the name has no bar on one of the two (and on the first session)."""
    moves = np.full((sessions, len(names)), np.nan)
    for index, name in enumerate(names):
        if len(name.session_last_bar) != sessions:
            raise ValueError(f"{name.symbol}: its bars are not laid on {sessions} sessions")
        last = name.session_last_bar
        close = np.where(last >= 0, name.restated_close[np.maximum(last, 0)], np.nan)
        moves[1:, index] = close[1:] / close[:-1] - 1.0
    return moves


def market_moves(moves: np.ndarray, in_force: np.ndarray) -> np.ndarray:
    """One number per session: the mean daily move of the names in force that session;
    NaN where fewer than ``MIN_NAMES_FOR_MARKET`` of them have one."""
    if in_force.shape != moves.shape:
        raise ValueError("in_force must be sessions x names, as the moves are")
    have = np.isfinite(moves) & in_force
    count = have.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(have, moves, 0.0).sum(axis=1) / count
    return np.where(count >= MIN_NAMES_FOR_MARKET, mean, np.nan)


def _over_window(x: np.ndarray, window: int) -> np.ndarray:
    """For each session, the sum of ``x`` over the ``window`` sessions ending on it."""
    sessions = x.shape[0]
    running = np.cumsum(np.concatenate([np.zeros_like(x[:1]), x], axis=0), axis=0)
    first = np.maximum(np.arange(1, sessions + 1) - window, 0)
    over: np.ndarray = running[1:] - running[first]
    return over


def market_sensitivity(
    moves: np.ndarray,
    in_force: np.ndarray,
    *,
    window: int = WINDOW,
    min_days: int = MIN_DAYS,
) -> np.ndarray:
    """``[session, name]``: the slope of the name's daily moves on the market's over the
    ``window`` sessions ending on that session (it included). NaN where not known."""
    if window < 2 or min_days < 2:
        raise ValueError("the window and the fewest days are at least 2")
    market = market_moves(moves, in_force)
    both = np.isfinite(moves) & np.isfinite(market)[:, None]
    own = np.where(both, moves, 0.0)
    other = np.where(both, market[:, None], 0.0)

    days = _over_window(both.astype(float), window)
    sum_own = _over_window(own, window)
    sum_other = _over_window(other, window)
    with np.errstate(invalid="ignore", divide="ignore"):
        together = _over_window(own * other, window) - sum_own * sum_other / days
        spread = _over_window(other * other, window) - sum_other * sum_other / days
        slope = together / spread
    # A market that did not move in the window says nothing: its spread is rounding.
    known = (days >= min_days) & (spread > 1e-12)
    return np.where(known, slope, np.nan)


def sensitivity_grid(sensitivity: np.ndarray, first_observed: int) -> np.ndarray:
    """The sensitivity of every decision of a daily panel, laid as its grids are
    (observed sessions x one slot x names): a decision reads its own session's."""
    return sensitivity[first_observed:, None, :]
