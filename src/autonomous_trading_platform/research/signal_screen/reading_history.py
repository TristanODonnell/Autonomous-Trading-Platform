"""Reading the stage 2 screen (library v2 on a long daily history) into G10: the rule
adopted by the user on 2026-11-27 and amended by the user on 2026-11-28 in the two
points marked below, before any daily bar was pulled (research plan, "Signal screen,
stage 2").

It is stage 1's rule (``reading.py``) with the pieces, the outcomes and the bar of a
"no findings" reading changed for years of daily bars.

**A finding** is a cell that

- passes the false discovery control,
- has its edge in the predicted direction on the first half of the observed sessions
  and on the second half, each on its own (stage 1 used the selection and evaluation
  pieces of the admission layout, which a history from 2020 does not have), and
- shows that edge in at least half of the names it could be measured on.

A finding is **tradeable as is** when its edge is also above the round-trip cost. A row
at a horizon is counted once, whichever return shows it.

**Where each outcome sends G10.** Rows that predict a higher return pick the direction
(the platform only buys); rows that predict a lower one are reasons to be out.

- Tradeable findings among the rows that rank names: a daily ranking family (hold the
  group the row names, rebalance weekly or monthly).
- Tradeable findings among v1's 40 daily rows: slower single-name strategies, daily
  decisions on the families that passed.
- Both: both are candidates, and the order is chosen with the user.
- Findings, all under the cost: nothing to build on. The information is too small to
  trade even daily.
- Only rows that predict a lower return: exits or filters (never hold the bottom group,
  for one). That alone picks no direction.
- No findings, luck under the bar ("nothing there"): no generator build on today's
  indicators; the roadmap's other levers (new inputs, other markets) are weighed with
  the user.
- No findings, luck reaches the bar ("not enough data"): the feed question is reopened
  (SIP daily bars, a longer history).

**The two "no findings" outcomes are read horizon by horizon**, as in stage 1: a horizon
reads "nothing there" where the upper end of the luck range (its 97.5th percentile), at
the middle cell of that horizon, is below the horizon's bar, and "not enough data" where
luck reaches it. When the horizons read differently both outcomes are listed, each with
the horizons it covers.

**The bar is the round-trip cost for every session held** (amended 2026-11-28): 2, 10,
20 and 42 bp at 1, 5, 10 and 21 sessions with a 2 bp cost. The cost is paid once a
trade, however long it is held, so the bare cost as the bar asks a row held 21 sessions
to show an edge of a quarter of a percent a year. On made-up prices with nothing in
them luck reaches 0.9, 4.0, 7.4 and 13.0 bp at the four horizons: against the bare cost
no horizon beyond one session could read "nothing there", whatever the data held.
Against the cost for every session held, "nothing there" says the run could have seen
an edge of about 5% a year and did not. What is a finding, and what is tradeable (an
edge above the cost), are as adopted.

**A finding is a candidate, not a result** (amended 2026-11-28). Of 40 made-up markets
with nothing in them, one read tradeable findings by this rule: 13 cells that are one
idea seen through related rows, each in both halves, 12 of them above the cost. G10
builds what a finding names, and nothing is benched until that family clears the
research pipeline's own gates, the holdout included. The screen does not read the
holdout to confirm a finding: the pipeline scores every strategy there last, and a
family picked because it looked good on those days would no longer be tested by them.

When more than one outcome applies every one is listed with its count, and the choice is
made with the user, not here.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from .history import HALVES
from .panel import parse_horizon
from .reading import by_horizon, found_rows, is_finding

RULE = (
    "adopted by the user on 2026-11-27 and amended by the user on 2026-11-28, "
    "before any daily bar was pulled"
)

# What luck is compared with at a horizon that has no finding, in words.
BAR = "the cost for every session held"

# What a finding stands for (module docstring); the report says it beside any finding.
CANDIDATE = (
    "a finding is a candidate, not a result: of 40 made-up markets with nothing in them, "
    "1 read tradeable findings by this rule. G10 builds what a finding names; nothing is "
    "benched until that family clears the research pipeline's gates, the holdout included"
)

OUTCOMES: dict[str, tuple[str, str]] = {
    "ranking_tradeable": (
        "tradeable findings among the rows that rank names",
        "a daily ranking family: hold the group the row names, rebalance weekly or monthly",
    ),
    "single_name_tradeable": (
        "tradeable findings among the 40 daily rows of v1",
        "slower single-name strategies: daily decisions on the families that passed",
    ),
    "all_under_cost": (
        "findings, all under the cost",
        "nothing to build on: the information is too small to trade even daily",
    ),
    "only_lower": (
        "only rows that predict a lower return are findings",
        "exits or filters (never hold the bottom group, for one); this alone picks no direction",
    ),
    "nothing_there": (
        "no findings, and luck stays under the cost for every session held",
        "no generator build on today's indicators; the roadmap's other levers (new inputs, "
        "other markets) are weighed with the user",
    ),
    "not_enough_data": (
        "no findings, and luck reaches the cost for every session held",
        "the feed question is reopened (SIP daily bars, a longer history)",
    ),
}


def _outcome(key: str, count: int, **more: Any) -> dict[str, Any]:
    outcome, direction = OUTCOMES[key]
    return {"key": key, "outcome": outcome, "direction": direction, "findings": count, **more}


def bar_bp_for(horizon: str, cost_bp: float) -> float:
    """The bar of a horizon (its key, ``sessions:21``) where nothing was found: the
    round-trip cost for every session held, and never under the cost itself."""
    return cost_bp * max(1, parse_horizon(horizon).sessions_spanned)


def read_history_into_g10(
    *,
    cells: list[dict[str, Any]],
    rows: Sequence[Mapping[str, Any]],
    cost_bp: float,
    pieces: Collection[str],
) -> dict[str, Any]:
    """Marks each cell ``finding`` and ``tradeable``, and says which outcomes of the
    rule apply. ``rows``: the screen's row facts (each with ``id`` and ``predicts``, and
    ``ranks`` on a row that ranks names); ``pieces``: the groups of sessions the screen
    was run with."""
    # Without both halves no cell can be shown to hold on each: that is not "no findings".
    readable = all(half in pieces for half in HALVES)
    predicts = {row["id"]: row["predicts"] for row in rows}
    ranking = {row["id"] for row in rows if row.get("ranks")}
    for cell in cells:
        cell["finding"] = readable and is_finding(cell, HALVES)
        cell["tradeable"] = bool(cell["finding"] and cell["edge_less_cost_bp"] > 0)

    found = found_rows(cells, predicts)
    for entry in found:
        entry["ranks"] = entry["row"] in ranking
    higher = [entry for entry in found if entry["predicts"] == "higher"]
    lower = [entry for entry in found if entry["predicts"] == "lower"]
    horizons = by_horizon(cells, cost_bp, bar_bp=lambda horizon: bar_bp_for(horizon, cost_bp))

    applies: list[dict[str, Any]] = []
    note: str | None = None
    if not readable:
        note = (
            "not read: the rule needs the first and the second half of the sessions, and "
            "this run had " + (", ".join(sorted(pieces)) or "neither")
        )
    elif higher:
        ranked = [e for e in higher if e["tradeable"] and e["ranks"]]
        single = [e for e in higher if e["tradeable"] and not e["ranks"]]
        if ranked:
            applies.append(_outcome("ranking_tradeable", len(ranked)))
        if single:
            applies.append(_outcome("single_name_tradeable", len(single)))
        if ranked and single:
            note = "both are candidates: the order is chosen with the user"
        if not ranked and not single:
            applies.append(_outcome("all_under_cost", len(higher)))
    elif lower:
        applies.append(_outcome("only_lower", len(lower)))
    else:
        for key, reads in (
            ("nothing_there", "nothing there"),
            ("not_enough_data", "not enough data"),
        ):
            covered = [h["horizon_label"] for h in horizons if h["reads"] == reads]
            if covered:
                applies.append(_outcome(key, 0, horizons=covered))
        if len(applies) > 1:
            note = "the horizons read differently: each outcome covers the horizons listed with it"
        elif not applies:
            note = "no cell was tested: nothing can be read"

    return {
        "rule": RULE,
        "readable": readable,
        "cost_bp": cost_bp,
        "bar": BAR,
        "finding_means": CANDIDATE,
        # A row at a horizon once; the cells count each return apart.
        "findings": len(found),
        "cells_that_are_findings": sum(1 for cell in cells if cell["finding"]),
        "tradeable": sum(1 for entry in found if entry["tradeable"]),
        "predicting_higher": len(higher),
        "predicting_lower": len(lower),
        "found": found,
        "by_horizon": horizons,
        "applies": applies,
        "note": note,
    }
