"""The one run of a month idea, read by the rule its user adopted before it.

``month_reach.py`` works out what a run could see and reads out no result. This is the
run: the gap between the two baskets (``gap.py``), its p-value against the same draws of
luck the reach is read from, the gap on each half of the sessions counted, what trading
the two baskets costs, and the reading of it all (``reading.py``).

- **Run on the confirmed card alone, at the card's own settings** (``ideas.CONFIRMED``).
  The edge of a gap is the same whatever the draws of luck and their seed, so a run "to
  rehearse" on other settings would read the idea's result. Other settings, and a card
  that is not the one confirmed, are refused.
- **A rehearsal is a placebo** (``placebo=True``): every payer's predicted months handed
  to another payer (``gap.placebo_of``; for the earnings month, every regular
  announcer's to another). The whole path runs on the same bars, and what
  comes out is luck by construction: it says nothing of the idea, and its report says
  that it is a placebo. Any settings may be rehearsed on.
- **The halves** are the sessions counted, cut in two in order (``history.halves``).
- **The two baskets' own returns** are beside the gap: the mean, over the sessions
  counted, of what each earned net of the market. Their difference is the gap. The
  platform only buys, so the first is what a book built on a finding would be made of.
- **The cost** is the run's own: the part of each basket traded at a month's turn
  (``gap.traded_at_turns``), at the simulator's cost of a trade one way.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

import numpy as np

from autonomous_trading_platform.research.signal_screen.history import HALVES, halves

from .gap import (
    Returns,
    daily_gap,
    gap_reach,
    measure_gap,
    month_books,
    one_placebo,
    traded_at_turns,
)
from .ideas import DIVIDENDS, WORDS, Idea, Words, why_not_run, words_of
from .month_reach import (
    held_and_counted,
    held_lines,
    luck_facts,
    reach_lines,
    reach_sizes,
    size_line,
    sizes,
)
from .predicted_month import PredictedMonths
from .reading import NOT_IN_THE_COST, ONE_WAY_COST, PUBLISHED, read_month_result, reading_lines

THE_RUN = "the idea's one run"


def placebo_said(words: Words) -> str:
    """What a rehearsal's report says it is of."""
    return (
        f"a placebo: every {words.one}'s predicted months handed to another {words.one}. "
        "Not the idea's result: what it shows is luck"
    )


# The dividend month's, as its rehearsals said it.
A_PLACEBO = placebo_said(WORDS[DIVIDENDS])


def _mean(values: np.ndarray) -> float | None:
    finite = values[np.isfinite(values)]
    return float(finite.mean()) if len(finite) else None


def _cost(
    on_parts: np.ndarray, off_parts: np.ndarray, one_way_cost: float
) -> tuple[dict[str, Any] | None, float | None]:
    """What trading the baskets costs, as the report says it, and the part of a basket
    traded at a month's turn, the two baskets added (None: no turn to count)."""
    on_part, off_part = _mean(on_parts), _mean(off_parts)
    if on_part is None or off_part is None:
        return None, None
    parts = {"predicted": on_part, "others": off_part, "both": on_part + off_part}
    return (
        {
            "one_way_bp": round(one_way_cost * 1e4, 3),
            # Pairs of held months next to each other.
            "turns": len(on_parts),
            # 2.0 is a basket sold whole and bought whole.
            "traded_a_turn": {name: round(part, 3) for name, part in parts.items()},
            "bp_a_month": {
                name: round(part * one_way_cost * 1e4, 2) for name, part in parts.items()
            },
            "pct_a_year": {
                name: round(part * one_way_cost * 12 * 100, 3) for name, part in parts.items()
            },
            "not_in_it": NOT_IN_THE_COST,
        },
        parts["both"],
    )


