"""Which months a company's results are expected in, from its own past announcements.

The earnings month (Lamont and Frazzini, 2007): a stock does better in the month it is
expected to announce its results in. "Expected" is worked out from the company's own
past, as the paper's "previous year" method does (its Table II), and is laid out as the
dividend month's prediction is (``predicted_month.py``), so the same test reads it.

- **A month** is a calendar month. An announcement belongs to the month of the first
  session it could be traded on (the earnings dates table's ``session``).
- **Expected** in a month: the company announced a year before it (``lags``: 12 months
  back), in the same calendar month.
- **Unless it has announced again already.** The published rule takes the expectation
  away from a company with an announcement in the month just before: it has moved its
  date, and counts as not expected. A month's holdings are decided here on the session
  before the last of the month before (``gap.month_books``), so that month is not over.
  What is read of it is what the decision could know: an announcement first traded on
  the decision's session or an earlier one. It was public before that session's close,
  so nothing later than the decision is read. An announcement on the month's last
  session is not seen, where the published rule would see it.
- **A regular announcer** in a month has exactly ``exactly`` (four) announcements in
  the ``months`` (twelve) months that end two before it. The paper's sample is the firms
  with exactly four in the twelve months before; these end two back, for the reason a
  payer's do. The comparison is among regular announcers: those results are expected of
  that month against those they are not. A company that also files a results form
  between its quarters has more than four, and is not counted.
- **Known.** As a dividend's: a month's prediction is known when every whole month it
  reads is covered by the dates.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

from .predicted_month import NEAREST_MONTH, PredictedMonths, month_number

# The published rule: results this month if the company announced twelve months ago.
LAGS: tuple[int, ...] = (12,)
# A regular announcer: this many announcements, and no other number,
EXACTLY = 4
# in this many months, the last of them two months back.
MONTHS = 12
# A month's holdings are decided this many sessions before its first
# (``gap.month_books``): entered at the last close before the month, decided a session
# earlier.
DECIDED_BEFORE = 2


def expected_months(
    dates: pd.DataFrame,
    symbols: Sequence[str],
    sessions: Sequence[date],
    *,
    lags: Sequence[int] = LAGS,
    months: int = MONTHS,
    exactly: int | None = EXACTLY,
    not_month_before: bool = True,
) -> PredictedMonths:
    """The months each of ``symbols`` announced in, is expected to announce in and is a
    regular announcer in.

    ``dates``: the earnings dates table (``symbol`` and ``session``, one row an
    announcement). ``sessions``: the history's sessions in order; its first month is the
    first month of the dates. ``exactly`` None counts a name with one announcement or
    more. In what comes back, ``paid`` is "announced in the month" and ``payer`` is "a
    regular announcer as the month is decided".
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
    if months < 1:
        raise ValueError("a regular announcer is looked for in at least one month")
    if exactly is not None and exactly < 1:
        raise ValueError("a regular announcer has at least one announcement")

    numbers = np.array([month_number(day) for day in sessions], dtype=np.int64)
    if (np.diff(numbers) < 0).any():
        raise ValueError("the sessions are not in order")
    first = int(numbers[0])
    span = np.arange(first, int(numbers[-1]) + 1, dtype=np.int64)
    count = len(span)
    session_month = numbers - first
    days = np.array(sessions, dtype="datetime64[D]")
    # The session each month is decided on; before the first session for a month that
    # starts too early to be decided at all.
    decided = np.searchsorted(session_month, np.arange(count), side="left") - DECIDED_BEFORE

    column = {symbol: index for index, symbol in enumerate(symbols)}
    announced = np.zeros((count, len(symbols)), dtype=np.int32)
    seen_before = np.zeros((count, len(symbols)), dtype=bool)
    for symbol, day in zip(dates["symbol"], dates["session"], strict=True):
        index = column.get(str(symbol))
        place = month_number(day) - first
        if index is None or not 0 <= place < count:
            continue
        announced[place, index] += 1
        after = place + 1
        if (
            after < count
            and decided[after] >= 0
            and np.datetime64(day, "D") <= days[decided[after]]
        ):
            seen_before[after, index] = True

    paid = announced > 0
    predicted = np.zeros_like(paid)
    for lag in back:
        if lag < count:
            predicted[lag:] |= paid[: count - lag]
    if not_month_before:
        predicted &= ~seen_before
    in_its_months = np.zeros_like(announced)
    for lag in range(NEAREST_MONTH, NEAREST_MONTH + months):
        if lag < count:
            in_its_months[lag:] += announced[: count - lag]
    regular = in_its_months > 0 if exactly is None else in_its_months == exactly
    # The furthest month read; the first month of the dates is never one of them.
    reach = max(back[-1], NEAREST_MONTH + months - 1)
    return PredictedMonths(
        months=span,
        session_month=session_month,
        paid=paid,
        predicted=predicted,
        payer=regular,
        known=np.arange(count) > reach,
    )
