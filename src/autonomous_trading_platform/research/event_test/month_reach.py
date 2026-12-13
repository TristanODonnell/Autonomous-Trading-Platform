"""What a run of a month idea could see, worked out before its result is read.

The same question the screen's ``reach.py`` answers for a library, for an idea held by
the calendar month (``gap.py``): how large would the gap between the two baskets have to
be for this run to find it? Read from luck's draws alone. **No edge and no p-value of
the idea is read out**: nothing its card could be tuned on (``READ_OUT_NOWHERE``).

- **Passes alone**: the gap above which the run passes its control.
- **Found four times in five**: the true gap that clears that in four worlds of five.
  The number to hold the idea to: a published gap smaller than this is one the run
  would mostly miss, and "nothing found" would then say little.
- Each as a gap a session, a month and a year (252 sessions): what a book always in the
  first basket earns over one always in the second, before costs.
- **A month is the sessions a held month has**, counted or not: the size of a month
  whose sessions are all counted, which is what a paper's figure a month is. Where a
  basket is too thin on some days (the earnings month: few companies announce in June,
  September and December), those days are held and not counted. Spread over them too,
  the same gap a session would read smaller a month than it is, and smaller beside the
  paper. With every held session counted (the dividend month) the two are one number.
- **Blind to which way the gap points, not quite to its size.** Luck flips the signs of
  whole weeks: it reads how large each week's gap is and never its sign. A true edge
  makes every week's gap a little larger, so the reach widens with it: by a few per
  cent at an edge the run would find four times in five, and less on a longer history.

**The planted check** (``gap.planted_check``): a known drift planted on placebos has to
be found as often as that arithmetic says, and with nothing planted about ``q`` of them
may pass. Only counts are read out.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any

import numpy as np

from autonomous_trading_platform.research.signal_screen.reach import (
    FOUND_SHARE,
    READ_OUT_NOWHERE,
    SESSIONS_A_YEAR,
    Reach,
)
from autonomous_trading_platform.research.signal_screen.statistics import FLIP_BLOCK_SESSIONS

from .gap import (
    Books,
    Gap,
    GapMeasure,
    Returns,
    daily_gap,
    gap_luck,
    gap_reach,
    month_books,
    planted_check,
)
from .ideas import Idea, words_of
from .predicted_month import PredictedMonths

__all__ = ["READ_OUT_NOWHERE", "render_month_reach", "run_month_reach"]


def _month_label(number: int) -> str:
    return f"{number // 12:04d}-{number % 12 + 1:02d}"


def _spread(values: Sequence[int] | np.ndarray) -> dict[str, float] | None:
    if len(values) == 0:
        return None
    return {
        "fewest": int(np.min(values)),
        "middle": float(np.median(values)),
        "most": int(np.max(values)),
    }


def sizes(a_session: float | None, sessions_a_month: float) -> dict[str, float] | None:
    """A gap a session, as basis points a session and per cent a month and a year."""
    if a_session is None:
        return None
    return {
        "bp_a_session": round(a_session * 1e4, 3),
        "pct_a_month": round(a_session * sessions_a_month * 100, 3),
        "pct_a_year": round(a_session * SESSIONS_A_YEAR * 100, 2),
    }


def held_and_counted(
    found: PredictedMonths, books: Books, gap: Gap, sessions: Sequence[date]
) -> tuple[dict[str, Any], float]:
    """The months held, the sessions counted and the baskets' sizes, as a report says
    them, and the sessions a held month has: what a size a month is of (module
    docstring). Which days are counted is read, and no return: the reach and the run
    say these alike (``month_run.py``)."""
    counted = np.flatnonzero(gap.counted)
    held = (books.on | books.off).any(axis=1)
    months = max(len(books.months), 1)
    # Every session counted is one held: both baskets have names with a move.
    sessions_a_month = int(held.sum()) / months
    facts: dict[str, Any] = {
        "months": {
            "held": len(books.months),
            "first": _month_label(int(found.months[books.months[0]])) if books.months else None,
            "last": _month_label(int(found.months[books.months[-1]])) if books.months else None,
            # Months whose prediction reads back past the start of the dates.
            "not_known": int((~found.known).sum()),
        },
        "sessions": {
            "counted": len(counted),
            "first": sessions[int(counted[0])].isoformat() if len(counted) else None,
            "last": sessions[int(counted[-1])].isoformat() if len(counted) else None,
            # Held, and one basket too thin or the market's move not known.
            "held_and_not_counted": int((held & ~gap.counted).sum()),
            # The sessions counted, over the months held.
            "a_month": round(len(counted) / months, 2),
        },
        "baskets": {
            # Names entered on each side, month by month.
            "predicted": _spread(books.on_names),
            "others": _spread(books.off_names),
            "names_ever_held": int((books.on | books.off).any(axis=0).sum()),
        },
    }
    return facts, sessions_a_month


def luck_facts(measure: GapMeasure) -> dict[str, Any]:
    return {
        "tested": measure.tested,
        "reason": measure.reason,
        "draws": measure.flips,
        "blocks": measure.blocks,
        "block_sessions": FLIP_BLOCK_SESSIONS,
    }


def reach_sizes(reach: Reach | None, sessions_a_month: float) -> dict[str, Any] | None:
    if reach is None:
        return None
    return {
        "found_share": FOUND_SHARE,
        "passes_alone": sizes(reach.passes_alone, sessions_a_month),
        "found_4_in_5": sizes(reach.found_4_in_5, sessions_a_month),
        "luck_sd": sizes(reach.luck_sd, sessions_a_month),
    }


def run_month_reach(
    found: PredictedMonths,
    returns: Returns,
    *,
    idea: Idea,
    sessions: Sequence[date],
    placebos: int = 0,
    flips: int | None = None,
    seed: int | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """What a run of ``idea`` could see on these months and returns, and, with
    ``placebos``, how often a drift planted on that many placebos is found. ``flips``
    and ``seed`` other than the idea's own make it a rehearsal."""
    draws = idea.flips if flips is None else flips
    stream = idea.seed if seed is None else seed
    books = month_books(found, returns)
    gap = daily_gap(books, returns, min_basket=idea.min_basket)
    # Luck alone: the idea's edge is not worked out here, so nothing can read it out.
    measure = gap_luck(gap.gap, flips=draws, seed=stream)
    reach = gap_reach(measure, cells=idea.cells, q=idea.q)
    facts, sessions_a_month = held_and_counted(found, books, gap, sessions)

    report: dict[str, Any] = {
        "idea": idea.describe(),
        "settings": {
            "flips": draws,
            "seed": stream,
            "cells": idea.cells,
            "q": idea.q,
            "rehearsal": (draws, stream) != (idea.flips, idea.seed),
        },
        **facts,
        "luck": luck_facts(measure),
        "reach": reach_sizes(reach, sessions_a_month),
        "placebos": None,
    }
    if placebos and measure.tested:
        if progress is not None:
            progress(f"a drift planted on {placebos} placebos")
        check = planted_check(
            found,
            returns,
            placebos=placebos,
            flips=draws,
            seed=stream,
            cells=idea.cells,
            q=idea.q,
            min_basket=idea.min_basket,
        )
        report["placebos"] = {
            "made": check.placebos,
            "tested": check.tested,
            "nothing_planted": {
                "passing": check.passing_unplanted,
                "expected": round(check.expected_unplanted, 1),
            },
            "planted": [
                {
                    "times_found_4_in_5": planted.multiple,
                    "found": planted.found,
                    "expected": round(planted.expected, 1),
                }
                for planted in check.planted
            ],
        }
    return report


