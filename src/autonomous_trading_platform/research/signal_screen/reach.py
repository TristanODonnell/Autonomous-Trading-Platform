"""What a screen could see, worked out before its result is read.

A screen that finds nothing has said something only if it could have seen an edge worth
having. Library v2 on ten years of daily bars could not: a row had to beat the other
names by about a tenth a year, alone, to pass (research plan, "The signal screen,
library v2, on the SIP daily history"). That was worked out after the run. This module
works it out before one, for any library, kind of return and number of cells, and reads
out **no edge, no p-value and no hit rate**: nothing a later library could be tuned on.

**Why it can be known first.** A cell's p-value is the share of luck's draws its edge
does not clear (``statistics.py``). The draws come from the size of each week's returns
under the row's firings and from a fixed seed, not from which way the edge points. So
the edge a cell needs is one of its own draws, and the run that follows will hold it to
exactly that number.

- **Passes alone**: the edge above which the cell passes the control whatever every
  other cell shows. Benjamini-Hochberg passes the smallest p-value of ``cells`` when it
  is at most ``q / cells``; with n draws that allows ``allowed_draws`` of them to reach
  the edge, so the edge has to clear the next largest draw. A measured edge of exactly
  this size is a coin toss: luck adds to it as often as it takes away.
- **Found four times in five**: the true edge that clears it in four worlds of five,
  taking luck to add to a true edge what it adds to none: the threshold less luck's
  20th percentile. This is the number to hold a design to.
- **A year**: an edge per holding times the holdings in a year (252 sessions over the
  sessions held). It is what a book always in the row's names would earn over holding
  them on their other days, before costs.

**The planted check.** The two numbers above are arithmetic on the engine's own luck. A
finding also has to show in both halves and in half the names (``reading.py``), and the
arithmetic says nothing of those. So a known drift is planted in the real returns and
the whole rule is run on it. It is planted on a **placebo**, never on a row itself: a
row's own firings moved to other names (``moved_to_other_names``). A plant on a real
row would be found at the threshold less the row's real edge, which reads that edge
out. A placebo keeps the row's days, its runs and its share of names, and has no link
left between a name's signal and that name's return; what it shows is luck and the
plant. Only on returns the market is taken off: on raw returns the days a row fires on
can time the market, and a placebo that keeps the days keeps that. A row can have
several placebos, each another handing-round of its firings (``placebos_a_row``): a
library of one row has no other way to more than one.

**The drift planted.** After each firing the name's return gains an amount over each of
the sessions the holding runs (``drift_after``), so a held return and the one-session
returns luck is measured on tell the same story. The amount is set so the measured edge
rises by the wanted size: a firing's own other days hold some of the drift too, and the
edge is what is left over them.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

import numpy as np

from .library import Library, Row
from .panel import HORIZONS, ForwardGrid, Horizon, Panel, Scale
from .reading import is_finding
from .report import left_out_lines
from .screen import (
    ScreenSettings,
    cell_record,
    check_kinds,
    grids_for,
    measure_cell,
)
from .statistics import CellResult, name_edges

SESSIONS_A_YEAR = 252
# The share of worlds a true edge of the size reported is found in.
FOUND_SHARE = 0.8
# The planted check: drifts of these many times the placebo's own "found four times in
# five" edge. Half of it should mostly be missed, and half as much again mostly found.
PLANT_MULTIPLES = (0.5, 1.0, 1.5)
# The drift used to measure how much of a planted drift reaches the edge.
PLANT_UNIT = 1e-3
# A placebo that fires so often that under this share of a drift reaches its edge is
# not planted on: its other days are nearly all firings too.
MIN_PLANT_GAIN = 0.05
# The kinds of return a placebo is planted on (module docstring).
PLACEBO_KINDS = ("excess", "residual")
# The stream of the seed the placebos are drawn from.
_PLACEBO_STREAM = 1

# Nothing with these in its name may be in a reach report (a test holds this).
READ_OUT_NOWHERE = ("edge", "p_value", "hit_rate", "after_firing", "other_days", "all_bars")


@dataclass(frozen=True)
class Reach:
    # As fractions (0.0007 is 7 bp), for one holding. None: the cell cannot pass at
    # this many cells, however large its edge (too few draws of luck for the control).
    passes_alone: float | None
    found_4_in_5: float | None
    luck_sd: float


def allowed_draws(*, draws: int, cells: int, q: float) -> int:
    """How many of ``draws`` draws of luck may reach an edge that still passes alone
    among ``cells``: the most that keeps ``(1 + reached) / (1 + draws)`` at or under
    ``q / cells``, compared as the control compares. -1: not even none."""
    if draws < 1 or cells < 1 or not 0 < q < 1:
        raise ValueError("draws and cells are positive, q between 0 and 1")
    limit = 1 / cells * q  # as benjamini_hochberg writes it for the first rank
    allowed = math.floor(limit * (1 + draws) - 1 + 1e-9)
    while allowed >= 0 and (1 + allowed) / (1 + draws) > limit:
        allowed -= 1
    while (2 + allowed) / (1 + draws) <= limit:
        allowed += 1
    return allowed


def reach_of(luck: np.ndarray, *, cells: int, q: float) -> Reach:
    """What a cell with these draws of luck could see as one of ``cells`` cells."""
    luck = np.asarray(luck, dtype=float)
    spread = float(luck.std())
    allowed = allowed_draws(draws=len(luck), cells=cells, q=q)
    if allowed < 0:
        return Reach(passes_alone=None, found_4_in_5=None, luck_sd=spread)
    # An edge above the (allowed + 1)-th largest draw is reached by at most ``allowed``.
    threshold = float(np.partition(luck, len(luck) - 1 - allowed)[len(luck) - 1 - allowed])
    found = threshold - float(np.percentile(luck, 100 * (1 - FOUND_SHARE)))
    return Reach(passes_alone=threshold, found_4_in_5=found, luck_sd=spread)


def found_share(luck: np.ndarray, *, threshold: float, edge: float) -> float:
    """The share of worlds a true edge of this size passes alone in: luck adds one of
    its draws to it, and the sum has to clear the threshold."""
    return float((np.asarray(luck) > threshold - edge).mean())


def a_year(edge: float, sessions_held: int) -> float:
    """An edge per holding as an edge a year (a holding within the session counts as
    one session, as the bar does)."""
    return edge * SESSIONS_A_YEAR / max(1, sessions_held)


def moved_to_other_names(condition: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """A row's condition with every name's firings handed to another name (names are
    the last axis; no name keeps its own). The days, the runs and the share of names
    firing stay; the link between a name's signal and its own return does not."""
    names = condition.shape[-1]
    if names < 2:
        raise ValueError("a placebo needs at least two names")
    ring = rng.permutation(names)
    source = np.empty(names, dtype=np.int64)
    source[ring] = np.roll(ring, 1)  # each name takes the firings of the one before it
    return condition[..., source]


