"""The adjusted pair of a security's bars: an adjusted close and an adjusted volume
beside the bar as traded (the wider bench, step 2c, third part).

The provider restates the closes it is asked for under a ticker with every dividend
filed under those letters, whichever company held them, each at its *payer's* ratio.
The security dividends (``security_dividends.py``) say which of a security's steps are
another security's dividend. Here those steps are taken out, the answers of two lookups
are put on one footing, and a volume is restated for the splits that are kept.

**Words.** A bar's *factor* is its adjusted close over its close as traded. A *step* is
a change of the factor between a security's bar and its readable bar before. A step's
*ratio* is what it leaves of the earlier prices: just under one for a dividend, a half
for a split of two for one.

**The rule.**

- *Every bar's adjusted close is the provider's times a number.* The number is one where
  nothing is taken out: a security nothing is wrong with keeps the provider's closes to
  the last digit.
- *A false step is taken out by the paying security's ratio.* The provider multiplied
  every earlier close by it, so every earlier close is divided by it. Where the
  security's step is the owner's own step of that day within rounding, the security's
  own step is what is taken out, and the day is left exactly level. Where it is larger,
  the security paid a dividend of its own the same day: the owner's ratio is taken out
  and the rest of the step stays. The owner's ratio is its own step of that day.
- *Two lookups, one footing.* A security can be given its bars by two lookups, and each
  was restated on its own. At a join the earlier bars are rescaled by a day both lookups
  answered: the bar before the join as the later lookup gives it, else the join's bar as
  the earlier lookup gives it. With neither, the factor is taken as level across the
  join.
- *A bar whose closes cannot be read* takes the factor of the security's readable bar
  before it (after it, for the first bars). A security with no readable bar is left as
  traded.
- *The volume* is the volume as traded restated across the steps that are kept and are
  of a split's size (``LARGEST_DIVIDEND_STEP`` either way, past rounding) on a day the
  security dividends have no row for. It is not rounded to whole shares, so a day that
  traded never has none.

**What is left in, and counted.** A step of a quarter or more that the close as traded
does not show (it moves by under a tenth) is another ticker holder's split, a split
dated some sessions off, or something not looked into. No record says whose it is, so
it stays as the provider gave it, and the securities that have one are named.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, NamedTuple

import numpy as np

from autonomous_trading_platform.research.event_test.dividend_dates import (
    HALF_CENT,
    LARGEST_DIVIDEND_STEP,
    ROUNDING_SLACK,
    readable,
    step_and_allowance,
)
from autonomous_trading_platform.research.event_test.security_dividends import (
    DAY_BITS,
    leaves_a_step,
)

# A step is big when the factor grows or shrinks by this much (a quarter up, a fifth
# down: one is the other turned over).
BIG_STEP = 1.25
# The close as traded shows a step when it moves by this part or more that day.
PRICE_SHOWS = 0.10
# The provider's adjusted volume is whole shares: under this many the rounding alone
# is past the tolerance below, and the two volumes are not compared.
VOLUME_COMPARED_FROM = 100.0
VOLUME_TOLERANCE = 0.02
# A step named by the security dividends is the step read here to this much: the same
# arithmetic on the same bars.
_SAME_STEP = 1e-9


class FalseStep(NamedTuple):
    """A step the security dividends read as another security's dividend."""

    security: int
    day: int
    # The step as it was read, and the most rounding can leave there.
    part: float
    allowance: float
    # The owner's own step of that day; None where the owner has no row that day.
    owner_part: float | None = None
    owner_allowance: float | None = None


@dataclass(frozen=True, eq=False)
class Pair:
    """The adjusted pair of the bars given, in their order, and what was done."""

    adjusted_close: np.ndarray
    adjusted_volume: np.ndarray
    counts: dict[str, int] = field(default_factory=dict)
    # Security ids. ``changed``: an adjusted close is not the provider's.
    changed: set[int] = field(default_factory=set)
    with_false_steps: set[int] = field(default_factory=set)
    of_several_lookups: set[int] = field(default_factory=set)
    with_big_steps: set[int] = field(default_factory=set)
    as_traded: set[int] = field(default_factory=set)


def _number(values: Any, kind: Any) -> np.ndarray:
    return np.asarray(values, dtype=kind)


def _price(value: float) -> bool:
    """Whether an adjusted close can be read, as ``readable`` reads one."""
    return bool(np.isfinite(value)) and value > HALF_CENT