def size_line(label: str, size: Mapping[str, float] | None) -> str:
    if size is None:
        return f"  {label}: cannot pass at this many cells, however large"
    return (
        f"  {label}: {size['pct_a_year']:.2f}% a year "
        f"({size['pct_a_month']:.3f}% a month, {size['bp_a_session']:.2f} bp a session)"
    )


def held_lines(report: Mapping[str, Any]) -> list[str]:
    """The months held, the sessions counted and the names a month, as lines."""
    months, sessions, baskets = report["months"], report["sessions"], report["baskets"]
    words = words_of(report["idea"])
    lines = [
        f"Months held: {months['held']} ({months['first']} to {months['last']}); "
        f"sessions counted: {sessions['counted']} ({sessions['first']} to {sessions['last']}), "
        f"{sessions['a_month']} a month",
    ]
    not_counted = sessions["held_and_not_counted"]
    if not_counted:
        # Said only where it is so: with every held session counted there is one figure.
        a_held_month = (sessions["counted"] + not_counted) / max(months["held"], 1)
        lines.append(
            f"  {not_counted} sessions held are not counted (a basket under "
            f"{report['idea']['min_basket']} names, or the market's move not known): a size "
            f"a month is of the {a_held_month:.2f} sessions a month holds"
        )
    out = (report.get("source") or {}).get("index_members_out")
    if out is not None:
        # Said only for an idea that leaves them out (``Idea.index_members_out``).
        lines.append(
            f"Members that are the index's, not counted: {out['names']} (the hash of their "
            f"names {out['sha256'][:12]}); members left: {out['members_left']}"
        )
    if baskets["predicted"] is not None and baskets["others"] is not None:
        lines.append(
            f"Names a month: {words.predicted} {baskets['predicted']['middle']:.0f} "
            f"({baskets['predicted']['fewest']} to {baskets['predicted']['most']}); "
            f"{words.others} {baskets['others']['middle']:.0f} ({baskets['others']['fewest']} to "
            f"{baskets['others']['most']}); {baskets['names_ever_held']} names held in all"
        )
    return lines