def placebos_a_row(plants: int, rows: int, rng: np.random.Generator) -> np.ndarray:
    """How many placebos are made of each row, ``plants`` in all.

    Up to one a row: that many rows, drawn without a row twice. More than there are
    rows: every row has the same number, and what is left over goes one each to rows
    drawn the same way. A library of one row has all of them: one placebo is one draw
    of luck at each horizon, and says nothing of how often a drift is found.

    Several placebos of one row hand its firings round the names anew each time, and
    keep its days. They are not as many separate checks as their number: what the names
    do together on those days is in every one of them."""
    if plants < 0 or rows < 1:
        raise ValueError("plants cannot be negative, and there is at least one row")
    # The first draw is the one made before a row could have several: a reach asked for
    # with no more placebos than rows draws the same ones as it did then.
    each = np.bincount(rng.choice(rows, size=min(plants, rows), replace=False), minlength=rows)
    if plants > rows:
        more, odd = divmod(plants - rows, rows)
        each = each + more
        if odd:
            each[rng.choice(rows, size=odd, replace=False)] += 1
    return each


def drift_after(fired: np.ndarray, hold: int) -> tuple[np.ndarray, np.ndarray]:
    """What a drift of 1 a holding, spread evenly over the ``hold`` sessions after each
    firing, adds to the returns of the same position. First: to each one-session return
    (``1 / hold`` for every firing still held over it). Second: to each return held
    ``hold`` sessions (the first, added up over its own holding). Sessions-first, as a
    grid is. Firings that overlap add up, as their holdings would."""
    hold = max(1, hold)
    sessions = fired.shape[0]
    nothing = np.zeros_like(fired[:1])
    running = np.cumsum(np.concatenate([nothing, fired], axis=0), axis=0)
    first = np.maximum(np.arange(1, sessions + 1) - hold, 0)
    step = (running[1:] - running[first]) / hold
    running = np.cumsum(np.concatenate([nothing, step], axis=0), axis=0)
    last = np.minimum(np.arange(sessions) + hold, sessions)
    return step, running[last] - running[:sessions]


