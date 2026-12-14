"""Reading the one result of a month idea: the rule adopted by the user on 2026-12-01,
before any result of the idea was read ("Pass + both halves"; research plan, "The event
test", row 3).

It is the rule of library v3 (``signal_screen/reading_score.py``) in what a finding is
and in what a run with no finding says, for one cell, with the cost counted on the run's
own baskets and the paper's size beside every reading.

**A finding** is a gap that

- passes against luck at the card's level, in the declared direction: it is above the
  bar the reach names "passes alone" (``reach.reach_of``, the control for the card's
  cells), and
- is above zero on the first half of the sessions counted and on the second half, each
  on its own.

**Passes, and a half is not above zero**: reads "passes the control, not a finding",
and is shown as it is. Not a candidate to build, and not "no edge".

**Does not pass**: reads "no edge above" the size the run finds four times in five, "a
smaller one could not be told". That is not "nothing there".

**One direction.** The card declares that a predicted month does better. A gap the
other way does not pass, and is not read as a finding turned round.

**Costs.** Holding the gap means trading both baskets at every month's turn: the part of
each that is traded (``gap.traded_at_turns``) times the cost of a trade one way, the
simulator's 1 bp. A finding is above that cost or under it, and is said with the cost of
a trade at which it would be gone. Not in the cost: what borrowing shares to sell short
costs, and a spread wider than the cost of a trade.

**A finding is a candidate, not a result.** The gap is a measure, not a book: it is on
the return net of the market, and it is short the other payers. The platform only buys
and does not hedge. What a finding names to build is the predicted basket held for its
month, and nothing is benched until that clears the research pipeline's own gates, the
holdout included. The test does not read the holdout.

**What the halves add**, worked out before the rule was adopted, on made-up luck shaped
as a bell curve with the halves apart from each other: with nothing there 10.0% of runs
pass and 9.0% are findings; with an edge the size the run finds four times in five,
79.9% and 76.7%; with that edge in the first half only, 79.9% pass and 47.9% are still
findings. The halves cost three points and catch an edge that has gone one time in
three, so each half's size is beside the reading, and is read.

**The paper's size is beside every reading** (``PUBLISHED``): the edge as a share of it
where the run passes, and what the run could see as a share of it where it does not.
Both are sizes a month, and a month is the sessions a held month has, counted or not
(``month_reach.held_and_counted``): like the paper's figure, the size of a whole month.

**One run.** The idea is read once, on its confirmed card and at the card's settings
(``month_run.py``). Other lags, other dates or other names are another card, declared
before it is read and counted as another look.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from autonomous_trading_platform.research.signal_screen.history import HALVES
from autonomous_trading_platform.research.signal_screen.reach import SESSIONS_A_YEAR
from autonomous_trading_platform.research.signal_screen.reading_score import (
    CANNOT_PASS,
    PASSES_NOT_A_FINDING,
    SMALLER_NOT_TOLD,
)
from autonomous_trading_platform.research.signal_screen.screen import ScreenSettings

RULE = "adopted by the user on 2026-12-01, before any result of the idea was read"

# In or out at 1 bp of notional, what the simulator charges: the screen's round trip,
# one way.
ONE_WAY_COST = ScreenSettings().round_trip_cost / 2

NOT_IN_THE_COST = (
    "what borrowing shares to sell short costs; a spread wider than the cost of a trade"
)

# What the paper reports for an idea, the size its result is held against: two figures
# each, and which of the two is the nearer to index members. The dividend paper was read
# in full from the journal's version (research plan, "The paper, read in full"); the
# earnings paper is a working paper, read in full from the NBER's file (2026-12-02).
PUBLISHED: dict[str, dict[str, Any]] = {
    "dividend_month": {
        "where": (
            "Hartzmark and Solomon (2013), Table 3: long the predicted, short the other "
            "payers; alpha on four factors, US shares, 1927 to 2011"
        ),
        "pct_a_month": {"weighted_by_size": 0.280, "same_weight": 0.366},
        # Index members are large companies: the figure weighted by size is the nearer.
        "nearer_ours": "weighted_by_size",
    },
    "earnings_month": {
        "where": (
            "Lamont and Frazzini (2007), Tables IV and V: long the expected announcers, "
            "short the expected non-announcers; weighted by size, US shares with four "
            "announcements in the year before, 1973 to 2004"
        ),
        # The paper weights by size throughout: it gives no figure with every stock at
        # the same weight, which is how the test holds its baskets.
        "pct_a_month": {"all_sizes": 0.613, "largest_tenth": 0.621},
        "nearer_ours": "largest_tenth",
    },
}
# Why one figure is the nearer, where a paper's entry does not say.
INDEX_MEMBERS_ARE_LARGE = "Index members are large companies"
# The dividend month off the index is read beside the same paper. Its names are the
# ones never in the index, each at the same weight: the other figure is the nearer.
PUBLISHED["dividend_month_off_index"] = {
    **PUBLISHED["dividend_month"],
    "nearer_ours": "same_weight",
    "why_nearer": (
        "The names never in the index are smaller companies, each held at the same weight"
    ),
}
# The earnings month off the index is read beside the earnings paper. The paper gives
# no figure at the same weight; its names are smaller companies, so the figure over
# companies of every size is the nearer.
PUBLISHED["earnings_month_off_index"] = {
    **PUBLISHED["earnings_month"],
    "nearer_ours": "all_sizes",
    "why_nearer": "The names never in the index are smaller companies",
}

# How each figure of a paper is said.
FIGURES: dict[str, str] = {
    "weighted_by_size": "weighted by size",
    "same_weight": "with every stock the same weight",
    "all_sizes": "over companies of every size",
    "largest_tenth": "in the largest tenth of companies",
}

CANDIDATE = (
    "a candidate, not a result: what it names to build is the predicted basket held for "
    "its month. Nothing is benched until that clears the research pipeline's own gates, "
    "the holdout included"
)

# What each outcome is called, and what follows from it.
OUTCOMES: dict[str, tuple[str, str]] = {
    "finding_above_cost": ("a finding, above the cost of trading the two baskets", CANDIDATE),
    "finding_under_cost": (
        "a finding, under the cost of trading the two baskets",
        "nothing to build as it stands: the edge does not pay for its trades",
    ),
    "finding_cost_not_known": (
        "a finding; the cost of its trades could not be counted",
        "shown to the user as it is: fewer than two held months stand next to each other",
    ),
    "passes_not_a_finding": (
        PASSES_NOT_A_FINDING,
        "not a candidate to build, and not 'no edge': shown to the user as it is, with "
        "the half that lacks it",
    ),
    "no_edge_above_reach": (
        "does not pass",
        "nothing is built on the idea as declared. A smaller edge could not be told, "
        "which is not 'nothing there'; another form of the idea is another card, "
        "declared before it is read and counted as another look",
    ),
    "cannot_pass": (CANNOT_PASS, "the run cannot say: the card declares too few draws"),
    "not_tested": ("not tested", "the run cannot say"),
}


def _pct(fraction: float) -> float:
    return fraction * 100


def _beside(
    published: Mapping[str, Any] | None, *, size_pct_a_month: float, size: str
) -> dict[str, Any] | None:
    """The paper's sizes, and ``size`` (the edge, or what the run could see) as a share
    of each."""
    if published is None:
        return None
    return {
        "where": published["where"],
        "pct_a_month": dict(published["pct_a_month"]),
        "nearer_ours": published["nearer_ours"],
        # Carried only where the paper's entry says why (``INDEX_MEMBERS_ARE_LARGE``).
        **({"why_nearer": published["why_nearer"]} if "why_nearer" in published else {}),
        "size": size,
        "size_pct_a_month": round(size_pct_a_month, 3),
        "share_of_it": {
            name: round(size_pct_a_month / figure, 2)
            for name, figure in published["pct_a_month"].items()
        },
    }


def _reading(key: str, reads: str, **more: Any) -> dict[str, Any]:
    outcome, direction = OUTCOMES[key]
    reading = {
        "rule": RULE,
        "key": key,
        "outcome": outcome,
        "reads": reads,
        "direction": direction,
        "passes": None,
        "halves_above_zero": None,
        "cost": None,
        "beside_the_paper": None,
    }
    return {**reading, **more}


def read_month_result(
    *,
    tested: bool,
    reason: str | None = None,
    edge: float | None = None,
    passes_alone: float | None = None,
    found_4_in_5: float | None = None,
    half_edges: Mapping[str, float | None] | None = None,
    sessions_a_month: float = 0.0,
    traded_a_month: float | None = None,
    one_way_cost: float = ONE_WAY_COST,
    published: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The reading of a gap by the rule above.

    ``edge``, ``passes_alone``, ``found_4_in_5`` and ``half_edges`` are gaps a session,
    as fractions. ``sessions_a_month`` is the sessions a held month has, counted or
    not. ``traded_a_month`` is the part of a basket traded at a month's turn,
    the two baskets added (None: no two held months next to each other)."""
    if not tested or edge is None:
        return _reading("not_tested", f"not tested: {reason}")
    if passes_alone is None or found_4_in_5 is None:
        return _reading("cannot_pass", CANNOT_PASS)

    if edge <= passes_alone:
        could_see = found_4_in_5 * sessions_a_month
        return _reading(
            "no_edge_above_reach",
            f"no edge above {_pct(found_4_in_5 * SESSIONS_A_YEAR):.2f}% a year "
            f"({_pct(could_see):.3f}% a month) in the declared direction; {SMALLER_NOT_TOLD}",
            passes=False,
            beside_the_paper=_beside(
                published, size_pct_a_month=_pct(could_see), size="what the run could see"
            ),
        )

    a_month = edge * sessions_a_month
    size = f"{_pct(edge * SESSIONS_A_YEAR):.2f}% a year ({_pct(a_month):.3f}% a month)"
    beside = _beside(published, size_pct_a_month=_pct(a_month), size="the edge")
    halves = half_edges or {}
    above = {half: (halves.get(half) or 0.0) > 0 for half in HALVES}
    if not all(above.values()):
        lacking = " and ".join(half.replace("_", " ") for half in HALVES if not above[half])
        return _reading(
            "passes_not_a_finding",
            f"{PASSES_NOT_A_FINDING}: {size}, and not above zero on the {lacking}",
            passes=True,
            halves_above_zero=above,
            beside_the_paper=beside,
        )

    if traded_a_month is None or traded_a_month <= 0:
        return _reading(
            "finding_cost_not_known",
            f"a finding: {size}, above zero on both halves",
            passes=True,
            halves_above_zero=above,
            beside_the_paper=beside,
        )
    cost_a_month = traded_a_month * one_way_cost
    pays = a_month > cost_a_month
    return _reading(
        "finding_above_cost" if pays else "finding_under_cost",
        f"a finding: {size}, above zero on both halves; "
        f"{'above' if pays else 'under'} the {cost_a_month * 1e4:.2f} bp a month that "
        f"trading the two baskets costs at {one_way_cost * 1e4:g} bp a trade",
        passes=True,
        halves_above_zero=above,
        cost={
            "bp_a_month": round(cost_a_month * 1e4, 2),
            "edge_less_cost_bp_a_month": round((a_month - cost_a_month) * 1e4, 2),
            "above_the_cost": pays,
            # The cost of a trade one way at which the edge is all spent on trading.
            "gone_at_bp_a_trade": round(a_month / traded_a_month * 1e4, 2),
            "not_in_it": NOT_IN_THE_COST,
        },
        beside_the_paper=beside,
    )


