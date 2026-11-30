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

Added with the user on 2026-11-29 and 2026-11-30, after the bars were pulled and looked
at (research plan, "The SIP pull" and the library v3 board, decision 4):

- **Bars the provider has wrong.** On some days the adjusted close moves by something
  no holder saw (a spin-off's share ratio read as a reverse split, for one), and under
  some tickers sits another company's price. They are named in ``LEFT_OUT``. Taking the
  bar out does not help: the false move is between the day before and the day after and
  stays in the gap. So the *name* is not counted, from the first decision whose return
  could hold a listed bar until no look-back reads one any more
  (``left_out_sessions``). The bars themselves are read as they are.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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


@dataclass(frozen=True)
class LeftOut:
    """Bars of one ticker that are wrong in the provider's adjusted daily series: one
    day whose move is false (``first == last``), or a stretch of days. ``None`` for
    ``first``: from the first session there is; for ``last``: to the last."""

    symbol: str
    first: date | None
    last: date | None
    why: str

    def __post_init__(self) -> None:
        if not self.symbol or not self.why:
            raise ValueError("what is left out has a ticker and a reason")
        if self.first is not None and self.last is not None and self.first > self.last:
            raise ValueError(f"{self.symbol}: left out from {self.first} to {self.last}")


def _false_move(
    symbol: str, day: date, *, traded: float, adjusted: float, note: str = ""
) -> LeftOut:
    why = f"the adjusted close moves {adjusted:+.1%} on the day, the close as traded {traded:+.1%}"
    return LeftOut(symbol=symbol, first=day, last=day, why=f"{why}; {note}" if note else why)


# What is not counted in a long daily history. Found by read-only looks at the bars
# pulled on 2026-11-30 (research plan, "The SIP pull"; the scripts and what they printed
# are kept with the plan's other outputs). The adjustment is the provider's, whatever
# the feed: the three of these days the IEX history was looked at for (AIV twice, MMM)
# are wrong there too. So one list stands for a history of either feed.
#
# The line a day is listed by: its adjusted close moves 8% or more and stands 10 points
# or more from the move of the close as traded, and the day is not a plain split (ODFL
# 2020-03-25, 3 for 2, and TSLA 2020-08-31, 5 for 1, are on the line and right as they
# are). In the largest (TGNA, APTV, ARNC, UTX and RTX, WRK) the two moves stand in the
# ratio of a spin-off's shares, one new share for 3, 3, 4, 2 and 6 old ones, with the
# adjusted move the larger: by that reading the ratio was used as a reverse split.
LEFT_OUT: tuple[LeftOut, ...] = (
    # The thirteen days named with the user on 2026-11-29: each is in the return of a
    # counted decision.
    _false_move("TGNA", date(2017, 6, 1), traded=-0.353, adjusted=-0.784),
    _false_move("APTV", date(2017, 12, 5), traded=-0.149, adjusted=-0.716),
    _false_move("KDP", date(2018, 7, 10), traded=-0.821, adjusted=0.115),
    _false_move("EQT", date(2018, 11, 13), traded=-0.464, adjusted=-0.571),
    _false_move(
        "DWDP",
        date(2019, 6, 3),
        traded=1.493,
        adjusted=1.493,
        note="a 1-for-3 reverse split left in the series asked for as of the day before",
    ),
    _false_move("IR", date(2020, 3, 2), traded=0.000, adjusted=-0.117),
    _false_move("ARNC", date(2020, 4, 1), traded=-0.569, adjusted=-0.892),
    _false_move("UTX", date(2020, 4, 3), traded=-0.419, adjusted=-0.710),
    _false_move("AIV", date(2020, 11, 3), traded=-0.161, adjusted=0.513),
    _false_move("AIV", date(2020, 12, 15), traded=-0.875, adjusted=0.161),
    _false_move("FTI", date(2021, 2, 16), traded=-0.215, adjusted=0.120),
    _false_move("MMM", date(2024, 4, 1), traded=-0.114, adjusted=0.105),
    _false_move("FTV", date(2025, 6, 30), traded=-0.272, adjusted=0.087),
    # Five more by the same line, found on 2026-11-30 once the user had decided that a
    # name stays out until no look-back reads a listed day: no counted return holds
    # these, and a counted decision's look-back does.
    _false_move(
        "WRK", date(2016, 5, 16), traded=-0.069, adjusted=-0.845, note="in the year that warms up"
    ),
    _false_move(
        "XRX", date(2017, 1, 3), traded=-0.211, adjusted=0.198, note="the first session observed"
    ),
    _false_move(
        "DD", date(2019, 6, 3), traded=1.493, adjusted=0.178, note="its first day as a member again"
    ),
    _false_move(
        "TT", date(2020, 3, 2), traded=-0.221, adjusted=-0.114, note="the day before it is a member"
    ),
    _false_move(
        "RTX",
        date(2020, 4, 3),
        traded=-0.419,
        adjusted=-0.710,
        note="one series with UTX; its first day as a member",
    ),
    # Stretches, named with the user on 2026-11-29.
    LeftOut(
        "IR",
        date(2017, 5, 12),
        date(2020, 3, 2),
        "Gardner Denver's prices, which took the ticker in March 2020; the member then was "
        "Ingersoll-Rand, whose bars are under TT",
    ),
    LeftOut("DD", None, date(2017, 8, 31), "Dow Chemical's prices, not the old DuPont's"),
    LeftOut("ARNC", date(2020, 4, 1), None, "the new Arconic's prices from its first day"),
    LeftOut(
        "KORS",
        None,
        date(2018, 9, 18),
        "one series with CPRI, and both are members to this day: the company is counted "
        "once, as CPRI",
    ),
)


@dataclass(frozen=True)
class LeftOutSpan:
    """Where one entry of the list fell in a history: the sessions the name is not
    counted on, first and last (both included), as places in the sessions. ``None``:
    the history holds no bar of the ticker, or its sessions do not reach the entry."""

    entry: LeftOut
    first_session: int | None
    last_session: int | None


def left_out_sessions(
    entries: Sequence[LeftOut],
    names: Sequence[NameBars],
    sessions: Sequence[date],
    *,
    longest_hold: int,
    reach_bars: int,
    reach_sessions: int,
) -> tuple[np.ndarray, list[LeftOutSpan]]:
    """``[session, name]``: the name is not counted that session, and where each entry
    fell. A table of the same shape and meaning as ``members_in_force``, to be taken
    off it: a decision is counted by the session it trades on, and the market's move of
    a session is the mean move of the names counted on it.

    An entry covers the sessions ``a`` to ``b`` (one day: ``a == b``). Its closes, or
    the move into ``a`` and the move out of ``b``, are not to be read by anything
    counted. Three things read them, and the name is out for all three:

    - **A return.** A decision that trades on session ``e`` holds to ``e + h``, and its
      return is the close there over the close of ``e``. It reaches the entry when
      ``e + h >= a``: out from ``a - longest_hold``.
    - **A look-back.** A decision reads its own bar and the ``reach_bars`` bars of the
      name before it. The name's bars are counted, not the sessions: a name with days
      without a trade reaches further back in time. The last decision to read a bar of
      the entry is the one ``reach_bars`` bars after the name's last bar on or before
      ``b``, and it trades the session after: out to there.
    - **The sensitivity to the market.** It is fitted on the moves of
      ``reach_sessions`` sessions, the decision's own the last of them
      (``sensitivity.py``): out to ``b + reach_sessions + 1``.

    The name is out to the later of the last two. One session more than a single false
    move needs, so that one rule does for a day and for a stretch.

    Raises HistoryBarsError when an entry lies inside the sessions and names none of
    them: a day that is not a session is a slip in the list."""
    if longest_hold < 0 or reach_bars < 0 or reach_sessions < 0:
        raise ValueError("the hold and the two reaches are not negative")
    days = np.asarray(sessions, dtype="datetime64[D]")
    count = len(days)
    table = np.zeros((count, len(names)), dtype=bool)
    column = {name.symbol: index for index, name in enumerate(names)}
    spans: list[LeftOutSpan] = []
    for entry in entries:
        index = column.get(entry.symbol)
        first = (
            0
            if entry.first is None
            else int(np.searchsorted(days, np.datetime64(entry.first), side="left"))
        )
        last = (
            count - 1
            if entry.last is None
            else int(np.searchsorted(days, np.datetime64(entry.last), side="right")) - 1
        )
        if index is None or first >= count or last < 0:
            spans.append(LeftOutSpan(entry, None, None))
            continue
        if first > last:
            raise HistoryBarsError(
                f"{entry.symbol} is left out from {entry.first} to {entry.last}, and no "
                "session of the history is in that"
            )
        bars = names[index].session
        # The name's last bar on or before the entry's last session; -1: it has none.
        through = int(np.searchsorted(bars, last, side="right")) - 1
        stop = last + reach_sessions + 1
        if through >= 0:
            reads_it = through + reach_bars
            # Fewer bars than that after it: every later decision of the name reads it.
            stop = max(stop, count - 1 if reads_it >= len(bars) else int(bars[reads_it]) + 1)
        start, stop = max(first - longest_hold, 0), min(stop, count - 1)
        table[start : stop + 1, index] = True
        spans.append(LeftOutSpan(entry, start, stop))
    return table, spans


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