def _bp(value: float | None) -> float | None:
    return None if value is None else round(value * 1e4, 4)


def _pct(value: float | None) -> float | None:
    return None if value is None else round(value * 100, 3)


def _reach_record(
    row: Row,
    horizon: Horizon,
    kind: str,
    result: CellResult,
    cells_tried: Sequence[int],
    q: float,
) -> dict[str, Any]:
    held = horizon.sessions_spanned
    record: dict[str, Any] = {
        "row": row.id,
        "scale": row.scale,
        "horizon": horizon.key,
        "horizon_label": horizon.label,
        "returns": kind,
        "tested": result.tested,
        "reason": result.reason,
        "firings": result.firings,
        "sessions_held": held,
        "flips": result.flips,
        "flip_blocks": result.flip_blocks,
        "luck_parts": "days" if result.by_day else "sessions",
        "luck_sd_bp": None,
        "reach": {},
    }
    if not result.tested or result.luck is None:
        return record
    for cells in cells_tried:
        reach = reach_of(result.luck, cells=cells, q=q)
        record["luck_sd_bp"] = _bp(reach.luck_sd)
        record["reach"][str(cells)] = {
            "passes_alone_bp": _bp(reach.passes_alone),
            "found_4_in_5_bp": _bp(reach.found_4_in_5),
            "passes_alone_a_year_pct": (
                None if reach.passes_alone is None else _pct(a_year(reach.passes_alone, held))
            ),
            "found_4_in_5_a_year_pct": (
                None if reach.found_4_in_5 is None else _pct(a_year(reach.found_4_in_5, held))
            ),
        }
    return record


def _by_horizon(
    cells: Sequence[Mapping[str, Any]], cells_tried: Sequence[int], cost: float
) -> list[dict[str, Any]]:
    """For each kind of return at each horizon: across its tested cells, the quarters
    of the edge found four times in five, a year."""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for cell in cells:
        entry = seen.setdefault(
            (cell["returns"], cell["horizon"]),
            {
                "returns": cell["returns"],
                "horizon": cell["horizon"],
                "horizon_label": cell["horizon_label"],
                "cells": 0,
                "tested": 0,
                # The cost for every session held, a year: the same at every horizon.
                "bar_a_year_pct": _pct(
                    a_year(cost * max(1, cell["sessions_held"]), cell["sessions_held"])
                ),
                "found_4_in_5_a_year_pct": {},
                "_values": {str(count): [] for count in cells_tried},
            },
        )
        entry["cells"] += 1
        if not cell["tested"]:
            continue
        entry["tested"] += 1
        for count, reach in cell["reach"].items():
            entry["_values"][count].append(reach["found_4_in_5_a_year_pct"])
    out = []
    for entry in seen.values():
        values = entry.pop("_values")
        for count, found in values.items():
            can = sorted(value for value in found if value is not None)
            quarters = np.percentile(can, [25, 50, 75]) if can else [None, None, None]
            entry["found_4_in_5_a_year_pct"][count] = {
                "cannot_pass": len(found) - len(can),
                "sharpest_quarter": None if quarters[0] is None else round(float(quarters[0]), 2),
                "middle": None if quarters[1] is None else round(float(quarters[1]), 2),
                "bluntest_quarter": None if quarters[2] is None else round(float(quarters[2]), 2),
            }
        out.append(entry)
    return out


