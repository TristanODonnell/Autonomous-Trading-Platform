"""A long history of daily bars as the screen reads it (stage 2).

Stage 1 reads 5-minute bars of the names the platform trades. Its daily rows had 371
sessions of about 20 names and read "not enough data". Here the same engine is handed
years of daily bars of every index member, so rows on daily closes can be read and rows
that rank the names against each other have names to rank.

Everything below was fixed with the user on 2026-11-27, before any daily bar was pulled
(research plan, "Signal screen, stage 2").

- **The bar.** One per name per session: the close and the volume, both adjusted for
  splits, dividends and spin-offs by the provider. A spin-off that is not adjusted reads
  as a fall of a fifth in one day that no holder suffered, and a row that buys dips
  would fire on it. Adjusted closes make one continuous series, so the screen's
  arithmetic needs no split terms and no dividends beside it.
- **Not a bar.** A day with no trades. The feed fills the days of a halted name with its
  last price and a volume of zero (Signature Bank: 509 of them after its last trade),
  and a price that cannot be traded at is not one.
- **The decision.** One per bar. It reads the close of day D and trades at the name's
  close on the next session, D+1: the bars hold closes only, and a day's wait cannot
  flatter a row. A name with no bar on D+1 has no entry, and the decision is not counted.
- **The names.** A decision is counted when its name is an index member on the entry's
  session (the same rule as the 5-minute screen: in force on the entry's session). A
  name's bars from before it joined the index warm its indicators up and are not counted.
- **A name that stops trading.** A holding whose name has no bar on the exit's session
  is valued at the name's last close before it. That is about right for a takeover (the
  last price is close to the price paid) and for a day the feed has no trade. It is far
  too kind to a failure, so the failures are named below and a holding still open after
  a failure's last day is valued at nothing.
- **The horizons.** 1, 5, 10 and 21 sessions after the entry.
- **The halves.** A finding has to show in the first half of the observed sessions and
  in the second, each on its own (``reading_history.py``).
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from datetime import date

import numpy as np

from .bars import NameBars
from .indicators import IndicatorInput
from .panel import Decisions, Horizon, Panel, assemble_panel

HISTORY_HORIZONS: tuple[Horizon, ...] = (
    Horizon("sessions", 1),
    Horizon("sessions", 5),
    Horizon("sessions", 10),
    Horizon("sessions", 21),
)

# The halves a finding has to show on, in order.
HALVES = ("first_half", "second_half")

# Index members whose shares were worth nothing after their last day of trading, with
# that day. A holding still open after it has lost everything. Named with the user on
# 2026-11-27; each last day is the name's last bar with trades on the feed (checked on
# the worker box the same day). A takeover is not here: its last price is what holders
# were paid, near enough.
FAILURES: dict[str, date] = {
    "SIVB": date(2023, 3, 9),  # Silicon Valley Bank: halted 2023-03-10, closed that day
    "SBNY": date(2023, 3, 10),  # Signature Bank: closed 2023-03-12
    "FRC": date(2023, 4, 28),  # First Republic Bank: seized 2023-05-01
}


class HistoryBarsError(ValueError):
    """The bars of a name do not fit what was declared about it; nothing is built."""


def build_history_bars(
    *,
    symbol: str,
    days: Sequence[date],
    close: Sequence[float],
    volume: Sequence[float],
    sessions: Sequence[date],
    failures: Mapping[str, date] = FAILURES,
) -> NameBars:
    """One name's daily bars, in any order: the adjusted close and volume of each day.

    Not read: a bar on a day that is not one of ``sessions``, a bar with no trades, a
    bar whose close is not a positive number, and an earlier bar of a day given twice.

    Raises HistoryBarsError when a named failure has a bar with trades after the day it
    is said to have traded last: the declaration and the data disagree, and a holding
    cannot be written off on a day the name still traded.
    """
    day = np.asarray(days, dtype="datetime64[D]")
    price = np.asarray(close, dtype=float)
    traded = np.asarray(volume, dtype=float)
    if not len(day) == len(price) == len(traded):
        raise ValueError("days, close and volume must be the same length")
    handed = len(day)

    session_days = np.asarray(sessions, dtype="datetime64[D]")
    place = np.searchsorted(session_days, day)
    is_session = (place < len(session_days)) & (
        session_days[np.minimum(place, max(len(session_days) - 1, 0))] == day
        if len(session_days)
        else np.zeros(handed, dtype=bool)
    )
    with np.errstate(invalid="ignore"):
        read = is_session & (traded > 0) & np.isfinite(price) & (price > 0)
    day, price, traded, place = day[read], price[read], traded[read], place[read]
    # In day order; of two bars of one day the one handed in last is kept.
    order = np.argsort(place, kind="stable")
    day, price, traded, place = day[order], price[order], traded[order], place[order]
    keep = np.append(place[1:] != place[:-1], True) if len(place) else np.zeros(0, dtype=bool)
    day, price, traded, place = day[keep], price[keep], traded[keep], place[keep]

    worthless_after: int | None = None
    failed_on = failures.get(symbol)
    if failed_on is not None:
        after = day > np.datetime64(failed_on)
        if after.any():
            raise HistoryBarsError(
                f"{symbol} is named as a failure that last traded on {failed_on}, and has "
                f"a bar with trades on {day[after][0]}"
            )
        # The last session on or before that day.
        worthless_after = bisect_right(list(sessions), failed_on) - 1

    session_last_bar = np.full(len(sessions), -1, dtype=np.int64)
    session_last_bar[place] = np.arange(len(place))
    count = len(place)
    return NameBars(
        symbol=symbol,
        timestamps=day.astype("datetime64[ns]"),
        close=price,
        volume=traded,
        terms=np.ones(count),
        dividends_paid=np.zeros(count),
        session=place.astype(np.int64),
        slot=np.zeros(count, dtype=np.int64),
        session_last_bar=session_last_bar,
        bars_not_read=handed - count,
        holds_to_last_close=True,
        worthless_after=worthless_after,
    )


def history_decisions(bars: NameBars) -> Decisions:
    """One decision per bar: it reads the bar's close and trades at the name's close on
    the next session. No bar that session (or no next session loaded): no entry."""
    count = len(bars)
    sessions = len(bars.session_last_bar)
    following = bars.session + 1
    entry = np.full(count, -1, dtype=np.int64)
    if count:
        has_next = following < sessions
        entry[has_next] = bars.session_last_bar[following[has_next]]
    ones = np.ones(count)
    return Decisions(
        symbol=bars.symbol,
        indicator_input=IndicatorInput(
            close=bars.close,
            volume=bars.volume,
            terms=ones,
            traded_terms=ones,  # adjusted bars are in one set of share terms throughout
        ),
        session=bars.session,
        slot=np.zeros(count, dtype=np.int64),
        entry_bar=entry,
    )


def build_history_panel(
    *,
    names: Sequence[NameBars],
    sessions: Sequence[date],
    first_observed: int,
    in_force: np.ndarray,
) -> Panel:
    """The ``daily`` panel of a long history. ``in_force[session, name]``: the name is
    an index member that session (``members_in_force``)."""
    return assemble_panel(
        scale="daily",
        names=names,
        sessions=sessions,
        first_observed=first_observed,
        in_force=in_force,
        decisions=[history_decisions(name) for name in names],
        # One bar a session, and the entry is the next session's: its close.
        entries_at_close=True,
    )


def members_in_force(
    spells: Mapping[str, Sequence[tuple[date, date | None]]],
    symbols: Sequence[str],
    sessions: Sequence[date],
) -> np.ndarray:
    """``[session, name]``: the name is an index member on the session's day. A spell is
    (first day, the day the name left); the name is a member up to the day before it
    left, and a spell with no last day is still running."""
    days = np.asarray(sessions, dtype="datetime64[D]")
    table = np.zeros((len(sessions), len(symbols)), dtype=bool)
    for index, symbol in enumerate(symbols):
        for first, left in spells.get(symbol, ()):
            start = int(np.searchsorted(days, np.datetime64(first), side="left"))
            stop = (
                len(days)
                if left is None
                else int(np.searchsorted(days, np.datetime64(left), side="left"))
            )
            table[start:stop, index] = True
    return table


def halves(observed_sessions: int) -> dict[str, np.ndarray]:
    """The observed sessions cut in two, in order; an odd one out goes to the second."""
    index = np.arange(observed_sessions)
    cut = observed_sessions // 2
    return {HALVES[0]: index < cut, HALVES[1]: index >= cut}