def reading_lines(reading: Mapping[str, Any]) -> list[str]:
    """A reading as lines to read."""
    lines = [f"Reading ({reading['rule']}):", f"  {reading['reads']}"]
    cost = reading["cost"]
    if cost is not None:
        lines.append(
            f"  The edge would be gone at a cost of {cost['gone_at_bp_a_trade']:.1f} bp a "
            f"trade one way. Not in the cost: {cost['not_in_it']}."
        )
    lines.append(f"  What follows: {reading['direction']}.")
    beside = reading["beside_the_paper"]
    if beside is not None:
        figures, share = beside["pct_a_month"], beside["share_of_it"]
        # A paper's two figures, in the order it is declared with (``PUBLISHED``).
        first, second = figures
        nearer = "first" if beside["nearer_ours"] == first else "second"
        lines += [
            f"  The paper's size ({beside['where']}): "
            f"{figures[first]:.3f}% a month {FIGURES[first]}, "
            f"{figures[second]:.3f}% {FIGURES[second]}.",
            f"  {beside['size'][0].upper()}{beside['size'][1:]}, "
            f"{beside['size_pct_a_month']:.3f}% a month, is "
            f"{share[first]:.0%} of the first and {share[second]:.0%} "
            f"of the second. {beside.get('why_nearer', INDEX_MEMBERS_ARE_LARGE)}: the "
            f"{nearer} is the nearer.",
        ]
    return lines
