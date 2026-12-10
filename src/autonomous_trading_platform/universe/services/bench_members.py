"""Who is a member of a bench, rank day by rank day (the wider bench, step 2d).

A bench is cut from the security ranks (``security_ranks.py``): on each rank day, the
``top`` most traded securities among those that count. The rules, each from the design
look of 2026-12-06 (the research plan's entry "step 2d, a bench the tests read: the
design look"):

- **Who counts: US-style companies.** A security counts on a day when a company that
  counts is filing reports for it by then: the day lies between the first report the
  company filed under the security's letters and ``slack_days`` after the last. A
  company counts unless it files once a year (the proxy for a foreign company: the
  company list keeps no form, so how often is read from its reports' days) or carries
  an industry code that is left out (a commodity fund). A company too new to tell how
  often it files counts.
- **A bar on the rank day.** A rank reads the three months before its day, so a
  security bought out in June is still ranked on the first of July. Only a security
  with a bar on the rank day is counted. The caller says which rows have one.
- **A margin.** A member stays while it is within the first ``stay`` of those who
  count, and comes in only within the first ``top``: without it a security at the
  edge comes and goes month after month. So a bench holds somewhat more than ``top``.
- **A name of its own.** A test knows a security by its name, and two securities can
  end their days under the same letters.

**When a membership is known.** A rank reads the sessions before its rank day, and a
bar on the rank day is known at that day's close. A member's days are dated from the
rank day, as the ranks are. A test that enters at the close before a month's first
session therefore reads the membership of the rank day a month earlier: a month's lag,
and nothing it reads is unknown when it enters.

**What is not told.** A real company whose report files are not named by its ticker
does not count (the look found 4 to 8 such among the 1,000 most traded), and a new
listing counts only from its first report. How often a company files is read from all
of its reports, the later ones too: it is one answer for the company's whole life, not
what was known on a day. So a company that never has a stretch long enough counts for
as long as it files, and a foreign company that left within a year and a half of its
first report is in a bench (``OZON``, halted in February 2022). And one real company
is known to carry the commodity trusts' code (``GCAP``, a currency broker).

Days are numbers (days since 1970), as in the ranks. Pure arithmetic on arrays:
nothing is read or written here.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

# A company is filing for a security from its first report under the security's
# letters to this many days after its last (a company in distress stops filing long
# before its shares stop trading; the securities are made with the same slack).
SLACK_DAYS = 400
# How often a company files is told from a stretch of reports under one ticker's
# files at least this many days long (a year and a half).
SPAN_DAYS = 548
# A company whose best stretch holds this many reports a year or fewer files once a
# year. A company filing quarterly files four.
YEARLY_AT_MOST = 1.6
# Industry codes that are left out: 6221, the commodity trusts that report as
# companies do.
LEFT_OUT_CODES: tuple[str, ...] = ("6221",)
# A member stays while within the first ``top`` and this many percent more.
MARGIN_PERCENT = 20
# Between a security's letters and its number, in a name two securities would share.
NAME_SEPARATOR = "#"

_DAYS_A_YEAR = 365.25


def reports_a_year(
    first_filed: np.ndarray,
    last_filed: np.ndarray,
    filings: np.ndarray,
    *,
    span_days: int = SPAN_DAYS,
) -> np.ndarray:
    """Reports a year over each stretch of the company list (a row: a ticker and a
    company, the first and the last day of the reports under that ticker's files, and
    how many there are). NaN where the stretch is shorter than ``span_days``: too short
    to tell. ``filings`` reports are ``filings - 1`` gaps between reports."""
    if span_days < 1:
        raise ValueError("span_days must be at least 1")
    first = np.asarray(first_filed, dtype=np.float64)
    last = np.asarray(last_filed, dtype=np.float64)
    count = np.asarray(filings, dtype=np.float64)
    if not len(first) == len(last) == len(count):
        raise ValueError("the columns are not of one length")
    span = last - first
    if bool((span < 0).any()):
        raise ValueError("a last report is before its first")
    if bool((count < 1).any()):
        raise ValueError("a stretch holds a report or more")
    rate = np.full(len(span), np.nan)
    told = span >= span_days
    rate[told] = (count[told] - 1.0) / (span[told] / _DAYS_A_YEAR)
    return rate


@dataclass(frozen=True)
class Companies:
    """What the company list says of each company, by its number."""

    # The companies' numbers, rising, each once.
    cik: np.ndarray
    # A stretch of its reports is long enough to tell how often it files.
    told: np.ndarray
    # Told, and its best stretch holds ``yearly_at_most`` reports a year or fewer.
    once_a_year: np.ndarray
    # A row of it carries an industry code that is left out.
    coded: np.ndarray

    def counts(self, ciks: np.ndarray) -> np.ndarray:
        """Whether each of ``ciks`` is a company that counts: it does not file once a
        year and carries no code that is left out. One the list does not hold is an
        error: the list is not the one the securities were made from."""
        asked = np.asarray(ciks, dtype=np.int64)
        if not len(asked):
            return np.zeros(0, dtype=bool)
        if not len(self.cik):
            raise ValueError("a company asked for is not in the company list")
        at = np.minimum(np.searchsorted(self.cik, asked), len(self.cik) - 1)
        if not bool((self.cik[at] == asked).all()):
            raise ValueError("a company asked for is not in the company list")
        return np.asarray(~self.once_a_year[at] & ~self.coded[at], dtype=bool)


def kinds_of_companies(
    cik: np.ndarray,
    first_filed: np.ndarray,
    last_filed: np.ndarray,
    filings: np.ndarray,
    sic: Sequence[str | None],
    *,
    yearly_at_most: float = YEARLY_AT_MOST,
    span_days: int = SPAN_DAYS,
    left_out_codes: Sequence[str] = LEFT_OUT_CODES,
) -> Companies:
    """Each company of the company list (its rows as they are stored: a ticker and a
    company a row). How often a company files is its best stretch's rate: a company
    that filed quarterly under one ticker files quarterly, whatever a short or a thin
    stretch under another says."""
    numbers = np.asarray(cik, dtype=np.int64)
    rate = reports_a_year(first_filed, last_filed, filings, span_days=span_days)
    if not len(numbers) == len(rate) == len(sic):
        raise ValueError("the columns are not of one length")
    codes = {str(code).strip() for code in left_out_codes}
    coded = np.array(
        [value is not None and str(value).strip() in codes for value in sic], dtype=bool
    )
    order = np.argsort(numbers, kind="stable")
    found, starts = np.unique(numbers[order], return_index=True)
    if not len(found):
        none = np.zeros(0, dtype=bool)
        return Companies(cik=found, told=none, once_a_year=none, coded=none)
    # ``fmax`` passes over a stretch too short to tell; a company with none is NaN.
    best = np.fmax.reduceat(rate[order], starts)
    told = ~np.isnan(best)
    once_a_year = np.zeros(len(found), dtype=bool)
    once_a_year[told] = best[told] <= yearly_at_most
    return Companies(
        cik=found,
        told=told,
        once_a_year=once_a_year,
        coded=np.logical_or.reduceat(coded[order], starts),
    )


def _day_slices(rank_day: np.ndarray) -> list[tuple[int, int, int]]:
    """(the rank day, its first row, the row past its last) of rows held a rank day
    after another."""
    if len(rank_day) and bool((np.diff(rank_day) < 0).any()):
        raise ValueError("the rows are not a rank day after another")
    days, starts = np.unique(rank_day, return_index=True)
    stops = np.append(starts[1:], len(rank_day))
    return [
        (int(day), int(first), int(past))
        for day, first, past in zip(days, starts, stops, strict=True)
    ]


def filing_by_the_day(
    rank_day: np.ndarray,
    security_id: np.ndarray,
    owner_security: np.ndarray,
    owner_first_filed: np.ndarray,
    owner_last_filed: np.ndarray,
    owner_counts: np.ndarray,
    *,
    slack_days: int = SLACK_DAYS,
) -> np.ndarray:
    """For each row of the ranks (a rank day after another): a company that counts is
    filing for the security by the rank day. An owner is a row of four: the security,
    the first and the last day of the company's reports for it, and whether the company
    counts (``Companies.counts``). A security with no owner has none."""
    if slack_days < 0:
        raise ValueError("slack_days must not be negative")
    days = np.asarray(rank_day, dtype=np.int64)
    ids = np.asarray(security_id, dtype=np.int64)
    of = np.asarray(owner_security, dtype=np.int64)
    first = np.asarray(owner_first_filed, dtype=np.int64)
    last = np.asarray(owner_last_filed, dtype=np.int64)
    counts = np.asarray(owner_counts, dtype=bool)
    if len(days) != len(ids):
        raise ValueError("the rank rows are not of one length")
    if not len(of) == len(first) == len(last) == len(counts):
        raise ValueError("the owners' columns are not of one length")
    found = np.zeros(len(days), dtype=bool)
    if not len(days) or not len(of):
        return found
    size = int(max(ids.max(), of.max())) + 1
    for on, start, past in _day_slices(days):
        filing = counts & (first <= on) & (on <= last + slack_days)
        by_security = np.zeros(size, dtype=bool)
        by_security[of[filing]] = True
        found[start:past] = by_security[ids[start:past]]
    return found


def stay_within(top: int, margin_percent: int = MARGIN_PERCENT) -> int:
    """How many of those who count a member may stay within: ``top`` and the margin,
    in whole numbers."""
    if top < 1:
        raise ValueError("top must be at least 1")
    if margin_percent < 0:
        raise ValueError("margin_percent must not be negative")
    return top + top * margin_percent // 100


def members(
    rank_day: np.ndarray,
    security_id: np.ndarray,
    rank: np.ndarray,
    counted: np.ndarray,
    *,
    top: int,
    stay: int,
) -> np.ndarray:
    """For each row of the ranks (a rank day after another, a day's rows by rising
    rank): the security is a member of the bench on the rank day.

    ``counted``: the row's security counts that day (a company that counts is filing
    for it, and it has a bar on the day). A security's place is its place among the
    day's counted rows. It is a member when its place is within the first ``top``, or
    within the first ``stay`` and it was a member on the rank day before. One that is
    not counted, or has no rank, on a day is no member that day, and comes back only
    within the first ``top``."""
    if top < 1:
        raise ValueError("top must be at least 1")
    if stay < top:
        raise ValueError("stay must not be less than top")
    days = np.asarray(rank_day, dtype=np.int64)
    ids = np.asarray(security_id, dtype=np.int64)
    places = np.asarray(rank, dtype=np.int64)
    counts = np.asarray(counted, dtype=bool)
    if not len(days) == len(ids) == len(places) == len(counts):
        raise ValueError("the rank rows are not of one length")
    found = np.zeros(len(days), dtype=bool)
    if not len(days):
        return found
    if bool((ids < 0).any()):
        raise ValueError("a security's number is negative")
    before = np.zeros(int(ids.max()) + 1, dtype=bool)
    for _on, start, past in _day_slices(days):
        day_ids = ids[start:past]
        if bool((np.diff(places[start:past]) <= 0).any()):
            raise ValueError("a day's rows are not by rising rank")
        if len(np.unique(day_ids)) != len(day_ids):
            raise ValueError("a security is ranked twice on a day")
        counted_now = counts[start:past]
        place = np.cumsum(counted_now) - 1
        now = counted_now & ((place < top) | (before[day_ids] & (place < stay)))
        found[start:past] = now
        before[:] = False
        before[day_ids[now]] = True
    return found


def spells(
    rank_day: np.ndarray, security_id: np.ndarray, member: np.ndarray
) -> dict[int, list[tuple[int, int | None]]]:
    """Each member's days, by security: (the rank day it came in, the rank day it
    left), oldest first; no last day when it is a member on the last rank day. The
    shape a test reads an index's member days in: a member up to the day before it
    left. A security that was never a member is not in the answer."""
    days = np.asarray(rank_day, dtype=np.int64)
    ids = np.asarray(security_id, dtype=np.int64)
    inside = np.asarray(member, dtype=bool)
    if not len(days) == len(ids) == len(inside):
        raise ValueError("the rank rows are not of one length")
    every_day = np.unique(days)
    at = np.searchsorted(every_day, days[inside])
    who = ids[inside]
    order = np.lexsort((at, who))
    at, who = at[order], who[order]
    found: dict[int, list[tuple[int, int | None]]] = {}
    if not len(who):
        return found
    if bool(((who[1:] == who[:-1]) & (at[1:] == at[:-1])).any()):
        raise ValueError("a security is a member twice on a day")
    # A stretch begins where the security changes or a rank day is passed over.
    begins = np.flatnonzero(np.r_[True, (who[1:] != who[:-1]) | (at[1:] != at[:-1] + 1)])
    ends = np.r_[begins[1:] - 1, len(who) - 1]
    for begin, end in zip(begins.tolist(), ends.tolist(), strict=True):
        after = int(at[end]) + 1
        left = int(every_day[after]) if after < len(every_day) else None
        found.setdefault(int(who[begin]), []).append((int(every_day[at[begin]]), left))
    return found


def last_letters(pieces: Sequence[tuple[int, str]]) -> str:
    """The letters a security traded under last: of its pieces, each (its last
    session, its letters), the one that ends last."""
    if not pieces:
        raise ValueError("a security has a piece or more")
    return max(pieces)[1]


def names(security_id: Sequence[int], letters: Sequence[str]) -> list[str]:
    """A name of its own for each security: its letters, and its number after them
    where another security has the same letters. Give it every security of a version,
    not a bench's alone: a security then has one name in every bench cut from it.
    A name is a label: nothing is decided by it."""
    if len(security_id) != len(letters):
        raise ValueError("a security has letters, and letters a security")
    if len(set(security_id)) != len(security_id):
        raise ValueError("a security is named twice")
    for held in letters:
        if not held or NAME_SEPARATOR in held:
            raise ValueError(f"letters are not empty and hold no {NAME_SEPARATOR!r}: {held!r}")
    shared = Counter(letters)
    return [
        held if shared[held] == 1 else f"{held}{NAME_SEPARATOR}{number}"
        for number, held in zip(security_id, letters, strict=True)
    ]