def adjusted_pair(
    security: Any,
    day: Any,
    close: Any,
    volume: Any,
    adjusted: Any,
    lookup: Any,
    *,
    false_steps: Iterable[FalseStep] = (),
    dividend_days: Any = (),
    asked: Callable[[int, int], float] | None = None,
    provider_volume: Any | None = None,
) -> Pair:
    """The adjusted pair of bars given in security then day order, one bar a security
    and day, whole securities.

    ``close`` and ``volume`` are as traded; ``adjusted`` is the provider's restated
    close of the bar's own lookup and day (not a number where there is none);
    ``lookup`` is a number for the lookup the bar came from. ``false_steps``: the steps
    of these securities that are another security's dividend. ``dividend_days``: every
    security and day the security dividends have a row for, as
    ``(security << DAY_BITS) | day``. ``asked(lookup, day)``: the restated close a
    lookup gave for a day, not a number where it gave none. ``provider_volume``: the
    provider's own adjusted volume of each bar, to be counted against.

    Raises ValueError when the bars are not in that order, when a bar as traded has no
    price or volume, or when a false step is not a step of these bars.
    """
    security, day = _number(security, np.int64), _number(day, np.int64)
    close, volume = _number(close, np.float64), _number(volume, np.float64)
    adjusted, lookup = _number(adjusted, np.float64), _number(lookup, np.int64)
    bars = len(security)
    if bars and (int(security.min()) < 0 or int(day.min()) < 0 or int(day.max()) >= 1 << DAY_BITS):
        raise ValueError("a bar's security or day cannot be numbered")
    whole = (security << DAY_BITS) | day
    if bars > 1 and not bool((np.diff(whole) > 0).all()):
        raise ValueError("the bars are not in security then day order, one bar a security and day")
    if not bool((np.isfinite(close) & (close > 0)).all()):
        raise ValueError("a bar as traded has no price")
    if not bool((np.isfinite(volume) & (volume >= 0)).all()):
        raise ValueError("a bar as traded has no volume")

    # Each bar's security: where its bars start, and where they are past.
    firsts = np.flatnonzero(np.concatenate(([True], security[1:] != security[:-1])))
    lengths = np.diff(np.concatenate((firsts, [bars])))
    start_of = np.repeat(firsts, lengths)
    past_of = np.repeat(firsts + lengths, lengths)

    ok = readable(close, adjusted)
    kept = np.flatnonzero(ok)
    follows = security[kept[1:]] == security[kept[:-1]]
    # Every readable bar with a readable bar of its security before it.
    now, before = kept[1:][follows], kept[:-1][follows]
    joined = lookup[now] != lookup[before]

    counts: dict[str, int] = {
        "bars": bars,
        "bars_without_adjusted": int(np.isnan(adjusted).sum()),
        "bars_not_read": bars - len(kept),
    }
    # What every bar before ``at`` of the security of ``at`` is multiplied by.
    events: list[tuple[int, float]] = []

    # ------------------------------------------------------------ the false steps
    with_false_steps: set[int] = set()
    level = leaving = 0
    for step in false_steps:
        wanted = (int(step.security) << DAY_BITS) | int(step.day)
        at = int(np.searchsorted(whole, wanted))
        place = int(np.searchsorted(now, at))
        if (
            at >= bars
            or whole[at] != wanted
            or place >= len(now)
            or now[place] != at
            or bool(joined[place])
        ):
            raise ValueError(
                f"security {step.security} has no step on day {step.day}: the security "
                "dividends were not sorted on these bars"
            )
        earlier = int(before[place])
        ratio = (adjusted[earlier] / close[earlier]) / (adjusted[at] / close[at])
        if abs((1.0 - ratio) - step.part) > _SAME_STEP:
            raise ValueError(
                f"security {step.security}, day {step.day}: the step is not the one the "
                "security dividends were sorted on"
            )
        if (
            step.owner_part is not None
            and step.owner_allowance is not None
            and bool(
                leaves_a_step(step.part, step.allowance, step.owner_part, step.owner_allowance)
            )
        ):
            # A dividend of its own the same day: the owner's ratio is out, the rest stays.
            ratio = 1.0 - step.owner_part
            leaving += 1
        else:
            level += 1
        events.append((at, 1.0 / ratio))
        with_false_steps.add(int(step.security))
    counts.update(
        false_steps=level + leaving,
        false_steps_level=level,
        false_steps_leaving_a_step=leaving,
    )

    # ------------------------------------------------------------ two lookups
    of_several: set[int] = set()
    by_later = by_earlier = by_level = differ = 0
    for place in np.flatnonzero(joined).tolist():
        earlier, at = int(before[place]), int(now[place])
        theirs = asked(int(lookup[at]), int(day[earlier])) if asked is not None else np.nan
        ours = asked(int(lookup[earlier]), int(day[at])) if asked is not None else np.nan
        # The earlier bars as the later lookup gives them, over as they are.
        one = float(theirs) / adjusted[earlier] if _price(float(theirs)) else None
        other = adjusted[at] / float(ours) if _price(float(ours)) else None
        if one is not None:
            scale = one
            by_later += 1
        elif other is not None:
            scale = other
            by_earlier += 1
        else:
            scale = (adjusted[at] / close[at]) / (adjusted[earlier] / close[earlier])
            by_level += 1
        if one is not None and other is not None:
            rounding = (
                ROUNDING_SLACK
                * HALF_CENT
                * (
                    1.0 / float(theirs)
                    + 1.0 / adjusted[earlier]
                    + 1.0 / float(ours)
                    + 1.0 / adjusted[at]
                )
            )
            differ += bool(abs(one / other - 1.0) > rounding + 1e-9)
        events.append((at, float(scale)))
        of_several.add(int(security[at]))
    counts.update(
        joins=by_later + by_earlier + by_level,
        joins_by_the_later_lookup=by_later,
        joins_by_the_earlier_lookup=by_earlier,
        joins_level=by_level,
        joins_views_differ=differ,
    )

    # ------------------------------------------------------------ the adjusted close
    times = np.ones(bars)
    for at, by in events:
        times[start_of[at] : at] *= by
    with np.errstate(invalid="ignore"):
        adjusted_close = np.where(ok, adjusted * times, np.nan)
    moved = ok & (times != 1.0)
    changed = set(np.unique(security[moved]).tolist())

    # A bar that is not readable: the factor of the readable bar before it in its
    # security, else of the first one after.
    places = np.arange(bars)
    last = np.maximum.accumulate(np.where(ok, places, -1)) if bars else places
    following = np.minimum.accumulate(np.where(ok, places, bars)[::-1])[::-1] if bars else places
    source = np.where(last >= start_of, last, np.where(following < past_of, following, -1))
    with np.errstate(invalid="ignore", divide="ignore"):
        factor = np.where(ok, adjusted_close / close, np.nan)
    held = np.where(source >= 0, factor[np.maximum(source, 0)], 1.0) if bars else factor
    filled = ~ok & (source >= 0)
    lone = ~ok & (source < 0)
    adjusted_close = np.where(ok, adjusted_close, close * held)
    counts.update(
        bars_factor_filled=int(filled.sum()),
        bars_left_as_traded=int(lone.sum()),
        bars_changed=int(moved.sum()),
    )

    # ------------------------------------------------------------ the steps kept
    with np.errstate(invalid="ignore", divide="ignore"):
        left = held[before] / held[now]
        _, allowance = step_and_allowance(
            close[now], adjusted[now], close[before], adjusted[before]
        )
    part = 1.0 - left
    stepped = np.abs(part) > allowance
    grew = 1.0 / left
    big = stepped & ((grew >= BIG_STEP) | (grew <= 1.0 / BIG_STEP))
    unshown = big & (np.abs(close[now] / close[before] - 1.0) < PRICE_SHOWS)
    counts["big_steps_no_price_shows"] = int(unshown.sum())

    # ------------------------------------------------------------ the volume
    paid = np.isin(whole[now], _number(dividend_days, np.int64))
    split_like_down = 1.0 - 1.0 / (1.0 - LARGEST_DIVIDEND_STEP)
    split = stepped & ~paid & ((part >= LARGEST_DIVIDEND_STEP) | (part <= split_like_down))
    shares = np.ones(bars)
    for place in np.flatnonzero(split).tolist():
        at = int(now[place])
        # A split of two for one halves the earlier prices and doubles the shares.
        shares[start_of[at] : at] *= float(grew[place])
    adjusted_volume = volume * shares
    counts.update(split_steps=int(split.sum()), bars_volume_restated=int((shares != 1.0).sum()))
    if provider_volume is not None:
        theirs_volume = _number(provider_volume, np.float64)
        traded = (volume > 0) & np.isfinite(theirs_volume)
        compared = traded & (theirs_volume >= VOLUME_COMPARED_FROM)
        with np.errstate(invalid="ignore"):
            same = compared & (
                np.abs(adjusted_volume - theirs_volume) <= VOLUME_TOLERANCE * theirs_volume
            )
        counts.update(
            traded_bars_provider_volume_zero=int((traded & (theirs_volume == 0)).sum()),
            volume_compared=int(compared.sum()),
            volume_as_the_providers=int(same.sum()),
        )

    return Pair(
        adjusted_close=adjusted_close,
        adjusted_volume=adjusted_volume,
        counts=counts,
        changed=changed,
        with_false_steps=with_false_steps,
        of_several_lookups=of_several,
        with_big_steps=set(np.unique(security[now[unshown]]).tolist()),
        as_traded=set(np.unique(security[lone]).tolist()),
    )
