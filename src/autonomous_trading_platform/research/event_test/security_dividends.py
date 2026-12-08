"""The dividends of each security of a wider daily history: the provider's records
sorted to the securities that paid them (the wider bench, step 2c).

The 500's dividend dates (``dividend_dates.py``) are read a ticker at a time: a record
under a ticker is held against that ticker's own prices. The wider bench cannot do
that. Its prices are of *securities*, and a ticker is letters that pass from one
company to the next: the records under RBC are one company's to 2021 and another's
after. Whose a record is has to be worked out, and it cannot be worked out one record
at a time: on the whole of the worker's records, 77,947 of 89,662 steps fit two or
more dividends of their day (many companies go ex-dividend on a day, and a like amount
over a like price is common).

**Words.** A *ticker-day* is all the cash dividends under one ticker on one ex-date. A
security's *step row* is one of its bars that has a bar before it from the same
lookup; its ``part`` is how far its ratio stepped
(``dividend_dates.step_and_allowance``). The letters a security was *looked up under*
are the tickers its bars were asked under. A *stretch* is a run of a ticker's days
owned by one security.

**One test.** A ticker-day is held against a security's step row with the 500's own
arithmetic: it ``FITS`` when the step is the cash over the security's own close before
and that part can be told from rounding, is too ``SMALL`` when it agrees and cannot be
told, and ``MISSES`` otherwise. The cash is the day's records added, or the largest
one of them (a ticker-day can hold a record twice).

**The rule** (designed on the worker's records; research plan, "the sorting of records
to securities: the design look"):

1. *Per ticker, the owner over time is the path with the most points.* A ticker-day
   gives a security a point when it fits, takes one off when it misses, and says
   nothing when it is too small or the security has no bar. A change of owner costs
   ``CHANGE`` points, so one chance fit does not take a day out of another's run. A
   security looked up under the letters is ahead by a hair on a tie. A stretch runs
   from its owner's first fit to its last.
2. *Own letters first.* A step on a day the security's own looked-up letters have a
   dividend is explained by that record (as its own, or as another company's carried
   under the letters) and is not offered to other letters. Without this, funds paying
   like amounts on the same days owned each other's tickers.
3. *One ticker at a time.* A security's stretches are taken strongest first (letters
   it was looked up under; then a change of name on record; then the most fits), and
   one with more than ``MOST_SHARED`` of its fit days inside a stretch already taken
   is left out.
4. *Other letters need evidence*: a change of name on record from those letters to
   the security's, or ``FEWEST_FITS`` fits.

**Why a false step can be told at all.** The provider restates a security's closes
with the dividends filed under its ticker, whoever paid them, and it works each one's
ratio from the *payer's* price. So another company's dividend sits in a security's
restated closes at the payer's ratio, which is not the cash over the security's own
close: it misses, where the payer's own step fits.

**What a security's day is read as** (``read_security_dividends``), in the 500's words
and one more:

- ``confirmed``, ``too_small``, ``disagrees``: a record under letters the security
  holds that day, by the test. ``by_stretch`` says how it holds them: by a stretch, or
  only by having been looked up under them where no security owns the day.
- ``price_only``: a step of a dividend's size and no record of any kind under the
  security's letters that day.
- ``another_security``: a step up on a day a record under the security's letters is
  owned by another security. The dividend is the owner's; the step is carried
  falsely, and is what the adjusted prices have to lose.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, NamedTuple

import numpy as np

from autonomous_trading_platform.research.event_test.dividend_dates import (
    AMOUNT_TOLERANCE,
    CONFIRMED,
    DISAGREES,
    LARGEST_DIVIDEND_STEP,
    PRICE_ONLY,
    TELLS_FROM,
    TOO_SMALL,
    agrees,
    readable,
    step_and_allowance,
    tells,
)

ANOTHER_SECURITY = "another_security"
VERDICTS = (CONFIRMED, TOO_SMALL, DISAGREES, PRICE_ONLY, ANOTHER_SECURITY)
# The verdicts that are a dividend of the security.
DIVIDENDS = (CONFIRMED, PRICE_ONLY, TOO_SMALL)

# What a change of a ticker's owner must pay for, in ticker-days. Tried at 1, 3 and 4
# on the worker's records: 507, 84 and 143 of 83,779 owned ticker-days moved.
CHANGE = 2.0
# How far ahead a security looked up under the letters is, a fit.
LOOKED_UP_AHEAD = 0.01
# A stretch may share this many of its fit days with a stronger one of its security.
MOST_SHARED = 2
# Fits a stretch needs under letters its owner was not looked up under, when no change
# of name from those letters to the owner's is on record.
FEWEST_FITS = 3
# A step is a split's when what it leaves is the record's ratio within this part.
SPLIT_TOLERANCE = 0.02
# The most securities listed in a report.
LISTED = 50

# What a ticker-day is to a security.
NO_BAR, SMALL, FITS, MISSES = 0, 1, 2, 3
_VERDICT_OF = {FITS: CONFIRMED, SMALL: TOO_SMALL, MISSES: DISAGREES}
_STRENGTH = {FITS: 0, SMALL: 1, MISSES: 2}

# A day is counted from 1970-01-01 and a ticker by its place in the letters: a security
# and a day, or a security and a ticker, are one whole number.
DAY_BITS = 16
TICK_BITS = 20
_TICK_MASK = (1 << TICK_BITS) - 1
# Step rows worked out at a time.
_SLICE = 1 << 21
_EPOCH = date(1970, 1, 1)


@dataclass(frozen=True, eq=False)
class Steps:
    """The step rows of every security, in security then day order."""

    security: np.ndarray
    day: np.ndarray
    part: np.ndarray
    allowance: np.ndarray
    close_before: np.ndarray
    bars: int = 0
    # Bars whose two closes are not both readable prices.
    not_read: int = 0

    @property
    def key(self) -> np.ndarray:
        whole: np.ndarray = (self.security << DAY_BITS) | self.day
        return whole


@dataclass(frozen=True, eq=False)
class TickerDays:
    """The cash dividends as ticker-days, in ticker then day order."""

    tick: np.ndarray
    day: np.ndarray
    # The day's amounts added, and the largest one of them.
    cash: np.ndarray
    single: np.ndarray
    records: np.ndarray
    special: np.ndarray


class Stretch(NamedTuple):
    tick: int
    security: int
    looked_up: bool
    # A change of name from these letters to the security's is on record.
    on_record: bool
    first_day: int
    last_day: int
    fits: int
    # Its rows in ``Sorting``: every ticker-day of the ticker from the first fit to the
    # last.
    start: int
    stop: int


@dataclass(frozen=True, eq=False)
class Sorting:
    # A ticker-day's owner: a security id, or -1.
    owner: np.ndarray
    stretches: list[Stretch]
    # One row a candidate pair (a security and a ticker) and ticker-day of the ticker:
    # the security, the ticker-day, the security's step row that day (-1: none), what
    # the ticker-day is to it, and whether it was looked up under the ticker.
    row_security: np.ndarray
    row_group: np.ndarray
    row_step: np.ndarray
    row_code: np.ndarray
    row_looked_up: np.ndarray
    # A step row that fits some ticker-day of its day, under any letters.
    fits_any: np.ndarray
    # The letters each security was looked up under.
    looked_up: dict[int, set[int]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)


def _number(values: Any, kind: Any) -> np.ndarray:
    return np.asarray(values, dtype=kind)


def _ranges(first: np.ndarray, lengths: np.ndarray) -> np.ndarray:
    """``first[0], first[0] + 1, ... `` for ``lengths[0]`` places, then the next."""
    starts = np.cumsum(lengths) - lengths
    return np.repeat(first - starts, lengths) + np.arange(int(lengths.sum()), dtype=np.int64)


def security_steps(security: Any, day: Any, close: Any, adjusted: Any, lookup: Any) -> Steps:
    """The step rows of bars given in security then day order, one bar a security and
    day: ``close`` as traded, ``adjusted`` restated by the provider, ``lookup`` a number
    for the lookup the bar came from.

    A bar whose closes cannot be read is passed over, as ``price_steps`` passes it
    over. A step is not read across two lookups: each was restated on its own day, and
    the two ratios are not on one footing.

    Raises ValueError when the bars are not in that order or cannot be numbered.
    """
    security, day = _number(security, np.int64), _number(day, np.int64)
    close, adjusted = _number(close, np.float64), _number(adjusted, np.float64)
    lookup = _number(lookup, np.int64)
    if len(security) and (
        int(security.min()) < 0 or int(day.min()) < 0 or int(day.max()) >= 1 << DAY_BITS
    ):
        raise ValueError("a bar's security or day cannot be numbered")
    whole = (security << DAY_BITS) | day
    if len(whole) > 1 and not bool((np.diff(whole) > 0).all()):
        raise ValueError("the bars are not in security then day order, one bar a security and day")
    del whole
    # Some fourteen million bars on the worker: a column is not copied whole where a
    # place in it will do, and the arithmetic is done a slice at a time.
    kept = np.flatnonzero(readable(close, adjusted))
    of, asked = security[kept], lookup[kept]
    follows = (of[1:] == of[:-1]) & (asked[1:] == asked[:-1])
    del of, asked
    now, before = kept[1:][follows], kept[:-1][follows]
    read = len(kept)
    del kept, follows
    part, allowance, close_before = (np.empty(len(now)) for _ in range(3))
    for first in range(0, len(now), _SLICE):
        some = slice(first, first + _SLICE)
        close_before[some] = close[before[some]]
        part[some], allowance[some] = step_and_allowance(
            close[now[some]], adjusted[now[some]], close_before[some], adjusted[before[some]]
        )
    return Steps(
        security=security[now],
        day=day[now],
        part=part,
        allowance=allowance,
        close_before=close_before,
        bars=len(security),
        not_read=len(security) - read,
    )


def ticker_days(tick: Any, day: Any, cash: Any, special: Any) -> TickerDays:
    """The cash dividends, one a record, as ticker-days: the amounts of one ticker and
    ex-date added, special when any is.

    Raises ValueError when an amount is not a positive number, or a ticker or day
    cannot be numbered.
    """
    tick, day = _number(tick, np.int64), _number(day, np.int64)
    cash, special = _number(cash, np.float64), _number(special, bool)
    if not bool((np.isfinite(cash) & (cash > 0)).all()):
        raise ValueError("a dividend's amount is a positive number")
    if len(tick) and (
        int(tick.min()) < 0
        or int(tick.max()) > _TICK_MASK
        or int(day.min()) < 0
        or int(day.max()) >= 1 << DAY_BITS
    ):
        raise ValueError("a record's ticker or day cannot be numbered")
    if len(tick) == 0:
        none = np.empty(0, dtype=np.int64)
        return TickerDays(none, none, np.empty(0), np.empty(0), none, np.empty(0, dtype=bool))
    order = np.lexsort((day, tick))
    tick, day, cash, special = tick[order], day[order], cash[order], special[order]
    first = np.flatnonzero(
        np.concatenate(([True], (tick[1:] != tick[:-1]) | (day[1:] != day[:-1])))
    )
    return TickerDays(
        tick=tick[first],
        day=day[first],
        cash=np.add.reduceat(cash, first),
        single=np.maximum.reduceat(cash, first),
        records=np.diff(np.append(first, len(tick))),
        special=np.logical_or.reduceat(special, first),
    )


def judge(part: Any, allowance: Any, close_before: Any, cash: Any, single: Any) -> np.ndarray:
    """What a ticker-day is to a step row: ``FITS``, ``SMALL`` or ``MISSES``."""
    by_sum = np.asarray(cash / close_before)
    by_one = np.asarray(single / close_before)
    fits = (agrees(part, allowance, by_sum) & tells(by_sum, allowance)) | (
        agrees(part, allowance, by_one) & tells(by_one, allowance)
    )
    small = ~fits & agrees(part, allowance, by_sum) & ~tells(by_sum, allowance)
    said = np.full(np.shape(fits), MISSES, dtype=np.int8)
    said[small] = SMALL
    said[fits] = FITS
    return said


def segment(scores: np.ndarray, change: float) -> np.ndarray:
    """The owner of each ticker-day of one ticker: the path with the most points, a
    change of owner costing ``change``. ``scores`` is one row a candidate, and row 0 is
    no owner. A tie stays, and a tie at the end goes to the row numbered lower (no
    owner first)."""
    states, days = scores.shape
    best = scores[:, 0].copy()
    back = np.zeros((states, days), dtype=np.int32)
    index = np.arange(states, dtype=np.int32)
    for at in range(1, days):
        top = int(np.argmax(best))
        switch = best[top] - change
        stay = best >= switch
        back[:, at] = np.where(stay, index, top)
        best = np.where(stay, best, switch) + scores[:, at]
    path = np.empty(days, dtype=np.int32)
    path[-1] = int(np.argmax(best))
    for at in range(days - 1, 0, -1):
        path[at - 1] = back[path[at], at]
    return path


def _fits_of_each_day(steps: Steps, days: TickerDays) -> tuple[np.ndarray, np.ndarray]:
    """Every step row and ticker-day of one day that fit: their places."""
    # A fit's step is at least the amount less its tolerance and the allowance, and the
    # amount tells: no step row under this can fit anything.
    least = TELLS_FROM * (1.0 - AMOUNT_TOLERANCE) - 1.0
    could = np.flatnonzero(steps.part > least * steps.allowance)
    could = could[np.argsort(steps.day[could], kind="stable")]
    step_days = steps.day[could]
    by_day = np.argsort(days.day, kind="stable")
    record_days = days.day[by_day]
    found_steps: list[np.ndarray] = []
    found_groups: list[np.ndarray] = []
    for on in np.intersect1d(step_days, record_days).tolist():
        first, past = np.searchsorted(step_days, (on, on + 1))
        low, high = np.searchsorted(record_days, (on, on + 1))
        here, there = could[first:past], by_day[low:high]
        said = judge(
            steps.part[here][:, None],
            steps.allowance[here][:, None],
            steps.close_before[here][:, None],
            days.cash[there][None, :],
            days.single[there][None, :],
        )
        row, column = np.nonzero(said == FITS)
        found_steps.append(here[row])
        found_groups.append(there[column])
    if not found_steps:
        none = np.empty(0, dtype=np.int64)
        return none, none
    return np.concatenate(found_steps), np.concatenate(found_groups)


def sort_records(
    steps: Steps,
    days: TickerDays,
    looked_up: Iterable[tuple[int, int]],
    renames: Iterable[tuple[int, int]] = (),
    *,
    change: float = CHANGE,
) -> Sorting:
    """The owner of every ticker-day, by the rule above.

    ``looked_up``: (security, ticker) for every ticker a security's bars were asked
    under. ``renames``: (old ticker, new ticker) for every change of name on record.
    """
    groups = len(days.tick)
    letters: dict[int, set[int]] = defaultdict(set)
    for security, tick in looked_up:
        letters[int(security)].add(int(tick))
    own = np.array(
        sorted(
            {
                (security << TICK_BITS) | tick
                for security, ticks in letters.items()
                for tick in ticks
            }
        ),
        dtype=np.int64,
    )
    renamed: dict[int, set[int]] = defaultdict(set)
    for old, new in renames:
        renamed[int(old)].add(int(new))
    step_key = steps.key

    # Own letters first: every security and day its looked-up letters have a dividend.
    low = np.searchsorted(days.tick, own & _TICK_MASK, "left")
    lengths = np.searchsorted(days.tick, own & _TICK_MASK, "right") - low
    spoken = np.unique(
        (np.repeat(own >> TICK_BITS, lengths) << DAY_BITS) | days.day[_ranges(low, lengths)]
    )

    # The pairs worth a look: looked up, or two fits that are theirs to offer.
    fit_step, fit_group = _fits_of_each_day(steps, days)
    fit_pair = (steps.security[fit_step] << TICK_BITS) | days.tick[fit_group]
    offered_fit = np.isin(fit_pair, own) | ~np.isin(step_key[fit_step], spoken)
    others, times = np.unique(fit_pair[offered_fit & ~np.isin(fit_pair, own)], return_counts=True)
    pairs = np.union1d(others[times >= 2], own)
    pair_security, pair_tick = pairs >> TICK_BITS, pairs & _TICK_MASK
    pair_own = np.isin(pairs, own)
    fits_any = np.zeros(len(step_key), dtype=bool)
    fits_any[fit_step] = True
    counts = {
        "pairs_looked_up": len(own),
        "pairs_of_other_letters": int((~pair_own).sum()),
        "fits": len(fit_step),
        "fits_not_offered": int((~offered_fit).sum()),
    }
    del fit_step, fit_group, fit_pair, offered_fit, others, times

    # Each pair against every ticker-day of its ticker.
    low = np.searchsorted(days.tick, pair_tick, "left")
    lengths = np.searchsorted(days.tick, pair_tick, "right") - low
    starts = np.cumsum(lengths) - lengths
    row_pair = np.repeat(np.arange(len(pairs), dtype=np.int64), lengths)
    row_group = _ranges(low, lengths)
    row_key = (pair_security[row_pair] << DAY_BITS) | days.day[row_group]
    at = np.minimum(np.searchsorted(step_key, row_key), max(len(step_key) - 1, 0))
    has = step_key[at] == row_key if len(step_key) else np.zeros(len(row_key), dtype=bool)
    code = np.full(len(row_key), NO_BAR, dtype=np.int8)
    told = np.flatnonzero(has)
    code[told] = judge(
        steps.part[at[told]],
        steps.allowance[at[told]],
        steps.close_before[at[told]],
        days.cash[row_group[told]],
        days.single[row_group[told]],
    )
    row_own = pair_own[row_pair]
    offered = row_own | ~np.isin(row_key, spoken)
    fit_row = offered & (code == FITS)
    score = np.zeros(len(row_key))
    score[fit_row] = 1.0
    score[fit_row & row_own] = 1.0 + LOOKED_UP_AHEAD
    score[offered & (code == MISSES)] = -1.0

    # A ticker at a time: its candidates in security order, the path, the stretches.
    by_tick = np.argsort(pair_tick, kind="stable")
    edges = (
        np.flatnonzero(
            np.concatenate(([True], pair_tick[by_tick][1:] != pair_tick[by_tick][:-1], [True]))
        )
        if len(pairs)
        else np.empty(0, dtype=np.int64)
    )
    found: dict[int, list[Stretch]] = defaultdict(list)
    for edge in range(len(edges) - 1):
        block = by_tick[edges[edge] : edges[edge + 1]]
        length = int(lengths[block[0]])
        if length == 0:
            continue
        scores = np.zeros((len(block) + 1, length))
        for place, pair in enumerate(block.tolist(), start=1):
            scores[place] = score[starts[pair] : starts[pair] + length]
        path = segment(scores, change)
        first = 0
        while first < length:
            state, last = int(path[first]), first
            while last + 1 < length and path[last + 1] == state:
                last += 1
            if state:
                pair = int(block[state - 1])
                base = int(starts[pair])
                hits = np.flatnonzero(fit_row[base + first : base + last + 1])
                if len(hits):
                    start, stop = base + first + int(hits[0]), base + first + int(hits[-1]) + 1
                    security = int(pair_security[pair])
                    found[security].append(
                        Stretch(
                            tick=int(pair_tick[pair]),
                            security=security,
                            looked_up=bool(pair_own[pair]),
                            on_record=False,
                            first_day=int(days.day[row_group[start]]),
                            last_day=int(days.day[row_group[stop - 1]]),
                            fits=len(hits),
                            start=start,
                            stop=stop,
                        )
                    )
            first = last + 1

    # One ticker at a time, strongest first; other letters need evidence.
    kept: list[Stretch] = []
    shared = few = 0
    for security, theirs in found.items():
        names = letters.get(security, set()) | {stretch.tick for stretch in theirs}
        theirs = [
            stretch._replace(on_record=bool(renamed.get(stretch.tick, set()) & names))
            for stretch in theirs
        ]
        taken: list[Stretch] = []
        for stretch in sorted(
            theirs, key=lambda s: (not s.looked_up, not s.on_record, -s.fits, s.tick, s.first_day)
        ):
            mine = slice(stretch.start, stretch.stop)
            fit_days = days.day[row_group[mine]][fit_row[mine]]
            if any(
                int(((fit_days >= other.first_day) & (fit_days <= other.last_day)).sum())
                > MOST_SHARED
                for other in taken
            ):
                shared += 1
            elif not (stretch.looked_up or stretch.on_record) and stretch.fits < FEWEST_FITS:
                few += 1
            else:
                taken.append(stretch)
        kept.extend(taken)
    kept.sort(key=lambda s: (s.tick, s.first_day, s.security))
    owner = np.full(groups, -1, dtype=np.int64)
    for stretch in kept:
        owner[row_group[stretch.start : stretch.stop]] = stretch.security

    counts.update(
        {
            "stretches_found": sum(len(theirs) for theirs in found.values()),
            "left_out_inside_a_stronger": shared,
            "left_out_for_few_fits": few,
            "stretches": len(kept),
            "stretches_looked_up": sum(s.looked_up for s in kept),
            "stretches_on_record": sum(not s.looked_up and s.on_record for s in kept),
            "stretches_by_fits_alone": sum(not s.looked_up and not s.on_record for s in kept),
            "ticker_days_owned": int((owner >= 0).sum()),
        }
    )
    return Sorting(
        owner=owner,
        stretches=kept,
        row_security=pair_security[row_pair],
        row_group=row_group,
        row_step=np.where(has, at, -1),
        row_code=code,
        row_looked_up=row_own,
        fits_any=fits_any,
        looked_up=dict(letters),
        counts=counts,
    )


def read_security_dividends(
    steps: Steps,
    days: TickerDays,
    sorting: Sorting,
    *,
    splits: Iterable[tuple[int, int, float]] = (),
    other_days: Iterable[tuple[int, int]] = (),
) -> tuple[dict[str, list[Any]], dict[str, Any]]:
    """What each security's day is read as, and a report of what was found.

    ``splits``: (ticker, day, what a share's price is left as) for every split and
    stock dividend on record. ``other_days``: (ticker, day) of every record that is not
    a cash dividend, the splits among them.

    Returns the rows as columns, in security then day order, one row a security and
    day (a ticker is its number, -1 where there is none; an owner likewise), and the
    report's counts.
    """
    owner = sorting.owner
    step_key = steps.key
    held: dict[int, set[int]] = defaultdict(set)
    for security, ticks in sorting.looked_up.items():
        held[security] |= ticks
    for stretch in sorting.stretches:
        held[stretch.security].add(stretch.tick)
    letter_pairs = np.array(
        sorted(
            {(security << TICK_BITS) | tick for security, ticks in held.items() for tick in ticks}
        ),
        dtype=np.int64,
    )
    row_pair = (sorting.row_security << TICK_BITS) | days.tick[sorting.row_group]
    wanted = np.flatnonzero((sorting.row_code != NO_BAR) & np.isin(row_pair, letter_pairs))
    # Securities looked up under a ticker-day's letters that have a bar that day.
    holders = np.bincount(
        sorting.row_group[wanted][sorting.row_looked_up[wanted]], minlength=len(owner)
    )
    here_of: dict[int, list[tuple[int, int, bool]]] = defaultdict(list)
    for step, group, code, looked_up in zip(
        sorting.row_step[wanted].tolist(),
        sorting.row_group[wanted].tolist(),
        sorting.row_code[wanted].tolist(),
        sorting.row_looked_up[wanted].tolist(),
        strict=True,
    ):
        here_of[step].append((group, code, looked_up))

    split_at: dict[tuple[int, int], list[float]] = defaultdict(list)
    for tick, on, left in splits:
        split_at[int(tick), int(on)].append(float(left))
    other_at = {(int(tick), int(on)) for tick, on in other_days}
    split_like_down = 1.0 - 1.0 / (1.0 - LARGEST_DIVIDEND_STEP)

    def strongest(found: tuple[int, int, bool]) -> tuple[int, bool, int]:
        group, code, looked_up = found
        return _STRENGTH[code], not looked_up, group

    columns: dict[str, list[Any]] = {
        name: []
        for name in (
            "security_id",
            "day",
            "verdict",
            "tick",
            "by_stretch",
            "owner_id",
            "part",
            "allowance",
            "close_before",
            "cash",
            "records",
            "special",
        )
    }
    census: Counter[str] = Counter()
    by_stretch_count: Counter[str] = Counter()
    by_year: dict[int, Counter[str]] = defaultdict(Counter)
    false_steps: Counter[int] = Counter()
    owners_size = by_largest = price_only_fitting = two_holders = 0

    stepped_rows = np.flatnonzero(np.abs(steps.part) > steps.allowance)
    for at in sorted(set(stepped_rows.tolist()) | set(here_of)):
        security, on = int(steps.security[at]), int(steps.day[at])
        part, allowance = float(steps.part[at]), float(steps.allowance[at])
        close_before = float(steps.close_before[at])
        stepped = abs(part) > allowance
        here = here_of.get(at, [])
        names = held.get(security, set())
        mine = [found for found in here if owner[found[0]] == security]
        alone = [
            found for found in here if found[2] and owner[found[0]] < 0 and holders[found[0]] == 1
        ]
        verdict: str | None = None
        group = -1
        owned_by = -1
        in_stretch = False
        if mine:
            group, code, _ = min(mine, key=strongest)
            verdict, in_stretch = _VERDICT_OF[code], True
            what = f"stretch_{verdict}"
        elif stepped and any(
            abs((1.0 - part) / left - 1.0) <= SPLIT_TOLERANCE + allowance
            for tick in names
            for left in split_at.get((tick, on), ())
        ):
            what = "split_on_record"
        elif stepped and part > 0 and any(owner[found[0]] >= 0 for found in here):
            group = min(found[0] for found in here if owner[found[0]] >= 0)
            verdict, owned_by = ANOTHER_SECURITY, int(owner[group])
            what = ANOTHER_SECURITY
        elif alone:
            group, code, _ = min(alone, key=strongest)
            verdict = _VERDICT_OF[code]
            what = f"looked_up_{verdict}"
        elif here:
            if any(owner[found[0]] >= 0 for found in here):
                what = "anothers_and_no_step_up"
            else:
                what = "record_not_sorted"
                two_holders += any(holders[found[0]] > 1 for found in here if found[2])
        elif any((tick, on) in other_at for tick in names):
            what = "other_record"
        elif 0.0 < part < LARGEST_DIVIDEND_STEP:
            verdict = PRICE_ONLY
            what = PRICE_ONLY
            price_only_fitting += bool(sorting.fits_any[at])
        elif part >= LARGEST_DIVIDEND_STEP or part <= split_like_down:
            what = "split_like_no_record"
        else:
            what = "other_way"
        if stepped:
            census[what] += 1
        if verdict is None:
            continue

        cash: float | None = None
        records = 0
        special: bool | None = None
        if group >= 0:
            cash, records = float(days.cash[group]), int(days.records[group])
            special = bool(days.special[group])
            by_sum = cash / close_before
            if verdict == CONFIRMED and not (
                agrees(part, allowance, by_sum) and tells(by_sum, allowance)
            ):
                # The step is the largest record's, not the day's records added.
                cash = float(days.single[group])
                by_largest += 1
        if verdict == ANOTHER_SECURITY:
            false_steps[security] += 1
            theirs = int(np.searchsorted(step_key, (owned_by << DAY_BITS) | on))
            if theirs < len(step_key) and step_key[theirs] == (owned_by << DAY_BITS) | on:
                owners_size += bool(
                    abs(part - float(steps.part[theirs]))
                    <= allowance + float(steps.allowance[theirs])
                )
        by_stretch_count[verdict] += in_stretch
        by_year[date.fromordinal(_EPOCH.toordinal() + on).year][verdict] += 1
        for name, value in (
            ("security_id", security),
            ("day", on),
            ("verdict", verdict),
            ("tick", int(days.tick[group]) if group >= 0 else -1),
            ("by_stretch", in_stretch),
            ("owner_id", owned_by),
            ("part", part),
            ("allowance", allowance),
            ("close_before", close_before),
            ("cash", cash),
            ("records", records),
            ("special", special),
        ):
            columns[name].append(value)

    without_a_bar = sum(
        int((sorting.row_code[stretch.start : stretch.stop] == NO_BAR).sum())
        for stretch in sorting.stretches
    )
    verdicts = Counter(columns["verdict"])
    tickers_owned: dict[int, set[int]] = defaultdict(set)
    for stretch in sorting.stretches:
        tickers_owned[stretch.tick].add(stretch.security)
    owners = Counter(min(len(theirs), 3) for theirs in tickers_owned.values())
    report: dict[str, Any] = {
        "bars": steps.bars,
        "bars_not_read": steps.not_read,
        "step_rows": len(step_key),
        "steps": len(stepped_rows),
        "ticker_days": len(owner),
        "tickers": int(len(np.unique(days.tick))),
        **sorting.counts,
        "tickers_with_one_owner": owners[1],
        "tickers_with_two_owners": owners[2],
        "tickers_with_more_owners": owners[3],
        "owned_without_a_bar": without_a_bar,
        "rows": len(columns["verdict"]),
        **{name: verdicts[name] for name in VERDICTS},
        "by_stretch": {name: by_stretch_count[name] for name in (CONFIRMED, TOO_SMALL, DISAGREES)},
        "securities_with_rows": len(set(columns["security_id"])),
        "securities_with_dividends": len(
            {
                security
                for security, verdict in zip(
                    columns["security_id"], columns["verdict"], strict=True
                )
                if verdict in DIVIDENDS
            }
        ),
        "confirmed_by_the_largest_record": by_largest,
        "price_only_fitting_other_letters": price_only_fitting,
        "unowned_with_two_holders": two_holders,
        "false_step_securities": len(false_steps),
        "false_steps_of_the_owners_size": owners_size,
        "most_false_steps": [
            {"security_id": security, "steps": count}
            for security, count in sorted(
                false_steps.items(), key=lambda item: (-item[1], item[0])
            )[:LISTED]
        ],
        "steps_read_as": dict(sorted(census.items())),
        "by_year": [
            {"year": year, **{name: by_year[year][name] for name in VERDICTS}}
            for year in sorted(by_year)
        ],
    }
    return columns, report


def owner_steps(
    security: Any, day: Any, part: Any, allowance: Any, owner: Any, false: Any
) -> tuple[np.ndarray, np.ndarray]:
    """The payer's own step of the day, and the most rounding can leave there, for each
    row of the security dividends that is another security's step.

    The rows are a version's, in its order: security, then day, no security and day
    twice. ``owner`` is the security that paid (anything on the other rows), and
    ``false`` marks the rows that are another security's step. On every other row both
    are not a number, and so they are where the payer has no row of its own that day:
    none at all, or one that is another security's step too.

    Raises ValueError when a security and day is there twice or the rows are out of
    order.
    """
    ids, days = _number(security, np.int64), _number(day, np.int64)
    parts, allowances = _number(part, np.float64), _number(allowance, np.float64)
    owners, carried = _number(owner, np.int64), _number(false, bool)
    keys = (ids << DAY_BITS) | days
    if len(keys) > 1 and not bool((np.diff(keys) > 0).all()):
        raise ValueError("the rows are not one a security and day, in that order")
    owner_part = np.full(len(keys), np.nan)
    owner_allowance = np.full(len(keys), np.nan)
    rows = np.flatnonzero(carried)
    if len(rows):
        wanted = (owners[rows] << DAY_BITS) | days[rows]
        theirs = np.minimum(np.searchsorted(keys, wanted), len(keys) - 1)
        has = (keys[theirs] == wanted) & ~carried[theirs]
        owner_part[rows[has]] = parts[theirs[has]]
        owner_allowance[rows[has]] = allowances[theirs[has]]
    return owner_part, owner_allowance


def leaves_a_step(part: Any, allowance: Any, owner_part: Any, owner_allowance: Any) -> Any:
    """Whether another security's step is more than its payer's own step of that day, by
    more than rounding can leave in the two.

    Then the security went ex-dividend the same day: the payer's ratio is another's and
    the rest of the step is its own. One test for both readers of it: what the adjusted
    prices lose (``adjusted_pair.py``) and what is a dividend date
    (``security_dividend_dates.py``), so a price and a date cannot part. Never true
    where the payer's step is not a number.
    """
    with np.errstate(invalid="ignore"):
        return (
            (owner_part > 0.0)
            & (owner_part < part)
            & (part - owner_part > allowance + owner_allowance)
        )


def rest_of_a_step(part: Any, owner_part: Any) -> Any:
    """The part of the price a step takes once the payer's ratio is out of it."""
    return 1.0 - (1.0 - part) / (1.0 - owner_part)