def _planted(grid: ForwardGrid, kind: str, plant: np.ndarray) -> ForwardGrid:
    changed: dict[str, Any] = {kind: getattr(grid, kind) + plant}
    return replace(grid, **changed)


def _plant_on(
    row: Row,
    placebo: np.ndarray,
    horizon: Horizon,
    kind: str,
    *,
    number: int,
    grids: Mapping[str, ForwardGrid],
    steps: ForwardGrid | None,
    settings: ScreenSettings,
    groups: Mapping[str, np.ndarray],
    cells: int,
) -> dict[str, Any]:
    """One placebo at one horizon on one kind of return: its own reach, then a drift of
    each multiple of it planted and read by the whole rule. ``number``: which of the
    row's placebos it is (1, unless the row has several)."""
    record: dict[str, Any] = {
        "firings_of": row.id,
        "placebo": number,
        "horizon": horizon.key,
        "horizon_label": horizon.label,
        "returns": kind,
        "planted": False,
        "reason": None,
        "target_bp": None,
        "share_of_drift_measured": None,
        "multiples": {},
    }
    fired = np.where(np.isfinite(placebo), np.nan_to_num(placebo) > 0, False).astype(float)
    step, held = drift_after(fired, horizon.sessions_spanned)

    def measured(amount: float, **more: Any) -> tuple[CellResult, int, np.ndarray]:
        """The placebo measured with a drift of ``amount`` a holding planted after its
        firings, in the direction the row declares (0: as the returns are)."""
        if amount == 0:
            return measure_cell(
                row, placebo, horizon, kind, grids=grids, steps=steps, settings=settings, **more
            )
        return measure_cell(
            row,
            placebo,
            horizon,
            kind,
            grids={horizon.key: _planted(grids[horizon.key], kind, row.direction * amount * held)},
            steps=None if steps is None else _planted(steps, kind, row.direction * amount * step),
            settings=settings,
            **more,
        )

    base, _, _ = measured(0.0, keep_luck=True)
    if not base.tested or base.luck is None or base.edge is None:
        record["reason"] = base.reason or "not tested"
        return record
    reach = reach_of(base.luck, cells=cells, q=settings.q)
    if reach.passes_alone is None or reach.found_4_in_5 is None:
        record["reason"] = f"cannot pass among {cells} cells with {len(base.luck)} draws of luck"
        return record
    unit, _, _ = measured(PLANT_UNIT)
    if not unit.tested or unit.edge is None:
        record["reason"] = unit.reason or "not tested once planted"
        return record
    gain = (unit.edge - base.edge) / PLANT_UNIT
    if gain < MIN_PLANT_GAIN:
        record["reason"] = "fires too often for a drift after it to show over its other days"
        return record

    record.update(
        planted=True,
        target_bp=_bp(reach.found_4_in_5),
        share_of_drift_measured=round(float(gain), 4),
    )
    pieces = tuple(groups)
    for multiple in PLANT_MULTIPLES:
        wanted = multiple * reach.found_4_in_5
        result, apart, returns = measured(wanted / gain, groups=groups)
        passes = finding = False
        if result.tested and result.p_value is not None:
            names = name_edges(placebo, returns, direction=row.direction, apart=apart)
            cell = cell_record(row, horizon, kind, result, names, settings.round_trip_cost)
            cell["passes"] = passes = bool(result.p_value <= 1 / cells * settings.q)
            finding = bool(is_finding(cell, pieces))
        record["multiples"][str(multiple)] = {
            "passes_alone": passes,
            "finding": finding,
            # What the arithmetic says, from the placebo's own luck before the plant.
            "expected_to_pass": round(
                found_share(base.luck, threshold=reach.passes_alone, edge=wanted), 4
            ),
        }
    return record


