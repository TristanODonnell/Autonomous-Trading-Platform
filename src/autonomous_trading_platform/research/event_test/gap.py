"""The gap between two baskets of names, day by day, and what luck makes of it.

The first use is the dividend month (``predicted_month.py``): each calendar month the
payers are split into those a dividend is predicted for (``on``) and the rest (``off``).
The gap of a day is the mean return of the first less the mean return of the second.
Over a year every payer sits on both sides, so a name that simply does well cancels;
what is left is the month.

- **The holdings of a month** are decided on the session before the last of the month
  before, entered at that month's last close and held to the month's last close: the
  screen's rule, a close read and the next close traded at (``month_books``). A name is
  held when it is a payer, is counted on the entry's session (an index member, not left
  out for wrong bars), has a bar to trade at, and has a known sensitivity to the market.
- **The return** of a holding on a day is the name's move less the market's move times
  the sensitivity it was entered with (the screen's residual return, ``sensitivity.py``).
  A basket's return is the mean over its names with a move that day, each counting the
  same: a name with no bar that day adds nothing and takes nothing.
- **A day is counted** when both baskets hold at least ``MIN_BASKET`` names with a move.
- **The edge** is the mean gap over the days counted, a session.
- **Luck** is the screen's: the signs of whole weeks flipped (``statistics.py``). The
  gap of a day is one part, no two parts share a day, and a block is five counted
  sessions in a row. The draws read the size of each week's gap and never its sign, so
  what a run could see (``reach.reach_of``) is known before its edge is read.

**The placebo** (``placebo_of``): every payer's predicted months handed to another
payer. Each month still splits the same payers into two baskets of about the same
sizes, and no name's months are its own. If dividends do move prices in their month,
both placebo baskets hold the same share of names truly in theirs, so the placebo's gap
is still luck alone. A known drift planted on a placebo's first basket has to be found
as often as the arithmetic of the reach says (``planted_check``). A run is rehearsed on
one placebo of its own (``one_placebo``): the same bars, and no result of the idea.

**What holding the gap costs** follows from who is held alone: the part of each basket
that is traded at a month's turn (``traded_at_turns``), times the cost of a trade.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from autonomous_trading_platform.research.signal_screen.panel import WRITTEN_OFF
from autonomous_trading_platform.research.signal_screen.reach import (
    PLANT_MULTIPLES,
    Reach,
    found_share,
    moved_to_other_names,
    reach_of,
)
from autonomous_trading_platform.research.signal_screen.statistics import (
    FLIP_BLOCK_SESSIONS,
    MIN_FLIP_BLOCKS,
    flip_signs,
    p_value_of,
)

from .predicted_month import PredictedMonths

# A day is counted when each basket holds at least this many names with a move.
MIN_BASKET = 20
# The stream of the seed the placebos are drawn from.
_PLACEBO_STREAM = 2
# The stream of the one placebo a run is rehearsed on: not one of the planted check's.
_REHEARSAL_STREAM = 3


@dataclass(frozen=True)
class Returns:
    """What a gap is measured on. Each ``[session, name]`` but the market's move."""

    # Each name's close over its close of the session before, less 1; NaN where it has
    # no bar on one of the two. A named failure's first session after its last is -1.
    moves: np.ndarray
    # ``[session]``: the mean move of the names counted that session.
    market: np.ndarray
    # The slope of the name's moves on the market's, as known at the session's close.
    sensitivity: np.ndarray
    # The name is counted that session: an index member, and not left out.
    in_force: np.ndarray
    # The name has a bar with trades that session.
    has_bar: np.ndarray

    def __post_init__(self) -> None:
        shape = self.moves.shape
        if len(shape) != 2:
            raise ValueError("the moves are sessions x names")
        for name in ("sensitivity", "in_force", "has_bar"):
            if getattr(self, name).shape != shape:
                raise ValueError(f"{name} must be sessions x names, as the moves are")
        if self.market.shape != shape[:1]:
            raise ValueError("the market has one move a session")


def written_off(moves: np.ndarray, worthless_after: Sequence[int | None]) -> np.ndarray:
    """The moves with a failure's loss in: on the first session after a named failure
    last traded, a holding in it loses everything (``panel.WRITTEN_OFF``)."""
    if len(worthless_after) != moves.shape[1]:
        raise ValueError("one last session a name, or None")
    out = moves.copy()
    for index, last in enumerate(worthless_after):
        if last is not None and 0 <= last + 1 < len(out):
            out[last + 1, index] = WRITTEN_OFF
    return out


