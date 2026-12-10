"""What a bench reads off its members' bars (the wider bench, step 2d): the days a
name is left out for, and the ends that are written off.

On the S&P 500 both are lists made by hand (``signal_screen/history.py``: ``LEFT_OUT``
and ``FAILURES``), a few names each, every one looked at. A bench of the wider history
holds thousands of securities, so both are rules here, and no day is judged by hand.

- **The bars a rule reads are the bars a test reads**: a bar with trades and a price
  (``bars_read``; ``history.build_history_bars`` reads no other). Every function below
  takes those bars alone, a security's bars together and in day order.
- **A day left out.** The adjusted close moves by ``MOVE`` or more from the security's
  bar before, either way, and that move stands ``APART`` or more from the move of the
  close as traded. It is the line the 500's list was drawn by (research plan, the
  design look of step 2d, point 8). A real split with a real move that day is on the
  line too and is left out with the false ones: it costs a few true days and cannot
  leave a false one in. Mine, said to the user on 2026-12-06.
- **An end written off.** A security's bars *end inside the window* when its last bar
  is more than ``END_SLACK_DAYS`` days before the window's last session. Such an end is
  written off when the adjusted close fell by ``FALL`` or more over the security's last
  ``LAST_BARS`` bars and the security was a member on the last rank day of its bars or
  on the one before (those two are the rank days a holding open at the end was entered
  under). A holding still open after its last bar has then lost everything; every
  other end keeps the last close. The user's, asked once with the names in hand on
  2026-12-09: "Total loss, by rule".

What the rule cannot tell: a company bought after a fall of half (its holders were
paid) is written off with the failures, and a failure after a smaller fall is not.

Pure arithmetic on arrays: no database, no files. Days are whole numbers (days since
1970-01-01), as in ``bench_members.py``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

# A day left out: the adjusted close moves this much or more, and stands this far or
# more from the move of the close as traded.
MOVE = 0.08
APART = 0.10
# An end written off: the fall of the adjusted close, over this many bars back from
# the last one.
FALL = 0.5
LAST_BARS = 63
# Bars end inside the window: the last one is more than this many days before the
# window's last session. A security that did not trade on the last few sessions has
# not ended.
END_SLACK_DAYS = 10


def bars_read(adjusted_close: np.ndarray, adjusted_volume: np.ndarray) -> np.ndarray:
    """For each bar: a test reads it. It has trades, and its price is a positive
    number."""
    price = np.asarray(adjusted_close, dtype=np.float64)
    traded = np.asarray(adjusted_volume, dtype=np.float64)
    if len(price) != len(traded):
        raise ValueError("the closes and the volumes are not the same length")
    with np.errstate(invalid="ignore"):
        return np.asarray((traded > 0) & np.isfinite(price) & (price > 0), dtype=bool)


def _in_order(security_id: np.ndarray, day: np.ndarray) -> None:
    """Raises ValueError unless each security's bars are together and in day order."""
    if len(security_id) != len(day):
        raise ValueError("the securities and the days are not the same length")
    if len(security_id) < 2:
        return
    new = security_id[1:] != security_id[:-1]
    if bool(np.any(~new & (day[1:] <= day[:-1]))):
        raise ValueError("a security's bars are not in day order, or one day is there twice")
    firsts = security_id[np.r_[True, new]]
    if len(np.unique(firsts)) != len(firsts):
        raise ValueError("a security's bars are not together")


def false_moves(
    security_id: np.ndarray,
    day: np.ndarray,
    close: np.ndarray,
    adjusted_close: np.ndarray,
    *,
    move: float = MOVE,
    apart: float = APART,
) -> np.ndarray:
    """For each bar: its day is left out. The adjusted close moved ``move`` or more
    from the security's bar before, and ``apart`` or more from the move of the close as
    traded. A security's first bar has no bar before and is never one.

    The rows: the bars a test reads, a security's together and in day order. Raises
    ValueError when they are not, or when a move cannot be worked out (a close that is
    not a positive number)."""
    ids = np.asarray(security_id, dtype=np.int64)
    days = np.asarray(day, dtype=np.int64)
    traded = np.asarray(close, dtype=np.float64)
    adjusted = np.asarray(adjusted_close, dtype=np.float64)
    if not len(ids) == len(traded) == len(adjusted):
        raise ValueError("the securities and the closes are not the same length")
    _in_order(ids, days)
    for prices in (traded, adjusted):
        with np.errstate(invalid="ignore"):
            if not bool((np.isfinite(prices) & (prices > 0)).all()):
                raise ValueError("a close is not a positive number")
    found = np.zeros(len(ids), dtype=bool)
    if len(ids) < 2:
        return found
    same = ids[1:] == ids[:-1]
    adjusted_move = adjusted[1:] / adjusted[:-1] - 1.0
    traded_move = traded[1:] / traded[:-1] - 1.0
    found[1:] = (
        same & (np.abs(adjusted_move) >= move) & (np.abs(adjusted_move - traded_move) >= apart)
    )
    return found


