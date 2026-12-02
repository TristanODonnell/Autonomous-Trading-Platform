"""A made-up market for the event test's tests: 90 quarterly payers on three cycles,
and ten names that never pay, over forty calendar months of weekdays.

Every name of cycle ``c`` goes ex-dividend on the tenth session of each month ``m`` with
``m % 3 == c``. So from the fifteenth month on, each month holds one cycle (30 names) a
dividend is predicted for and two (60 names) it is not, and every payer takes its turn
on both sides.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from autonomous_trading_platform.research.event_test.gap import Returns
from autonomous_trading_platform.research.event_test.predicted_month import predicted_months

SESSIONS = [day.date() for day in pd.bdate_range("2016-01-04", "2019-04-30")]
# For each session, the place of its calendar month (0 is January 2016).
MONTH = np.array([day.year * 12 + day.month - 1 for day in SESSIONS])
MONTH = MONTH - MONTH[0]
MONTHS = int(MONTH[-1]) + 1  # 40
FIRST_KNOWN = 14  # the first month whose prediction is known: March 2017
A_CYCLE = 30  # names on each of the three quarterly cycles
QUIET = 10  # names that never pay
SYMBOLS = [f"C{cycle}N{index:02d}" for cycle in range(3) for index in range(A_CYCLE)] + [
    f"Q{index:02d}" for index in range(QUIET)
]
# The cycle of each name; -1 for a name that never pays.
CYCLE = np.array([cycle for cycle in range(3) for _ in range(A_CYCLE)] + [-1] * QUIET)
# ``[session, name]``: the name is truly in a dividend month of its own.
IN_ITS_MONTH = (MONTH[:, None] % 3) == CYCLE[None, :]


def dividend_dates() -> pd.DataFrame:
    """The dividend dates table of the made-up market: every date confirmed."""
    rows = []
    for place in range(MONTHS):
        day = SESSIONS[int(np.flatnonzero(place == MONTH)[9])]
        rows += [
            (symbol, day, "confirmed", False)
            for symbol, cycle in zip(SYMBOLS, CYCLE, strict=True)
            if cycle == place % 3
        ]
    return pd.DataFrame(rows, columns=["symbol", "session", "verdict", "special"])


FOUND = predicted_months(dividend_dates(), SYMBOLS, SESSIONS)


def first_session(place: int) -> int:
    """The first session of the month at ``place``."""
    return int(np.flatnonzero(place == MONTH)[0])


def made_up_returns(*, seed: int = 0, drift: float = 0.0, noise: float = 0.01) -> Returns:
    """Moves of noise, and ``drift`` a session for a name in its dividend month. Every
    name is counted and has a bar every session, and moves one for one with the market."""
    rng = np.random.default_rng(seed)
    shape = (len(SESSIONS), len(SYMBOLS))
    moves = rng.normal(0.0, noise, shape) + drift * IN_ITS_MONTH
    moves[0] = np.nan
    return Returns(
        moves=moves,
        market=np.nanmean(moves, axis=1),
        sensitivity=np.ones(shape),
        in_force=np.ones(shape, dtype=bool),
        has_bar=np.ones(shape, dtype=bool),
    )


def with_a_month_not_counted(returns: Returns, place: int) -> Returns:
    """``returns`` with no move, over the month at ``place``, for the names a dividend is
    predicted for there. The month is held all the same, and none of its sessions is
    counted: the earnings month's case, where a basket is too thin in some months."""
    moves = returns.moves.copy()
    moves[np.ix_(np.flatnonzero(place == MONTH), np.flatnonzero(place % 3 == CYCLE))] = np.nan
    return replace(returns, moves=moves)


# How much of the market's move each name takes in ``price_frame``: 0.5 to 1.5.
SENSITIVITY = np.linspace(0.5, 1.5, len(SYMBOLS))


def price_frame(*, seed: int = 0, drift: float = 0.0) -> pd.DataFrame:
    """The made-up market as a daily history's rows (symbol, session, adjusted_close,
    adjusted_volume): each name moves ``SENSITIVITY`` times the market, plus noise of
    its own, plus ``drift`` a session in its dividend month."""
    rng = np.random.default_rng(seed)
    sessions, names = len(SESSIONS), len(SYMBOLS)
    market = rng.normal(0.0003, 0.01, sessions)
    moves = (
        market[:, None] * SENSITIVITY[None, :]
        + rng.normal(0.0, 0.01, (sessions, names))
        + drift * IN_ITS_MONTH
    )
    moves[0] = 0.0
    closes = 100.0 * np.cumprod(1.0 + moves, axis=0)
    return pd.DataFrame(
        {
            "symbol": np.repeat(SYMBOLS, sessions),
            "session": SESSIONS * names,
            "adjusted_close": closes.T.reshape(-1),
            "adjusted_volume": np.full(sessions * names, 5_000.0),
        }
    )
