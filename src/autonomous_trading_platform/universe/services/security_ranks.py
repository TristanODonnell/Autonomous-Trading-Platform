"""Ranks of securities by a day's trading in dollars (the wider bench, step 2c).

On the first session of each calendar month, every security is ranked by its middle
day's trading in dollars (the median of close times volume, as traded) over the
sessions of the three calendar months before. Three things follow from that sentence:

- **Only days already past are read.** The window ends on the session before the rank
  day: the rank day's own bar is not in it. A rank is what could be known that morning.
- **A session with no bar is a day of nothing traded.** So a security needs a bar with
  volume on half of the window's sessions to have a rank at all, and on more than half
  when the window holds an odd number of them (the middle of an even number of days is
  the mean of the two middle ones): one listed a month ago has none yet, and one that
  stopped trading two months ago has none any more. The middle, not the mean: one day
  of heavy trading does not lift a quiet name.
- **Every rank is worked out.** Nothing here says how many names a bench holds or who
  is counted: a bench is cut from the ranks afterwards.

A month counts as one of the three before a rank day when the sessions given hold a day
of it: sessions that begin in the middle of a month make the first window that much
shorter.

Pure arithmetic on arrays: nothing is read or written here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Calendar months of sessions a rank reads.
MONTHS_BEFORE = 3


@dataclass(frozen=True)
class RankWindow:
    """A rank day and the sessions its ranks read: ``sessions[first:past]``. The rank
    day itself is ``sessions[past]``."""

    day: int
    first: int
    past: int

    @property
    def sessions(self) -> int:
        return self.past - self.first


def rank_windows(sessions: np.ndarray, months_before: int = MONTHS_BEFORE) -> list[RankWindow]:
    """The rank days of ``sessions`` (every session, as days since 1970, rising, each
    once) and the window each reads: the first session of each calendar month that has
    ``months_before`` calendar months of sessions before it."""
    if months_before < 1:
        raise ValueError("months_before must be at least 1")
    days = np.asarray(sessions, dtype=np.int64)
    if len(days) and not bool((np.diff(days) > 0).all()):
        raise ValueError("sessions must be rising, each once")
    months = days.astype("datetime64[D]").astype("datetime64[M]")
    firsts = np.flatnonzero(np.concatenate(([True], months[1:] != months[:-1])))
    return [
        RankWindow(
            day=int(days[firsts[at]]),
            first=int(firsts[at - months_before]),
            past=int(firsts[at]),
        )
        for at in range(months_before, len(firsts))
    ]


def middles(dollars: np.ndarray, window: RankWindow) -> np.ndarray:
    """Each security's middle day's trading over the window. ``dollars``: a row a
    security, a column a session, zero where the security has no bar."""
    return np.asarray(np.median(dollars[:, window.first : window.past], axis=1), dtype=np.float64)


def ranks(values: np.ndarray) -> np.ndarray:
    """1 for the largest value, 2 for the next; 0 for one that is not above zero. Of
    two equal values the one earlier in the array comes first."""
    held = np.asarray(values, dtype=np.float64)
    ranked = np.flatnonzero(held > 0)
    placed = ranked[np.lexsort((ranked, -held[ranked]))]
    found = np.zeros(len(held), dtype=np.int32)
    found[placed] = np.arange(1, len(placed) + 1, dtype=np.int32)
    return found