def reach_lines(report: Mapping[str, Any]) -> list[str]:
    """What the run could see, as lines; ``report["reach"]`` is not None."""
    settings, luck, reach = report["settings"], report["luck"], report["reach"]
    return [
        f"Luck: {luck['draws']} draws, the signs of {luck['blocks']} blocks of "
        f"{luck['block_sessions']} sessions flipped",
        f"As one of {settings['cells']} cell(s), {settings['q']:.0%} of passes allowed to be luck:",
        size_line("passes alone above", reach["passes_alone"]),
        size_line("found four times in five at", reach["found_4_in_5"]),
        size_line("luck is this wide (one standard deviation)", reach["luck_sd"]),
    ]


def render_month_reach(report: Mapping[str, Any]) -> str:
    """The report as lines to read. Holds no result of the idea."""
    idea, settings = report["idea"], report["settings"]
    luck, reach, placebos = report["luck"], report["reach"], report["placebos"]
    lines = [
        f"What a run of {idea['name']} could see (card {idea['hash'][:12]})",
        f"  {idea['said']}",
        "  No edge and no p-value of the idea is read out here.",
    ]
    if settings["rehearsal"]:
        lines.append(
            f"  A rehearsal: {settings['flips']} draws, seed {settings['seed']} "
            "(not the card's own)."
        )
    lines += ["", *held_lines(report), ""]
    if reach is None:
        lines.append(f"Not tested: {luck['reason']}")
        return "\n".join(lines)
    lines += reach_lines(report)
    if placebos is not None:
        nothing = placebos["nothing_planted"]
        lines += [
            "",
            f"Planted check on {placebos['tested']} placebos (of {placebos['made']} made):",
            f"  nothing planted: {nothing['passing']} pass ({nothing['expected']} expected)",
        ]
        lines += [
            f"  a drift of {planted['times_found_4_in_5']} times the placebo's own "
            f'"found four times in five": found on {planted["found"]} '
            f"({planted['expected']} expected)"
            for planted in placebos["planted"]
        ]
    return "\n".join(lines)
