"""Reading library v3 (one score of several ideas, on the residual return) into G10: the
rule adopted by the user on 2026-11-30, before any result of the score was read
(research plan, "Signal screen, library v3").

It is the rule of a long daily history (``reading_history.py``) in what a finding is,
and its own in what a horizon with no finding says. v2 on ten years of daily bars read
"could not tell" at every horizon, and what it could have seen was worked out only
after. Here it is worked out first (``reach.py``), and the reading is held to it.

**A finding** is a cell that

- passes the false discovery control over the cells of the run (4: one row at four
  horizons on one kind of return),
- has its edge in the predicted direction on the first half of the observed sessions
  and on the second half, each on its own, and
- shows that edge in at least half of the names it could be measured on.

A finding is **tradeable as is** when its edge is also above the round-trip cost. The
edge is on the residual return: what the picked names earn over the market's move at
each name's own sensitivity to it. The platform only buys and does not hedge, so a book
of these names carries the market as well. A finding says the picks add to that; it
does not say the book stands still when the market falls.

**A finding is a candidate, not a result.** G10 builds what a finding names (a daily
ranking family on the score: hold the top fifth, rebalance at the horizon found), and
nothing is benched until that family clears the research pipeline's own gates, the
holdout included. The screen does not read the holdout. Of 40 made-up markets with
nothing in them, 2 read tradeable findings by this rule, each at three horizons at
once and at none alone: the horizons hold the same picks over overlapping stretches,
and the control passes cells together that it would not pass one by one. Shown that,
the user kept the control as it is (2026-11-30): a cell does not have to pass alone.

**A horizon with no finding is read against what the run could see there** (the user,
2026-11-30: "All four holds"). The reach of a horizon is the true edge the run finds
four times in five as one of its cells, from the run's own draws of luck; the bar is
the round-trip cost for every session held, as on a long daily history.

- The reach is at or under the bar: the horizon reads **"no edge large enough to pay
  its costs"**. An edge the size of the costs would have been found four times in five,
  and was not.
- The reach is above the bar: the horizon reads **"no edge above"** the reach, a year,
  **"a smaller one could not be told"**. That is not "nothing there".

**A cell that passes the control and is not a finding** (one half, or most of the names,
lack the edge) is neither of those. Its horizon reads **"passes the control, not a
finding"** and is shown to the user as it is: not a candidate to build, and not "no
edge", since the run did see one.

The numbers are the run's own: the same settings and the same bars give the same draws
of luck to the reach and to the run. Measured on the SIP daily history before the run
(2026-12-01 UTC, the listed bars left out): 6.4, 5.5, 4.9 and 4.2% a year at 1, 5, 10
and 21 sessions against a bar of 5.0. So the two short horizons can read the second
sentence and the two long ones the first.

**One run.** The score is read once on this history, at the declared settings. v3 is
not run again with other ideas, other weights or another group of names: that is
another library, declared before it is read and counted as another look.

**Nothing waits for a feed.** No reading of the score is volume. A row that reads volume
has no word in this rule, and is refused.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

import numpy as np

from .history import HALVES
from .panel import parse_horizon
from .reading import by_horizon, found_rows, is_finding
from .reading_history import BAR, NOT_ENOUGH_DATA, bar_bp_for

RULE = "adopted by the user on 2026-11-30, before any result of the score was read"

SESSIONS_A_YEAR = 252

# What a horizon with no finding reads (module docstring).
NO_EDGE_PAYS = "no edge large enough to pay its costs"
SMALLER_NOT_TOLD = "a smaller one could not be told"
# A cell passes the control and one half, or most of the names, lack the edge.
PASSES_NOT_A_FINDING = "passes the control, not a finding"
# Too few draws of luck for the control to pass the cell, however large its edge.
CANNOT_PASS = "could not pass: too few draws of luck for the control"

CANDIDATE = (
    "a finding is a candidate, not a result: of 40 made-up markets with nothing in them, "
    "2 read tradeable findings by this rule. G10 builds what a finding names; nothing is "
    "benched until that family clears the research pipeline's gates, the holdout included"
)

OUTCOMES: dict[str, tuple[str, str]] = {
    "score_tradeable": (
        "tradeable findings on the score",
        "a daily ranking family on the score: hold the group the row names, rebalance at "
        "the horizon found",
    ),
    "all_under_cost": (
        "findings, all under the cost",
        "nothing to build as it stands: what the ideas add together is too small to trade",
    ),
    "only_lower": (
        "only rows that predict a lower return are findings",
        "exits or filters; this alone picks no direction",
    ),
    "passes_not_a_finding": (
        "no findings, and a cell passes the control without one half or most of the names",
        "not a candidate to build, and not 'no edge': shown to the user as it is, with the "
        "half or the names that lack it",
    ),
    "no_edge_to_pay_costs": (
        "no findings, where the run could have seen an edge the size of its costs",
        "no ranking family is built on the score at these horizons; the roadmap's other "
        "levers are weighed with the user",
    ),
    "no_edge_above_reach": (
        "no findings, where the run could not have seen an edge the size of its costs",
        "no edge above the size listed; a smaller one could not be told, which is not "
        "'nothing there'. Weighed with the user beside the horizons that could see it",
    ),
}


def _outcome(key: str, count: int, **more: Any) -> dict[str, Any]:
    outcome, direction = OUTCOMES[key]
    return {"key": key, "outcome": outcome, "direction": direction, "findings": count, **more}


def no_edge_above(a_year_pct: float) -> str:
    """What a horizon reads where the run could not have seen an edge the size of its
    costs: the edge it could have seen, a year."""
    return f"no edge above {a_year_pct:.1f}% a year; {SMALLER_NOT_TOLD}"


def _a_year_pct(bp: float, horizon: str) -> float:
    """An edge in bp a holding as % a year (a holding within the session counts as one
    session, as the bar does)."""
    held = max(1, parse_horizon(horizon).sessions_spanned)
    return round(bp * SESSIONS_A_YEAR / held / 100, 3)


def read_score_into_g10(
    *,
    cells: list[dict[str, Any]],
    rows: Sequence[Mapping[str, Any]],
    cost_bp: float,
    pieces: Collection[str],
    reach: Mapping[tuple[str, str, str], Mapping[str, Any]],
    history_feed: str | None = None,
    traded_feed: str | None = None,
) -> dict[str, Any]:
    """Marks each cell ``finding`` and ``tradeable``, puts beside it what the run could
    see of it, and says which outcomes of the rule apply. ``rows``: the screen's row
    facts; ``pieces``: the groups of sessions the screen was run with.

    ``reach``: for each cell, by its row, horizon and kind of return, what the run could
    see of it as one of the run's cells (``passes_alone_bp`` and ``found_4_in_5_bp``, as
    ``reach.py`` reports them), from the same bars and settings as the run.
    ``history_feed``, ``traded_feed``: reported; they decide nothing here."""
    on_volume = sorted(row["id"] for row in rows if row.get("reads_volume"))
    if on_volume:
        raise ValueError(f"this rule has no word for a row that reads volume: {on_volume}")

    # Without both halves no cell can be shown to hold on each: that is not "no findings".
    readable = all(half in pieces for half in HALVES)
    predicts = {row["id"]: row["predicts"] for row in rows}
    for cell in cells:
        cell["finding"] = readable and is_finding(cell, HALVES)
        cell["tradeable"] = bool(cell["finding"] and cell["edge_less_cost_bp"] > 0)
        cell["reach"] = dict(reach.get((cell["row"], cell["horizon"], cell["returns"]), {}))

    found = found_rows(cells, predicts)
    higher = [entry for entry in found if entry["predicts"] == "higher"]
    lower = [entry for entry in found if entry["predicts"] == "lower"]

    horizons = by_horizon(cells, cost_bp, bar_bp=lambda horizon: bar_bp_for(horizon, cost_bp))
    # The horizons with no finding, by what each reads.
    held_back: list[str] = []
    pays: list[str] = []
    above: list[str] = []
    for horizon in horizons:
        here = (horizon["scale"], horizon["horizon"])
        tested = [
            cell for cell in cells if cell["tested"] and (cell["scale"], cell["horizon"]) == here
        ]
        # At the horizon's middle cell, as its luck is read on a long daily history. None
        # where a cell has no reach: it could not pass, or the reach was not given.
        sees: dict[str, float | None] = {}
        for key in ("passes_alone_bp", "found_4_in_5_bp"):
            values = [cell["reach"].get(key) for cell in tested]
            sees[key] = (
                round(float(np.median(values)), 4)
                if values and all(value is not None for value in values)
                else None
            )
        reach_bp = sees["found_4_in_5_bp"]
        horizon["passes_alone_bp"] = sees["passes_alone_bp"]
        horizon["reach_bp"] = reach_bp
        horizon["reach_a_year_pct"] = (
            None if reach_bp is None else _a_year_pct(reach_bp, horizon["horizon"])
        )
        horizon["bar_a_year_pct"] = _a_year_pct(horizon["bar_bp"], horizon["horizon"])
        horizon["sees_the_bar"] = None if reach_bp is None else bool(reach_bp <= horizon["bar_bp"])
        if horizon["reads"] in ("nothing there", NOT_ENOUGH_DATA):
            # No finding: read against the reach, not against luck's upper end. Unless a
            # cell passes the control here: the run saw an edge, and it is not "no edge".
            if any(cell["passes"] for cell in tested):
                horizon["reads"] = PASSES_NOT_A_FINDING
                held_back.append(horizon["horizon_label"])
            elif reach_bp is None:
                horizon["reads"] = CANNOT_PASS
            elif horizon["sees_the_bar"]:
                horizon["reads"] = NO_EDGE_PAYS
                pays.append(horizon["horizon_label"])
            else:
                horizon["reads"] = no_edge_above(horizon["reach_a_year_pct"])
                above.append(
                    f"{horizon['horizon_label']} ({horizon['reach_a_year_pct']:.1f}% a year)"
                )

    applies: list[dict[str, Any]] = []
    note: str | None = None
    if not readable:
        note = (
            "not read: the rule needs the first and the second half of the sessions, and "
            "this run had " + (", ".join(sorted(pieces)) or "neither")
        )
    elif higher:
        tradeable = [entry for entry in higher if entry["tradeable"]]
        if tradeable:
            applies.append(
                _outcome(
                    "score_tradeable",
                    len(tradeable),
                    horizons=[entry["horizon_label"] for entry in tradeable],
                )
            )
        else:
            applies.append(_outcome("all_under_cost", len(higher)))
    elif lower:
        applies.append(_outcome("only_lower", len(lower)))
    else:
        if held_back:
            applies.append(_outcome("passes_not_a_finding", 0, horizons=held_back))
        if pays:
            applies.append(_outcome("no_edge_to_pay_costs", 0, horizons=pays))
        if above:
            applies.append(_outcome("no_edge_above_reach", 0, horizons=above))
        if len(applies) > 1:
            note = "the horizons read differently: each outcome covers the horizons listed with it"
        elif not applies:
            note = "no cell could be read: none was tested, or none could pass the control"

    return {
        "rule": RULE,
        "readable": readable,
        "cost_bp": cost_bp,
        "bar": BAR,
        # A horizon with no finding is read against what the run could see there.
        "reads_against": "reach",
        "finding_means": CANDIDATE,
        "history_feed": history_feed,
        "traded_feed": traded_feed,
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