def _plants_summary(planted: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for kind in sorted({record["returns"] for record in planted}):
        done = [record for record in planted if record["returns"] == kind and record["planted"]]
        entry: dict[str, Any] = {
            "returns": kind,
            "placebos": sum(1 for record in planted if record["returns"] == kind),
            "planted": len(done),
            "multiples": {},
        }
        for multiple in PLANT_MULTIPLES:
            read = [record["multiples"][str(multiple)] for record in done]
            entry["multiples"][str(multiple)] = {
                "passes_alone": sum(1 for one in read if one["passes_alone"]),
                "findings": sum(1 for one in read if one["finding"]),
                "expected_to_pass": (
                    round(sum(one["expected_to_pass"] for one in read), 1) if read else None
                ),
            }
        out.append(entry)
    return out


def run_reach(
    *,
    panels: Mapping[Scale, Panel],
    library: Library,
    kinds: Sequence[str],
    cells_tried: Sequence[int],
    groups: Mapping[str, np.ndarray] | None = None,
    settings: ScreenSettings | None = None,
    horizons: Mapping[Scale, Sequence[Horizon]] = HORIZONS,
    sensitivity: Mapping[Scale, np.ndarray] | None = None,
    plants: int = 0,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """What ``library`` could see on ``panels``, on each of ``kinds`` of return, if the
    run tested each of ``cells_tried`` cells in all. ``plants``: how many placebos are
    made and planted on, at the first of ``cells_tried``: one of each of that many rows,
    and several a row when there are more of them than rows (``placebos_a_row``);
    ``groups``: the pieces a planted finding has to show on (the halves of a long
    history)."""
    settings = settings or ScreenSettings()
    groups = dict(groups or {})
    sensitivity = dict(sensitivity or {})
    check_kinds(kinds, sensitivity_given=all(scale in sensitivity for scale in panels))
    if not cells_tried or any(int(count) != count or count < 1 for count in cells_tried):
        raise ValueError("cells_tried is one or more whole numbers of cells, each at least 1")
    if plants < 0:
        raise ValueError("plants cannot be negative")

    rng = np.random.default_rng([settings.seed, _PLACEBO_STREAM])
    scales: dict[str, Any] = {}
    cells: list[dict[str, Any]] = []
    planted: list[dict[str, Any]] = []
    rows_run = 0
    for scale, panel in panels.items():
        rows = library.on_scale(scale)
        if not rows:
            continue
        grids, steps = grids_for(panel, horizons[scale], sensitivity.get(scale))
        scales[scale] = {
            "sessions": panel.shape[0],
            "names": len(panel.symbols),
            "horizons": [horizon.key for horizon in horizons[scale]],
        }
        for index, row in enumerate(rows, start=1):
            if progress is not None:
                progress(f"reach {scale} {index}/{len(rows)} {row.id}")
            condition = row.grid(panel)
            rows_run += 1
            for horizon in horizons[scale]:
                for kind in kinds:
                    result, _, _ = measure_cell(
                        row,
                        condition,
                        horizon,
                        kind,
                        grids=grids,
                        steps=steps,
                        settings=settings,
                        keep_luck=True,
                    )
                    cells.append(_reach_record(row, horizon, kind, result, cells_tried, settings.q))

        placebo_kinds = [kind for kind in kinds if kind in PLACEBO_KINDS]
        each = placebos_a_row(plants, len(rows), rng)
        made = 0
        for place in np.flatnonzero(each).tolist() if placebo_kinds else []:
            row = rows[place]
            condition = row.grid(panel)
            for number in range(1, int(each[place]) + 1):
                made += 1
                if progress is not None:
                    progress(f"plant {scale} {made}/{int(each.sum())} on the firings of {row.id}")
                placebo = moved_to_other_names(condition, rng)
                for horizon in horizons[scale]:
                    for kind in placebo_kinds:
                        planted.append(
                            _plant_on(
                                row,
                                placebo,
                                horizon,
                                kind,
                                number=number,
                                grids=grids,
                                steps=steps,
                                settings=settings,
                                groups=groups,
                                cells=int(cells_tried[0]),
                            )
                        )

    return {
        "what": ("what the screen could see: no edge, p-value or hit rate of any row is read out"),
        "library": {
            "name": library.name,
            "hash": library.content_hash(),
            "rows": len(library.rows),
            "rows_run": rows_run,
        },
        "settings": {
            **asdict(settings),
            "declared": settings == ScreenSettings(),
            "returns": list(kinds),
            "cells_tried": [int(count) for count in cells_tried],
            "found_share": FOUND_SHARE,
            "sessions_a_year": SESSIONS_A_YEAR,
            "pieces": sorted(groups),
        },
        "scales": scales,
        "cells": cells,
        "by_horizon": _by_horizon(cells, [int(c) for c in cells_tried], settings.round_trip_cost),
        "plants": {
            "cells": int(cells_tried[0]),
            "multiples": list(PLANT_MULTIPLES),
            "kinds": [kind for kind in kinds if kind in PLACEBO_KINDS],
            "placebos": planted,
            "summary": _plants_summary(planted),
        },
    }


_KIND_LABELS = {
    "excess": "less the other names",
    "residual": "less the market at the name's own sensitivity",
    "raw": "raw",
}


def render_reach(report: Mapping[str, Any]) -> str:
    """The reach report as text."""
    settings = report["settings"]
    library = report["library"]
    tried = [str(count) for count in settings["cells_tried"]]
    lines = [
        f"What the screen could see: library {library['name']}, {library['rows_run']} of "
        f"{library['rows']} rows",
        f"({settings['flips']:,} draws of luck, seed {settings['seed']}, false discovery rate "
        f"{settings['q']:.0%}"
        + ("" if settings["declared"] else "; NOT the declared settings")
        + ")",
        "No edge, p-value or hit rate of any row is read out: this is luck's draws alone.",
        "",
    ]
    source = report.get("source")
    if source:
        lines += [
            f"Read: {source['dataset_version']} (feed {source['feed']}), {source['sessions']:,} "
            f"sessions {source['first_session']} to {source['last_session']}, "
            f"{source['names']} names",
            *left_out_lines(source),
            "",
        ]
    lines += [
        "The smallest true edge found four times in five, in % a year, across the cells of",
        "each line: sharpest quarter / middle / bluntest quarter. Each column is the number",
        "of cells the run would test in all.",
        "",
        f"  {'returns':<46}{'held':<13}{'cells':>6}  "
        + "  ".join(f"{'if ' + count:>20}" for count in tried),
    ]
    bar = None
    for entry in report["by_horizon"]:
        bar = entry["bar_a_year_pct"]
        columns = []
        for count in tried:
            found = entry["found_4_in_5_a_year_pct"][count]
            if found["middle"] is None:
                columns.append(f"{'cannot pass':>20}")
            else:
                columns.append(
                    f"{found['sharpest_quarter']:>5.1f} /{found['middle']:>5.1f} /"
                    f"{found['bluntest_quarter']:>5.1f}".rjust(20)
                )
        lines.append(
            f"  {_KIND_LABELS.get(entry['returns'], entry['returns']):<46}"
            f"{entry['horizon_label']:<13}{entry['tested']:>6}  " + "  ".join(columns)
        )
    if bar is not None:
        lines += ["", f"The bar (the cost for every session held): {bar:.1f}% a year."]

    plants = report["plants"]
    if plants["summary"]:
        lines += [
            "",
            f"Planted on the real returns, on placebos (a row's firings moved to other names), "
            f"as one of {plants['cells']} cells:",
            f"  {'returns':<46}{'planted':>8}  {'drift, times the reach':>23}  "
            f"{'passes alone':>12}  {'expected':>8}  {'a finding':>9}",
        ]
        for entry in plants["summary"]:
            for multiple, read in entry["multiples"].items():
                expected = (
                    "" if read["expected_to_pass"] is None else f"{read['expected_to_pass']:.1f}"
                )
                lines.append(
                    f"  {_KIND_LABELS.get(entry['returns'], entry['returns']):<46}"
                    f"{entry['planted']:>8}  {multiple:>23}  {read['passes_alone']:>12}  "
                    f"{expected:>8}  {read['findings']:>9}"
                )
        skipped = [record for record in plants["placebos"] if not record["planted"]]
        if skipped:
            lines.append(f"  not planted on: {len(skipped)} (too few firings, or firing too often)")
    return "\n".join(lines)