@dataclass(frozen=True)
class LastBars:
    """Each security's last bar: one entry a security, in the order of the bars."""

    security_id: np.ndarray
    # The day of the last bar.
    last_day: np.ndarray
    # The adjusted close on the last bar over the one ``back`` bars before, less one;
    # over the first bar when the security has fewer.
    change: np.ndarray


def last_bars(
    security_id: np.ndarray,
    day: np.ndarray,
    adjusted_close: np.ndarray,
    *,
    back: int = LAST_BARS,
) -> LastBars:
    """Where each security's bars end, and how far the adjusted close fell or rose
    over the last ``back`` bars.

    The rows: the bars a test reads, a security's together and in day order. Raises
    ValueError when they are not, or when a close is not a positive number."""
    if back < 1:
        raise ValueError("the bars looked back over are one or more")
    ids = np.asarray(security_id, dtype=np.int64)
    days = np.asarray(day, dtype=np.int64)
    adjusted = np.asarray(adjusted_close, dtype=np.float64)
    if len(ids) != len(adjusted):
        raise ValueError("the securities and the closes are not the same length")
    _in_order(ids, days)
    with np.errstate(invalid="ignore"):
        if not bool((np.isfinite(adjusted) & (adjusted > 0)).all()):
            raise ValueError("a close is not a positive number")
    if len(ids) == 0:
        nothing = np.zeros(0, dtype=np.int64)
        return LastBars(security_id=nothing, last_day=nothing, change=np.zeros(0))
    firsts = np.flatnonzero(np.r_[True, ids[1:] != ids[:-1]])
    lasts = np.r_[firsts[1:] - 1, len(ids) - 1]
    before = np.maximum(firsts, lasts - back)
    return LastBars(
        security_id=ids[lasts],
        last_day=days[lasts],
        change=adjusted[lasts] / adjusted[before] - 1.0,
    )


def written_off(
    ends: LastBars,
    spells: Mapping[int, Sequence[tuple[int, int | None]]],
    rank_days: np.ndarray,
    *,
    window_last: int,
    fall: float = FALL,
    end_slack_days: int = END_SLACK_DAYS,
) -> dict[int, int]:
    """The ends written off: each such security and the day of its last bar.

    ``spells``: each security's member spells (the rank day it came in, the rank day it
    left or ``None``), as ``bench_members.spells`` gives them. ``rank_days``: every rank
    day, rising. ``window_last``: the window's last session.

    Written off: the bars end inside the window, the adjusted close fell by ``fall`` or
    more over the last bars, and the security was a member on the last rank day on or
    before its last bar or on the rank day before that one."""
    if not 0 < fall <= 1:
        raise ValueError("a fall is a part of the price: more than nothing, at most all of it")
    if end_slack_days < 0:
        raise ValueError("the days of slack before the window's end are not negative")
    days = np.asarray(rank_days, dtype=np.int64)
    if len(days) > 1 and not bool((days[1:] > days[:-1]).all()):
        raise ValueError("the rank days are not rising")
    found: dict[int, int] = {}
    rows = zip(ends.security_id.tolist(), ends.last_day.tolist(), ends.change.tolist(), strict=True)
    for security, last, change in rows:
        if not last < window_last - end_slack_days:
            continue
        if not change <= -fall:
            continue
        at = int(np.searchsorted(days, last, side="right")) - 1
        asked = [int(days[index]) for index in (at, at - 1) if index >= 0]
        held = spells.get(security, ())
        if any(
            came_in <= on and (left is None or on < left) for on in asked for came_in, left in held
        ):
            found[security] = last
    return found