@dataclass(frozen=True)
class Books:
    """Who is held, laid on the sessions."""

    # ``[session, name]``: held that session, a dividend predicted for its month.
    on: np.ndarray
    # ``[session, name]``: held that session, a payer with none predicted.
    off: np.ndarray
    # The sensitivity each holding was entered with; NaN where the name is not held.
    sensitivity: np.ndarray
    # The months with holdings (places in ``PredictedMonths.months``), and the names
    # entered on each side of each.
    months: tuple[int, ...]
    on_names: tuple[int, ...]
    off_names: tuple[int, ...]


def _months_to_hold(found: PredictedMonths, returns: Returns) -> list[tuple[int, int, int]]:
    """(the month's place, its first session, the session after its last) for every
    month that can be held: its prediction known, a session in it, and two sessions
    before it to decide and to enter on."""
    sessions, names = returns.moves.shape
    if found.session_month.shape != (sessions,) or found.predicted.shape[1] != names:
        raise ValueError("the months are not laid on these sessions and names")
    places = np.arange(len(found.months))
    starts = np.searchsorted(found.session_month, places, side="left")
    stops = np.searchsorted(found.session_month, places, side="right")
    return [
        (int(place), int(starts[place]), int(stops[place]))
        for place in places
        if found.known[place] and starts[place] != stops[place] and starts[place] >= 2
    ]


def why_not_held(found: PredictedMonths, returns: Returns, members: np.ndarray) -> dict[str, int]:
    """Of the payers that are index members on a month's entry, summed over the months:
    how many are held, and what kept the others out. ``members[session, name]``: an
    index member that session, left out or not."""
    if members.shape != returns.moves.shape:
        raise ValueError("members must be sessions x names, as the moves are")
    counts = {"payers": 0, "left_out": 0, "no_bar_at_entry": 0, "no_sensitivity": 0, "held": 0}
    for place, first, _stop in _months_to_hold(found, returns):
        payers = found.payer[place] & members[first - 1]
        counted = payers & returns.in_force[first - 1]
        traded = counted & returns.has_bar[first - 1]
        held = traded & np.isfinite(returns.sensitivity[first - 2])
        counts["payers"] += int(payers.sum())
        counts["left_out"] += int((payers & ~counted).sum())
        counts["no_bar_at_entry"] += int((counted & ~traded).sum())
        counts["no_sensitivity"] += int((traded & ~held).sum())
        counts["held"] += int(held.sum())
    return counts


def month_books(found: PredictedMonths, returns: Returns) -> Books:
    """The two baskets of every month whose prediction is known.

    The month's first session is ``f``. Decided at the close of ``f - 2``, with the
    sensitivity known there; entered at the close of ``f - 1``; held over the month's
    sessions. Nothing of ``f - 1`` or later decides who is held but the entry itself:
    the name counted that session, with a bar to trade at."""
    sessions, names = returns.moves.shape
    to_hold = _months_to_hold(found, returns)
    on = np.zeros((sessions, names), dtype=bool)
    off = np.zeros((sessions, names), dtype=bool)
    entered_with = np.full((sessions, names), np.nan)
    months: list[int] = []
    on_names: list[int] = []
    off_names: list[int] = []
    for place, first, stop in to_hold:
        slope = returns.sensitivity[first - 2]
        held = (
            found.payer[place]
            & returns.in_force[first - 1]
            & returns.has_bar[first - 1]
            & np.isfinite(slope)
        )
        predicted = held & found.predicted[place]
        others = held & ~found.predicted[place]
        if not held.any():
            continue
        on[first:stop] = predicted
        off[first:stop] = others
        entered_with[first:stop] = np.where(held, slope, np.nan)
        months.append(int(place))
        on_names.append(int(predicted.sum()))
        off_names.append(int(others.sum()))
    return Books(
        on=on,
        off=off,
        sensitivity=entered_with,
        months=tuple(months),
        on_names=tuple(on_names),
        off_names=tuple(off_names),
    )


