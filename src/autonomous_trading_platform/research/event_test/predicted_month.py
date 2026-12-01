"""Which months a dividend is predicted in, from a name's own past ex-dates.

The dividend month (Hartzmark and Solomon, 2013): a stock does a little better in a
month it is expected to pay a dividend in. "Expected" is worked out from the name's own
past, and no announcement is read: a dividend is predicted in a calendar month when the
name went ex-dividend a fixed number of months before it (``LAGS``: 3, 6, 9 or 12, the
published rule as the idea's card declares it).

- **A month** is a calendar month. An ex-date on any day of it makes it a month the name
  paid in.
- **A payment** is a date the table reads as a dividend (``dividend_dates.DIVIDENDS``:
  confirmed, price only, too small). Not one whose record disagrees with the prices, and
  not a special dividend: a special says nothing about a schedule.
- **A payer** in a month is a name with a payment in one of the ``PAYER_MONTHS`` months
  that end two months before it. The comparison is among payers: the names a dividend
  is predicted for that month against the payers it is not predicted for.
- **Nothing near the month is read.** A month's holdings are decided on the session
  before the last of the month before (``gap.month_books``), so the month before is not
  over when they are decided. Every month read is at least two back: a lag under 2 is
  refused, and a payer's months end two back.
- **Known.** A month's prediction is known when every month it reads is covered by the
  dates. The first month of the dates may be cut short, so it is never one of them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from .dividend_dates import DIVIDENDS

# The published rule: a dividend this month if the name paid 3, 6, 9 or 12 months ago.
LAGS: tuple[int, ...] = (3, 6, 9, 12)
# A payer: a payment in one of this many months, the last of them two months back.
PAYER_MONTHS = 12
# The nearest month a prediction may read (module docstring).
NEAREST_MONTH = 2


def month_number(day: date) -> int:
    """One number a calendar month, a month apart for neighbours."""
    return day.year * 12 + (day.month - 1)


@dataclass(frozen=True)
class PredictedMonths:
    """What is known of each calendar month the sessions span, name by name."""

    # The months, in order, as ``month_number`` gives them.
    months: np.ndarray
    # For each session, the place of its month in ``months``.
    session_month: np.ndarray
    # ``[month, name]``: the name went ex-dividend in the month.
    paid: np.ndarray
    # ``[month, name]``: a dividend is predicted for the name in the month.
    predicted: np.ndarray
    # ``[month, name]``: the name is a payer as the month is decided.
    payer: np.ndarray
    # ``[month]``: every month the prediction reads is covered by the dates.
    known: np.ndarray


def predicted_months(
    dates: pd.DataFrame,
    symbols: Sequence[str],
    sessions: Sequence[date],
    *,
    lags: Sequence[int] = LAGS,
    payer_months: int = PAYER_MONTHS,
) -> PredictedMonths:
    """The months each of ``symbols`` paid in, is predicted to pay in and is a payer in.

    ``dates``: the dividend dates table (``symbol``, ``session``, ``verdict`` and, where
    it has one, ``special``). ``sessions``: the history's sessions in order; its first
    month is the first month of the dates.
    """
    if len(sessions) == 0:
        raise ValueError("there is no session to lay the months on")
    if len(set(symbols)) != len(symbols):
        raise ValueError("a ticker is named twice")
    back = sorted({int(lag) for lag in lags})
    if not back or back[0] < NEAREST_MONTH:
        raise ValueError(
            f"a prediction reads months at least {NEAREST_MONTH} back: the month before "
            "is not over when a month's holdings are decided"
        )
    if payer_months < 1:
        raise ValueError("a payer is looked for in at least one month")

    numbers = np.array([month_number(day) for day in sessions], dtype=np.int64)
    if (np.diff(numbers) < 0).any():
        raise ValueError("the sessions are not in order")
    first = int(numbers[0])
    months = np.arange(first, int(numbers[-1]) + 1, dtype=np.int64)
    count = len(months)

    column = {symbol: index for index, symbol in enumerate(symbols)}
    paid = np.zeros((count, len(symbols)), dtype=bool)
    used = dates[dates["verdict"].isin(DIVIDENDS)]
    if "special" in used.columns:
        # An array, not a list: an empty list would be read as "no columns".
        plain = np.array([value is not True and value != 1 for value in used["special"]], bool)
        used = used[plain]
    for symbol, day in zip(used["symbol"], used["session"], strict=True):
        index = column.get(str(symbol))
        place = month_number(day) - first
        if index is not None and 0 <= place < count:
            paid[place, index] = True

    predicted = np.zeros_like(paid)
    for lag in back:
        if lag < count:
            predicted[lag:] |= paid[: count - lag]
    payer = np.zeros_like(paid)
    for lag in range(NEAREST_MONTH, NEAREST_MONTH + payer_months):
        if lag < count:
            payer[lag:] |= paid[: count - lag]
    # The furthest month read; the first month of the dates is never one of them.
    reach = max(back[-1], NEAREST_MONTH + payer_months - 1)
    known = np.arange(count) > reach
    return PredictedMonths(
        months=months,
        session_month=numbers - first,
        paid=paid,
        predicted=predicted,
        payer=payer,
        known=known,
    )