def run_month_idea(
    found: PredictedMonths,
    returns: Returns,
    *,
    idea: Idea,
    sessions: Sequence[date],
    placebo: bool = False,
    flips: int | None = None,
    seed: int | None = None,
    one_way_cost: float = ONE_WAY_COST,
) -> dict[str, Any]:
    """The run of ``idea`` on these months and returns, and its reading.

    Without ``placebo`` it is the idea's one run: the card has to be the one confirmed,
    and ``flips`` and ``seed`` the card's own. With ``placebo`` it is a rehearsal on a
    placebo, at any settings."""
    draws = idea.flips if flips is None else flips
    stream = idea.seed if seed is None else seed
    rehearsal = (draws, stream) != (idea.flips, idea.seed)
    if placebo:
        found = one_placebo(found, seed=stream)
    else:
        refused = why_not_run(idea)
        if refused is not None:
            raise ValueError(refused)
        if rehearsal:
            raise ValueError(
                f"idea {idea.name} is run at its card's own draws and seed: its edge is "
                "the same at any, so a run at others would read its result. A rehearsal "
                "is a placebo"
            )

    books = month_books(found, returns)
    gap = daily_gap(books, returns, min_basket=idea.min_basket)
    # The same draws of luck as the reach: one seed, and the same sizes of the weeks.
    measure = measure_gap(gap.gap, flips=draws, seed=stream)
    reach = gap_reach(measure, cells=idea.cells, q=idea.q)
    facts, sessions_a_month = held_and_counted(found, books, gap, sessions)
    cost, traded_a_month = _cost(*traded_at_turns(books, found.session_month), one_way_cost)

    result: dict[str, Any] | None = None
    half_edges: dict[str, float | None] = {}
    if measure.tested and measure.edge is not None:
        counted = np.flatnonzero(gap.counted)
        values = gap.gap[counted]
        by_half: dict[str, Any] = {}
        for half, within in halves(len(counted)).items():
            days = counted[within]
            half_edges[half] = float(values[within].mean()) if len(days) else None
            by_half[half] = {
                "sessions": len(days),
                "first": sessions[int(days[0])].isoformat() if len(days) else None,
                "last": sessions[int(days[-1])].isoformat() if len(days) else None,
                "edge": sizes(half_edges[half], sessions_a_month),
            }
        result = {
            "edge": sizes(measure.edge, sessions_a_month),
            "p_value": None if measure.p_value is None else round(measure.p_value, 5),
            "halves": by_half,
            # What each basket earned net of the market; their difference is the edge.
            "baskets": {
                "predicted": sizes(float(gap.on_mean[counted].mean()), sessions_a_month),
                "others": sizes(float(gap.off_mean[counted].mean()), sessions_a_month),
            },
        }

    reading = read_month_result(
        tested=measure.tested,
        reason=measure.reason,
        edge=measure.edge,
        passes_alone=None if reach is None else reach.passes_alone,
        found_4_in_5=None if reach is None else reach.found_4_in_5,
        half_edges=half_edges,
        sessions_a_month=sessions_a_month,
        traded_a_month=traded_a_month,
        one_way_cost=one_way_cost,
        published=PUBLISHED.get(idea.name),
    )
    return {
        "idea": idea.describe(),
        "of": placebo_said(WORDS[idea.events]) if placebo else THE_RUN,
        "settings": {
            "flips": draws,
            "seed": stream,
            "cells": idea.cells,
            "q": idea.q,
            "rehearsal": rehearsal,
            "placebo": placebo,
        },
        **facts,
        "luck": luck_facts(measure),
        "reach": reach_sizes(reach, sessions_a_month),
        "result": result,
        "cost": cost,
        "reading": reading,
    }


def render_month_run(report: Mapping[str, Any]) -> str:
    """The run's report as lines to read."""
    idea, settings = report["idea"], report["settings"]
    luck, result, cost = report["luck"], report["result"], report["cost"]
    card = idea["hash"][:12]
    words = words_of(idea)
    if settings["placebo"]:
        lines = [
            f"A rehearsal of the run of {idea['name']} on a placebo (card {card})",
            f"  Every {words.one}'s predicted months are handed to another {words.one}: "
            "what is read",
            "  below is luck, and no result of the idea.",
        ]
        if settings["rehearsal"]:
            lines.append(
                f"  {settings['flips']} draws, seed {settings['seed']} (not the card's own)."
            )
    else:
        lines = [f"The one run of {idea['name']} (card {card})", f"  {idea['said']}"]
    lines += ["", *held_lines(report), ""]
    if result is None or report["reach"] is None:
        lines += [f"Not tested: {luck['reason']}", "", *reading_lines(report["reading"])]
        return "\n".join(lines)

    lines += [
        f"The gap, the predicted basket less {words.others}, net of the market:",
        size_line("the edge", result["edge"]),
        size_line("the predicted basket alone", result["baskets"]["predicted"]),
        size_line(f"{words.others} alone", result["baskets"]["others"]),
        f"  against luck: p = {result['p_value']:.4f} (one-sided: a predicted month is "
        "declared to do better)",
    ]
    for half in HALVES:
        of_half = result["halves"][half]
        lines.append(
            size_line(
                f"the {half.replace('_', ' ')} ({of_half['sessions']} sessions, "
                f"{of_half['first']} to {of_half['last']})",
                of_half["edge"],
            )
        )
    lines += ["", *reach_lines(report)]
    if cost is not None:
        traded, a_month, a_year = cost["traded_a_turn"], cost["bp_a_month"], cost["pct_a_year"]
        lines += [
            "",
            f"Trading the baskets, at {cost['one_way_bp']:g} bp a trade one way, over "
            f"{cost['turns']} turns of the month:",
            f"  the part traded at a turn (2.0 is a basket replaced whole): the predicted "
            f"{traded['predicted']:.3f}, the others {traded['others']:.3f}",
            f"  both baskets, as the gap holds them: {a_month['both']:.2f} bp a month "
            f"({a_year['both']:.3f}% a year)",
            f"  the predicted basket alone, as a book that only buys would hold it: "
            f"{a_month['predicted']:.2f} bp a month ({a_year['predicted']:.3f}% a year)",
        ]
    lines += ["", *reading_lines(report["reading"])]
    return "\n".join(lines)