def traded_at_turns(books: Books, session_month: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The part of each basket traded at every turn between two held months next to
    each other: ``(predicted, others)``, one number a turn.

    A basket holds its names at the same weight. The part traded is the sum over the
    names of how far each weight moves: 2.0 is a basket sold whole and bought whole,
    1.0 one that keeps half of its names and its size. Times the cost of a trade one
    way, that is what the turn costs, as a share of the basket's worth. A turn with an
    empty basket on either side is NaN; two held months with a month between them are
    not a turn."""

    def weights(held: np.ndarray) -> np.ndarray | None:
        names = int(held.sum())
        return None if names == 0 else held / names

    def moved(before: np.ndarray | None, after: np.ndarray | None) -> float:
        if before is None or after is None:
            return float("nan")
        return float(np.abs(after - before).sum())

    firsts = np.searchsorted(session_month, books.months, side="left")
    on_parts: list[float] = []
    off_parts: list[float] = []
    for index in range(1, len(books.months)):
        if books.months[index] != books.months[index - 1] + 1:
            continue
        before, after = int(firsts[index - 1]), int(firsts[index])
        on_parts.append(moved(weights(books.on[before]), weights(books.on[after])))
        off_parts.append(moved(weights(books.off[before]), weights(books.off[after])))
    return np.array(on_parts), np.array(off_parts)


@dataclass(frozen=True)
class Gap:
    """One number a session; NaN where the day is not counted."""

    gap: np.ndarray
    on_mean: np.ndarray
    off_mean: np.ndarray
    # Names with a move that day, on each side.
    on_names: np.ndarray
    off_names: np.ndarray

    @property
    def counted(self) -> np.ndarray:
        return np.isfinite(self.gap)


def _basket(residual: np.ndarray, held: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    have = held & np.isfinite(residual)
    names = have.sum(axis=1)
    total = np.where(have, residual, 0.0).sum(axis=1)
    mean = np.divide(total, names, out=np.full(len(names), np.nan), where=names > 0)
    return mean, names


def daily_gap(
    books: Books, returns: Returns, *, plant: float = 0.0, min_basket: int = MIN_BASKET
) -> Gap:
    """The gap of each session: the mean residual return of the names held ``on`` less
    that of the names held ``off``. ``plant`` is added to every return of a name held
    ``on``: a drift of that much a session, for the planted check."""
    if min_basket < 1:
        raise ValueError("a basket holds at least one name")
    residual = returns.moves - books.sensitivity * returns.market[:, None]
    if plant:
        residual = residual + plant * books.on
    on_mean, on_names = _basket(residual, books.on)
    off_mean, off_names = _basket(residual, books.off)
    counted = (on_names >= min_basket) & (off_names >= min_basket)
    with np.errstate(invalid="ignore"):
        gap = np.where(counted, on_mean - off_mean, np.nan)
    return Gap(gap=gap, on_mean=on_mean, off_mean=off_mean, on_names=on_names, off_names=off_names)


@dataclass(frozen=True)
class GapMeasure:
    tested: bool
    # Sessions counted, and the blocks their signs are flipped in.
    sessions: int
    blocks: int
    flips: int = 0
    # Why it was not tested, when it was not.
    reason: str | None = None
    # The mean gap a session, as a fraction (0.0001 is 1 bp).
    edge: float | None = None
    # The share of luck's draws at least as large (one-sided: a predicted month is
    # declared to do better).
    p_value: float | None = None
    # Every draw of luck: what a run could see is read from these alone.
    luck: np.ndarray | None = None


def gap_luck(gap: np.ndarray, *, flips: int, seed: int) -> GapMeasure:
    """The luck of a gap and nothing else: the signs of blocks of
    ``FLIP_BLOCK_SESSIONS`` counted sessions in a row flipped, ``flips`` times. The
    edge and its p-value are not worked out (they come back as None): what a run could
    see is read from this, before its result is."""
    values = gap[np.isfinite(gap)]
    count = len(values)
    blocks = -(-count // FLIP_BLOCK_SESSIONS)
    if blocks < MIN_FLIP_BLOCKS:
        return GapMeasure(
            tested=False,
            sessions=count,
            blocks=blocks,
            reason=f"{count} sessions counted, in fewer than {MIN_FLIP_BLOCKS} blocks",
        )
    parts = np.add.reduceat(values, np.arange(0, count, FLIP_BLOCK_SESSIONS))
    signs = flip_signs(blocks=blocks, flips=flips, seed=seed)
    luck = (signs @ parts) / count
    return GapMeasure(tested=True, sessions=count, blocks=blocks, flips=len(luck), luck=luck)


def measure_gap(gap: np.ndarray, *, flips: int, seed: int) -> GapMeasure:
    """The edge of a gap, its luck (``gap_luck``) and the p-value of the one against
    the other."""
    measure = gap_luck(gap, flips=flips, seed=seed)
    if not measure.tested or measure.luck is None:
        return measure
    edge = float(gap[np.isfinite(gap)].mean())
    return replace(measure, edge=edge, p_value=p_value_of(measure.luck, edge))


def placebo_of(found: PredictedMonths, rng: np.random.Generator) -> PredictedMonths:
    """The same months with every payer's predicted months handed to another payer
    (module docstring). A name that is never a payer keeps its own: it is never held."""
    ever = found.payer.any(axis=0)
    if int(ever.sum()) < 2:
        raise ValueError("a placebo needs at least two payers")
    predicted = found.predicted.copy()
    predicted[:, ever] = moved_to_other_names(found.predicted[:, ever], rng)
    return replace(found, predicted=predicted)


def one_placebo(found: PredictedMonths, *, seed: int) -> PredictedMonths:
    """The one placebo a run is rehearsed on (``month_run.py``): drawn from a stream of
    the seed that the planted check's placebos are not."""
    return placebo_of(found, np.random.default_rng([seed, _REHEARSAL_STREAM]))


@dataclass(frozen=True)
class PlantedAt:
    # The drift planted: this many times the placebo's own "found four times in five".
    multiple: float
    found: int
    # What the arithmetic of the reach expects, summed over the placebos.
    expected: float


@dataclass(frozen=True)
class PlantedCheck:
    placebos: int
    # Placebos with enough sessions to test, and whose luck allows a pass at all.
    tested: int
    # Passing with nothing planted, and how many the control lets through.
    passing_unplanted: int
    expected_unplanted: float
    planted: tuple[PlantedAt, ...]


def planted_check(
    found: PredictedMonths,
    returns: Returns,
    *,
    placebos: int,
    flips: int,
    seed: int,
    cells: int,
    q: float,
    multiples: Sequence[float] = PLANT_MULTIPLES,
    min_basket: int = MIN_BASKET,
) -> PlantedCheck:
    """A known drift planted on placebos, and how often it passes alone as one of
    ``cells`` cells. Each placebo is measured as a run would be: its own baskets, its
    own luck, the same control. With nothing planted, about ``q / cells`` of them pass."""
    if placebos < 0:
        raise ValueError("the number of placebos is not negative")
    rng = np.random.default_rng([seed, _PLACEBO_STREAM])
    tested = passing = 0
    expected_unplanted = 0.0
    found_at = [0] * len(multiples)
    expected_at = [0.0] * len(multiples)
    for _ in range(placebos):
        books = month_books(placebo_of(found, rng), returns)
        plain = measure_gap(
            daily_gap(books, returns, min_basket=min_basket).gap, flips=flips, seed=seed
        )
        if not plain.tested or plain.luck is None or plain.edge is None:
            continue
        reach = reach_of(plain.luck, cells=cells, q=q)
        if reach.passes_alone is None or reach.found_4_in_5 is None:
            continue
        tested += 1
        passing += int(plain.edge > reach.passes_alone)
        expected_unplanted += found_share(plain.luck, threshold=reach.passes_alone, edge=0.0)
        for index, multiple in enumerate(multiples):
            drift = multiple * reach.found_4_in_5
            planted = measure_gap(
                daily_gap(books, returns, plant=drift, min_basket=min_basket).gap,
                flips=flips,
                seed=seed,
            )
            if planted.luck is None or planted.edge is None:
                continue
            bar = reach_of(planted.luck, cells=cells, q=q).passes_alone
            found_at[index] += int(bar is not None and planted.edge > bar)
            expected_at[index] += found_share(plain.luck, threshold=reach.passes_alone, edge=drift)
    return PlantedCheck(
        placebos=placebos,
        tested=tested,
        passing_unplanted=passing,
        expected_unplanted=expected_unplanted,
        planted=tuple(
            PlantedAt(multiple=float(multiple), found=found_at[index], expected=expected_at[index])
            for index, multiple in enumerate(multiples)
        ),
    )


def gap_reach(measure: GapMeasure, *, cells: int, q: float) -> Reach | None:
    """What a run with this luck could see as one of ``cells`` cells; None where the
    gap was not tested. Read from luck's draws alone."""
    if not measure.tested or measure.luck is None:
        return None
    return reach_of(measure.luck, cells=cells, q=q)
