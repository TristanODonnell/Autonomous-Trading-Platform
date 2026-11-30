"""Is the return after a condition different from what luck gives?

**The edge.** For one condition and one horizon: the mean return after the bars where
the condition held, less the mean the same firings earn on *other days*: each firing
laid on the same name at the same time of day, on every session at least
``sessions_apart_for`` away. A condition that fires at the open is compared with other
days' opens, not with all bars.

**Each firing is compared with the mean of its own other days**, and the edge is the
mean of that over firings. So a name counts as much on one side as on the other, and
its own average return cancels: the edge is the same whatever is added to every return
of one name at one time of day. Until 2026-11-27 the second mean was taken over every
pair of a firing and another day, which lets a name with a long history (many other
days for each firing) weigh more there than among the firings. Where names with a
short history earn less than the rest, as names that leave an index do, that read as
an edge: on made-up noise with half the names on part of the history and 10 bp a day
less, -6.4 bp where luck is 3.5 bp wide; per firing, -0.1 bp. With every name on the
whole history the two are the same number.

**Other days are far enough away** that neither a real effect nor the indicator's own
past is in them. A firing of session a reads back ``memory`` sessions. Laid on session
b, it meets a return that runs from the entry on b + 1 to b + 1 + horizon. With the two
sessions at least memory + horizon + 1 apart, that return ends before the first day the
firing read. With less, a row that fires on names that rose over the last 12 months is
compared with days in the middle of the rise that got the names picked: on noise at
the size of the long daily history that moved the edge of the momentum rows by 7 bp
against their own prediction (measured 2026-11-27).

**Luck: the signs of whole weeks are flipped.** The edge is a weighted sum of returns,
so it splits into one part per session: that session's returns, each times what it
counts for (its own firing, less its share as an other day of the firings far from it;
over the sessions of one position these add up to nothing).
With nothing to find, a part is as likely to be above zero as below. Each draw gives
every block of consecutive sessions a sign, + or -, the same for every name, and adds
the parts up again. What stays as it was in every draw:

- every return on its own day, with that day's firings: a stormy stretch keeps its
  large moves, so a row that fires in the storms is measured against luck of the size
  those days had;
- names moving together on a day (one market move is one piece of evidence, not twenty);
- runs of days (a slow indicator holds for days; a week moves as one piece).

Each position (a name at a time of day) has its own mean return taken off before the
flips, so a steady drift, or a time of day that always pays, is not counted as luck.

**A return held over several sessions** sits on several days at once, and the parts of
neighbouring sessions then share most of their days. Two ways, by what the data allows:

- *Every entry is a close* (daily decisions): a return held h sessions is h
  one-session returns added up, so the parts are taken per day: each day's one-session
  returns (``steps``), times the weights of the decisions still held over that day. No
  two parts share a day, and a block is a week at every horizon. Used only where the
  one-session returns are there for at least ``MIN_STEP_COVERAGE`` of the days held: a
  name with days missing has moves in its held returns that no step holds.
- *Entries inside the session* (5-minute bars), or steps missing: the parts stay per
  session and a block is four holding periods long, which keeps most of what
  neighbours share inside one block. Measured on noise: luck's width comes out about
  3% too narrow for a slow row, where a block of two holding periods gave 7%.

**The p-value** is the share of draws whose sum is at least as far in the predicted
direction as the real edge (one-sided: the direction is declared before the run). With
10,000 draws the smallest is 1 in 10,001.

**Few blocks, few patterns.** K blocks have 2**K sign patterns. When that is fewer
than the draws asked for, every pattern but the real one is used once, so the smallest
p-value is 1 in 2**K: a history of 10 blocks cannot claim 1 in 10,000. Each cell
reports how many it had. A cell whose firings sit in fewer than ``MIN_FLIP_BLOCKS``
blocks is not tested.

**Many tests.** Benjamini-Hochberg over every cell tested: of the cells it passes, about
the share ``q`` are expected to be luck.

**Why not a shuffle.** Until 2026-11-27 luck was measured by pairing each session's
firings with another session's returns, in blocks as long as the indicator's memory.
On made-up noise that called luck an edge too often in two cases
(``Claude outputs/signal_screen_stage2_rehearsal``, and the research plan's "The
rehearsal on noise"):

- a slow row has few blocks, and the real pairing was compared only with pairings in
  which every block moved: a row with a 60-session memory held 20 sessions, on 400
  sessions, had a p-value under 0.05 in 14.5% of 200 draws of noise (5% is honest);
- a firing in a stormy stretch was laid on calm days, where it finds small moves: rows
  that fire in the storms had 9 to 12% in each tail.

Through this engine, 2,000 draws of noise each: 4.6% in each tail in the first case,
and 4 to 6% in the second.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Literal

import numpy as np

# Fewer firings than this: not tested.
MIN_FIRINGS = 30
# A group of sessions (the selection piece, say) with fewer firings has no edge of its own.
MIN_GROUP_FIRINGS = 10
# Other days are never nearer than a week of sessions.
MIN_SESSIONS_APART = 5
# A history shorter than this many times the distance to other days is not tested: a
# firing in the middle of it would have too few other days.
MIN_SPANS = 3
# Signs are flipped a week of sessions at a time.
FLIP_BLOCK_SESSIONS = 5
# Parts taken per session of a return held over several: a block is this many holding
# periods (module docstring).
FLIP_BLOCK_HOLDS = 4
# Firings in fewer blocks than this: not tested (8 blocks have 256 sign patterns).
MIN_FLIP_BLOCKS = 8
# A block's part this small against the largest return is rounding, not a return.
NOTHING = 1e-12
# Luck is measured per day only where at least this share of the days decisions are
# held over have a one-session return.
MIN_STEP_COVERAGE = 0.98
# Every sign pattern is listed, not drawn, up to this many blocks.
MAX_BLOCKS_LISTED = 30

Direction = Literal[1, -1]


def sessions_apart_for(*, horizon_sessions: int, memory_sessions: int) -> int:
    """How far from a firing's session its other days are: twice the horizon, and more
    than the indicator's memory and the horizon together.

    Firings of session a read back to session a - memory. Laid on session b, they meet
    a return that runs from the entry on b + 1 to b + 1 + horizon. With the sessions
    memory + horizon + 1 or more apart, that return ends before the first day the
    firings read (module docstring)."""
    return max(
        MIN_SESSIONS_APART,
        2 * horizon_sessions,
        memory_sessions + horizon_sessions + 1,
    )


def flip_block_for(*, hold_sessions: int, by_day: bool) -> int:
    """Sessions per block of the sign flip: a week when the parts are per day (no two
    share a day), four holding periods when they are per session."""
    if by_day:
        return FLIP_BLOCK_SESSIONS
    return max(FLIP_BLOCK_SESSIONS, FLIP_BLOCK_HOLDS * hold_sessions)


@lru_cache(maxsize=8)
def flip_signs(*, blocks: int, flips: int, seed: int) -> np.ndarray:
    """One row per draw, one sign (1 or -1) per block. When the blocks have no more
    sign patterns than the draws asked for, every pattern but the real one (all +)
    once: drawing them again would claim a precision the history does not have."""
    if blocks < 1 or flips < 1:
        raise ValueError("blocks and flips must be positive")
    if blocks <= MAX_BLOCKS_LISTED and 2**blocks - 1 <= flips:
        numbers = np.arange(1, 2**blocks)[:, None]
        signs = (1 - 2 * ((numbers >> np.arange(blocks)) & 1)).astype(np.int8)
    else:
        rng = np.random.default_rng([seed, blocks])
        signs = (2 * rng.integers(0, 2, size=(flips, blocks), dtype=np.int8) - 1).astype(np.int8)
    signs.setflags(write=False)
    return signs


def p_value_of(luck: np.ndarray, edge: float) -> float:
    """The share of draws at least as far in the predicted direction as the edge,
    the real pairing counted as one of them: never zero, and a draw that ties the
    edge counts against it."""
    return float((1 + (luck >= edge).sum()) / (1 + len(luck)))


def _far(x: np.ndarray, reach: int) -> np.ndarray:
    """For each session, the sum of ``x`` over the sessions more than ``reach`` away,
    counted round the ends of the history. The sum over the sessions far from each one
    is the total less a window around it."""
    sessions = x.shape[0]
    if 2 * reach + 1 >= sessions:
        return np.zeros_like(x)
    total = x.sum(axis=0, keepdims=True)
    wrapped = np.concatenate([x[sessions - reach :], x, x[:reach]], axis=0)
    running = np.cumsum(np.concatenate([np.zeros_like(x[:1]), wrapped], axis=0), axis=0)
    near = running[2 * reach + 1 :] - running[:sessions]
    return total - near


def _compared(fired: np.ndarray, counted: np.ndarray, apart: int) -> tuple[np.ndarray, np.ndarray]:
    """What each return counts for on the two sides of the edge, before the division
    by the number of firings compared. ``own``: 1 where a firing has a return and at
    least one other day. ``other``: each such firing's 1, spread evenly over its own
    other days (the same position, the sessions at least ``apart`` away with a return).
    Over the sessions of one position the two add up to the same."""
    others = _far(counted, apart - 1)
    own = fired * counted * (others > 0)
    each = np.divide(own, others, out=np.zeros_like(own), where=others > 0)
    return own, _far(each, apart - 1) * counted


def _own_mean_off(x: np.ndarray, seen: np.ndarray) -> np.ndarray:
    """``x`` (zero where not seen) less each position's own mean over the sessions it
    was seen on; still zero where not seen."""
    count = seen.sum(axis=0)
    mean = np.divide(x.sum(axis=0), count, out=np.zeros(x.shape[1]), where=count > 0)
    return (x - mean) * seen


@dataclass(frozen=True)
class CellResult:
    tested: bool
    # Counted decisions where the indicator has a value and the return was measured.
    observations: int
    firings: int
    # Why it was not tested, when it was not.
    reason: str | None = None
    # Means of the return, as fractions (0.0007 is 7 bp).
    after_firing: float | None = None
    all_bars: float | None = None
    on_other_days: float | None = None
    # In the predicted direction: (after_firing - on_other_days) x direction.
    edge: float | None = None
    # What luck gives, same sign convention: the 2.5th and 97.5th percentile.
    luck_low: float | None = None
    luck_high: float | None = None
    # The largest edge any draw gave: an edge above it has the smallest p-value the
    # cell can have.
    luck_top: float | None = None
    p_value: float | None = None
    # Share of returns in the predicted direction: after a firing, and for the same
    # firings on other days.
    hit_rate: float | None = None
    hit_rate_on_other_days: float | None = None
    # How luck was measured: the draws, the blocks whose signs were flipped and their
    # length, whether the parts were per day, and how far other days are.
    flips: int = 0
    flip_blocks: int = 0
    flip_block_sessions: int = 0
    by_day: bool = False
    sessions_apart: int = 0
    # Of the days counted decisions are held over, the share with a one-session return
    # (None where none were given, or the return is not held over several sessions).
    step_coverage: float | None = None
    # The edge on named groups of sessions only (same convention); None where a group
    # has too few firings.
    group_edges: dict[str, float | None] = field(default_factory=dict)
    # Every draw of luck (same sign convention), kept only when asked for: what the
    # screen could see is read from these and from nothing else (``reach.py``).
    luck: np.ndarray | None = None


def screen_cell(
    condition: np.ndarray,
    returns: np.ndarray,
    *,
    direction: Direction,
    apart: int,
    flips: int,
    seed: int,
    hold_sessions: int = 0,
    steps: np.ndarray | None = None,
    groups: Mapping[str, np.ndarray] | None = None,
    keep_luck: bool = False,
) -> CellResult:
    """``condition``: 1 where it held, 0 where it did not, NaN where the indicator has
    no value. ``returns``: NaN where not measured. Both sessions-first, same shape.
    ``apart``: how far other days are (``sessions_apart_for``). ``hold_sessions``: how
    many sessions after the entry's the return can reach. ``steps``: the one-session
    returns on the same grid, given only where a return held h sessions is h of them
    added up (every entry a close); luck is then measured per day. ``groups``: named
    sets of sessions (a True per session) to report the edge on. ``keep_luck``: hand
    back every draw of luck with the result."""
    if condition.shape != returns.shape:
        raise ValueError("condition and returns must be the same shape")
    if steps is not None and steps.shape != returns.shape:
        raise ValueError("steps and returns must be the same shape")
    if direction not in (1, -1):
        raise ValueError("direction is 1 (rises) or -1 (falls)")
    if apart < 1 or flips < 1 or hold_sessions < 0:
        raise ValueError("apart and flips must be positive, hold_sessions not negative")
    sessions = condition.shape[0]

    flat_condition = condition.reshape(sessions, -1)
    flat_returns = returns.reshape(sessions, -1)
    defined = np.isfinite(flat_condition)
    measured = np.isfinite(flat_returns)
    fired = (defined & (np.where(defined, flat_condition, 0.0) > 0)).astype(float)
    value = np.where(measured, flat_returns, 0.0)
    counted = measured.astype(float)
    hit = (measured & (direction * value > 0)).astype(float)

    seen = defined & measured
    observations = int(seen.sum())
    firings = int((fired * counted).sum())
    base: dict[str, Any] = {"observations": observations, "firings": firings}
    # First what the history cannot hold for this row at this horizon, whatever fired.
    if sessions < MIN_SPANS * apart:
        return CellResult(
            tested=False,
            reason=(
                f"{sessions} sessions are too few for other days {apart} sessions away: "
                f"at least {MIN_SPANS * apart} are needed"
            ),
            **base,
        )
    if firings < MIN_FIRINGS:
        return CellResult(tested=False, reason=f"fewer than {MIN_FIRINGS} firings", **base)

    # Each firing with a return, and the same firings spread over their own other days.
    own, other = _compared(fired, counted, apart)
    compared = float(own.sum())
    if compared <= 0:
        return CellResult(tested=False, reason="no firing has another day to lie on", **base)

    # Per session: its own firings on its own returns, and the far firings on them.
    own_sums = (own * value).sum(axis=1)
    own_counts = own.sum(axis=1)
    other_sums = (other * value).sum(axis=1)
    other_counts = other.sum(axis=1)
    after_firing = float(own_sums.sum() / compared)
    on_other_days = float(other_sums.sum() / compared)
    edge = direction * (after_firing - on_other_days)

    # What each return counts for in the edge; the parts of luck are these weights on
    # returns with each position's own mean taken off (which the weights of one
    # position cancel in the edge itself).
    weight = (own - other) / compared
    parts = None
    step_coverage = None
    if steps is not None and hold_sessions > 1:
        flat_steps = steps.reshape(sessions, -1)
        stepped = np.isfinite(flat_steps)
        first = np.maximum(np.arange(1, sessions + 1) - hold_sessions, 0)

        def held_over(x: np.ndarray) -> np.ndarray:
            """For each day: the sum of ``x`` over the decisions still held over it,
            its own and the hold - 1 before it."""
            running = np.cumsum(np.concatenate([np.zeros_like(x[:1]), x], axis=0), axis=0)
            return running[1:] - running[first]

        open_over = held_over(counted)
        step_coverage = float((open_over * stepped).sum() / open_over.sum())
        if step_coverage >= MIN_STEP_COVERAGE:
            centred = _own_mean_off(np.where(stepped, flat_steps, 0.0), stepped)
            parts = (centred * held_over(weight)).sum(axis=1)
    by_day = parts is not None
    if parts is None:
        parts = (_own_mean_off(value, measured) * weight).sum(axis=1)

    block = flip_block_for(hold_sessions=hold_sessions, by_day=by_day)
    block_of = np.arange(sessions) // block
    fired_blocks = int((np.bincount(block_of, weights=own_counts) > 0).sum())
    if fired_blocks < MIN_FLIP_BLOCKS:
        return CellResult(
            tested=False,
            reason=(
                f"the firings sit in {fired_blocks} of the blocks of {block} sessions: "
                f"at least {MIN_FLIP_BLOCKS} are needed"
            ),
            **base,
        )
    # A block whose part is nothing (no return in it, or none that varies) is the same
    # under either sign: it is not one of the blocks luck has. "Nothing" is up to what
    # rounding leaves of a mean taken off returns that are all the same.
    sums = np.bincount(block_of, weights=parts)
    sums = sums[np.abs(sums) > NOTHING * float(np.abs(value).max(initial=0.0))]
    if len(sums) < MIN_FLIP_BLOCKS:
        return CellResult(
            tested=False,
            reason=(
                f"the returns vary in {len(sums)} of the blocks of {block} sessions: "
                f"at least {MIN_FLIP_BLOCKS} are needed"
            ),
            **base,
        )
    signs = flip_signs(blocks=len(sums), flips=flips, seed=seed)
    luck = direction * (signs @ sums)

    group_edges: dict[str, float | None] = {}
    for name, members in (groups or {}).items():
        members = np.asarray(members, dtype=bool)
        if members.shape != (sessions,):
            raise ValueError(f"group {name!r} must be one flag per session")
        fired_here = own_counts[members].sum()
        pairs_here = other_counts[members].sum()
        if fired_here < MIN_GROUP_FIRINGS or pairs_here <= 0:
            group_edges[name] = None
            continue
        # The group's own returns: after its firings, and under the far firings. (Named
        # apart from ``other``, the weights of the other days, which is read again below.)
        after_here = own_sums[members].sum() / fired_here
        other_here = other_sums[members].sum() / pairs_here
        group_edges[name] = float(direction * (after_here - other_here))

    return CellResult(
        tested=True,
        after_firing=after_firing,
        all_bars=float(value[seen].mean()),
        on_other_days=on_other_days,
        edge=float(edge),
        luck_low=float(np.percentile(luck, 2.5)),
        luck_high=float(np.percentile(luck, 97.5)),
        luck_top=float(luck.max()),
        p_value=p_value_of(luck, edge),
        hit_rate=float((own * hit).sum() / compared),
        hit_rate_on_other_days=float((other * hit).sum() / compared),
        flips=len(luck),
        flip_blocks=len(sums),
        flip_block_sessions=block,
        by_day=by_day,
        sessions_apart=apart,
        step_coverage=step_coverage,
        group_edges=group_edges,
        luck=luck if keep_luck else None,
        **base,
    )


def name_edges(
    condition: np.ndarray,
    returns: np.ndarray,
    *,
    direction: Direction,
    apart: int,
) -> np.ndarray:
    """The edge of each name on its own (names are the last axis): the mean, over its
    own firings, of the return after the firing less the mean of that firing's other
    days (the sessions at least ``apart`` away). NaN for a name with fewer than
    ``MIN_GROUP_FIRINGS`` firings that have another day."""
    defined = np.isfinite(condition)
    measured = np.isfinite(returns)
    fired = (defined & (np.where(defined, condition, 0.0) > 0)).astype(float)
    value = np.where(measured, returns, 0.0)

    own, other = _compared(fired, measured.astype(float), apart)
    over = tuple(range(condition.ndim - 1))
    compared = own.sum(axis=over)
    with np.errstate(invalid="ignore", divide="ignore"):
        edge = direction * ((own - other) * value).sum(axis=over) / compared
    edge[compared < MIN_GROUP_FIRINGS] = np.nan
    return edge


def benjamini_hochberg(p_values: Sequence[float | None], *, q: float) -> list[bool]:
    """Which p-values pass at false discovery rate ``q``. ``None`` and NaN are cells
    that were not tested: they do not pass and do not count toward the number tested.

    Step-up: with the m tested values sorted, find the largest rank k whose value is at
    most ``k / m * q``; every value of rank k or less passes."""
    if not 0 < q < 1:
        raise ValueError("q must be between 0 and 1")
    tested = [(p, index) for index, p in enumerate(p_values) if p is not None and not math.isnan(p)]
    passed = [False] * len(p_values)
    if not tested:
        return passed
    tested.sort()
    count = len(tested)
    last = 0
    for rank, (p, _) in enumerate(tested, start=1):
        if p <= rank / count * q:
            last = rank
    for _, index in tested[:last]:
        passed[index] = True
    return passed
