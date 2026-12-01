"""A screen's result as text: one table of edges per scale and kind of return, then
every cell that passed with what stands behind it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

_KIND_TITLES = {
    "excess": "less the mean of the names in force (which name, or when)",
    "raw": "the name's own return (what a strategy would have seen)",
    "residual": "less the market at the name's own sensitivity (what the picks add to it)",
}
_SCALE_TITLES = {"5min": "5-minute bars", "daily": "daily closes"}


def _table(
    header: Sequence[str], lines: Sequence[Sequence[str]], *, numbers: bool = True
) -> list[str]:
    """The first column to the left; the rest to the right when they are numbers."""
    widths = [max(len(str(line[i])) for line in [header, *lines]) for i in range(len(header))]
    out = []
    for line in [header, *lines]:
        first = str(line[0]).ljust(widths[0])
        rest = [
            str(value).rjust(widths[i + 1]) if numbers else str(value).ljust(widths[i + 1])
            for i, value in enumerate(line[1:])
        ]
        out.append("  ".join([first, *rest]).rstrip())
    out.insert(1, "  ".join("-" * width for width in widths))
    return out


def _edge(cell: Mapping[str, Any] | None) -> str:
    if cell is None:
        return ""
    if not cell["tested"]:
        return "n/t"
    return f"{cell['edge_bp']:+.2f}{'*' if cell['passes'] else ' '}"


def _number(value: float | None, pattern: str = "{:+.2f}") -> str:
    return "none" if value is None else pattern.format(value)


def describe_library(described: Mapping[str, Any]) -> str:
    """A library's rows as a table (``Library.describe()``). The exact condition of
    each row, with every setting, is in the JSON form."""
    out = [f"Library {described['name']}: {len(described['rows'])} rows", ""]
    out += _table(
        ["row", "family", "the idea", "return after"],
        [[row["id"], row["family"], row["reads"], row["predicts"]] for row in described["rows"]],
        numbers=False,
    )
    out += ["", f"hash {described['hash']}"]
    return "\n".join(out)


def left_out_lines(source: Mapping[str, Any]) -> list[str]:
    """What a long daily history left out for bars the provider has wrong
    (``history.LEFT_OUT``), in a line; the entries are in the JSON form. Nothing for a
    source that has no such list (5-minute bars, a report from before there was one)."""
    left_out = source.get("left_out")
    if not left_out:
        return []
    names = left_out["by_name"]
    if not names:
        return ["Left out for bars the provider has wrong: nothing (no listed bar is read)."]
    return [
        f"Left out for bars the provider has wrong: {left_out['decisions_not_counted']:,} "
        f"decisions ({left_out['share_of_decisions']:.2%}) of {len(names)} names "
        f"({', '.join(names)}), each from {left_out['sessions_before']} sessions before a "
        "listed bar until no look-back reads it."
    ]


def _standing(cell: Mapping[str, Any]) -> str:
    if cell.get("waits_for_feed"):
        return "a finding on volume the platform's feed does not carry: waits for the feed"
    if cell["tradeable"]:
        return "a finding, tradeable as is"
    if cell["finding"]:
        return "a finding, under the cost"
    return "passes, not a finding (one piece or most names lack it)"


def _against_the_reach(reading: Mapping[str, Any]) -> list[str]:
    """Each horizon of a rule that reads "no finding" against what the run could see
    there (``reading_score.py``): the edge it finds four times in five, beside the bar."""
    cells = reading.get("reach_cells")
    among = f" as one of its {cells} cells" if cells else ""
    out = [""]
    out += _table(
        [
            "horizon",
            "cells tested",
            "findings",
            "tradeable",
            "passes alone (bp)",
            "found 4 in 5 (bp)",
            "(% a year)",
            "bar (bp)",
            "(% a year)",
            "reads",
        ],
        [
            [
                f"{h['scale']} {h['horizon_label']}",
                str(h["cells_tested"]),
                str(h["findings"]),
                str(h["tradeable"]),
                _number(h["passes_alone_bp"]),
                _number(h["reach_bp"]),
                _number(h["reach_a_year_pct"], "{:.1f}"),
                _number(h["bar_bp"], "{:g}"),
                _number(h["bar_a_year_pct"], "{:.1f}"),
                h["reads"],
            ]
            for h in reading["by_horizon"]
        ],
    )
    out += [
        "A horizon with no finding is read against what the run could see there: the true "
        f"edge it finds four times in five{among}, from its own draws of luck, worked out "
        "before the result was read.",
        f"At or under the bar ({reading['bar']} at a {reading['cost_bp']:g} bp cost) it "
        "reads 'no edge large enough to pay its costs'; above the bar, 'no edge above' "
        "that size, and a smaller one could not be told.",
        "A cell that passes the control without one half or most of the names reads "
        "'passes the control, not a finding': not a candidate, and not 'no edge'.",
        "The score is read once on this history: another set of ideas or weights is "
        "another library, declared before it is read.",
    ]
    return out


def _reading_lines(reading: Mapping[str, Any]) -> list[str]:
    """Which outcomes of the rule apply, and what each horizon could have shown."""
    out = ["", f"Reading into G10 (rule {reading['rule']})"]
    if not reading["readable"]:
        return out + [reading["note"]]
    out.append(
        f"{reading['findings']} findings ({reading['tradeable']} tradeable as is; a row at "
        f"a horizon counts once, on either return): {reading['predicting_higher']} predict "
        f"a higher return, {reading['predicting_lower']} a lower one."
    )
    for outcome in reading["applies"]:
        out.append(f"- {outcome['outcome']} ({outcome['findings']}): {outcome['direction']}")
        for key in ("nothing_there", "not_enough_data", "horizons", "rows"):
            if outcome.get(key):
                out.append(f"    {key.replace('_', ' ')}: {', '.join(outcome[key])}")
    if reading["note"]:
        out.append(f"  ({reading['note']})")
    means = reading.get("finding_means")
    if means and reading["findings"]:
        out.append(f"  {means[0].upper()}{means[1:]}.")
    if reading.get("reads_against") == "reach":
        return out + _against_the_reach(reading)
    # A rule with a bar of its own per horizon (a long daily history) shows it; where the
    # bar is the cost at every horizon the lines are as stage 1 printed them.
    bar = reading.get("bar")
    # Findings held back on another feed's volume get a column where there are any.
    waiting = bool(reading.get("waiting_for_feed"))
    out.append("")
    out += _table(
        [
            "horizon",
            "cells tested",
            "findings",
            "tradeable",
            *(["wait for the feed"] if waiting else []),
            "luck reaches (bp)",
            *(["bar (bp)"] if bar else []),
            "above every draw (bp)",
            "reads",
        ],
        [
            [
                f"{h['scale']} {h['horizon_label']}",
                str(h["cells_tested"]),
                str(h["findings"]),
                str(h["tradeable"]),
                *([str(h.get("waiting_for_feed", 0))] if waiting else []),
                _number(h["luck_reaches_bp"]),
                *([_number(h["bar_bp"], "{:g}")] if bar else []),
                _number(h["above_every_draw_bp"]),
                h["reads"],
            ]
            for h in reading["by_horizon"]
        ],
    )
    if bar:
        short = reading.get("short_reads", "not enough data")
        last_word = (
            " (the last word for this library: no longer history is pulled for it)"
            if short != "not enough data"
            else ""
        )
        out.append(
            "A horizon with no finding reads 'nothing there' only where luck's upper end "
            f"(97.5%) stays under its bar, {bar} at a {reading['cost_bp']:g} bp cost; where "
            f"it reaches the bar, '{short}'{last_word}."
        )
    else:
        out.append(
            "A horizon with no finding reads 'nothing there' only where luck's upper end "
            f"(97.5%) stays under the {reading['cost_bp']:g} bp cost; where it reaches the "
            "cost, 'not enough data'."
        )
    out.append(
        "Passing the control on its own takes more: an edge above every draw of luck, the "
        "column beside it."
    )
    return out


def render_report(report: Mapping[str, Any]) -> str:
    library = report["library"]
    settings = report["settings"]
    summary = report["summary"]
    out = [
        f"Signal screen: library {library['name']} ({library['rows_run']} of "
        f"{library['rows']} rows run), hash {library['hash'][:12]}",
    ]
    if not library["complete"]:
        out.append("NOT THE WHOLE LIBRARY: a rehearsal, not the declared run.")
    if not settings["declared"]:
        out.append("NOT THE DECLARED SETTINGS (flips or seed changed): a rehearsal.")
    source = report.get("source")
    if source:
        feed = source.get("feed")
        out.append(
            f"Bars {source['dataset_version']}{f' (feed {feed})' if feed else ''}, "
            f"{source['first_session']} to "
            f"{source['last_session']} ({source['sessions']} sessions, "
            f"{source['names']} names); nothing from {source['holdout_start']} on is read."
        )
        traded = source.get("traded_feed")
        if feed and traded and str(feed).lower() != str(traded).lower():
            out.append(
                f"NOT THE FEED THE PLATFORM TRADES ON ({traded}): a screen-only exception to "
                "the one-feed rule. A finding on a row that reads volume waits for the feed."
            )
        out += left_out_lines(source)
    out += [
        f"{summary['tested']} of {summary['cells']} cells tested; {summary['passed']} pass "
        f"at a {settings['q']:.0%} false discovery rate "
        f"(about {summary['expected_luck_among_passed']} of them expected to be luck).",
        f"Edge: basis points over what the same firings find on other days, "
        f"luck from up to {settings['flips']} sign flips of whole blocks of sessions, "
        "one-sided. * passes. n/t not tested.",
    ]
    for reason, count in summary["not_tested"].items():
        out.append(f"  not tested, {count} cells: {reason}")

    rows = {row["id"]: row for row in report["rows"]}
    cells: dict[tuple[str, str, str], Mapping[str, Any]] = {
        (cell["row"], cell["horizon"], cell["returns"]): cell for cell in report["cells"]
    }
    for scale, facts in report["scales"].items():
        horizons = facts["horizons"]
        for kind in settings["returns"]:
            out += [
                "",
                f"{_SCALE_TITLES.get(scale, scale)}, {kind}: {_KIND_TITLES.get(kind, kind)}",
            ]
            lines = [
                [row["id"], row["predicts"]]
                + [_edge(cells.get((row["id"], horizon["key"], kind))) for horizon in horizons]
                for row in rows.values()
                if row["scale"] == scale
            ]
            out += _table(["row", "predicts"] + [h["label"] for h in horizons], lines)

    out += _reading_lines(report["reading"])

    passed = [cell for cell in report["cells"] if cell["passes"]]
    out += ["", f"Cells that pass ({len(passed)})"]
    for cell in sorted(passed, key=lambda c: c["p_value"]):
        row = rows[cell["row"]]
        pieces = ", ".join(
            f"{name} {_number(edge)}" for name, edge in cell["edge_by_piece_bp"].items()
        )
        out += [
            f"- {cell['row']} ({row['condition']}; predicts {row['predicts']}), "
            f"{cell['scale']}, {cell['horizon_label']}, {cell['returns']}: "
            f"{_standing(cell)}",
            f"    edge {cell['edge_bp']:+.2f} bp (luck {cell['luck_low_bp']:+.2f} to "
            f"{cell['luck_high_bp']:+.2f}), p {cell['p_value']:.4f} over "
            f"{cell['flips']} flips of {cell['flip_blocks']} blocks "
            f"({cell['flip_block_sessions']} sessions each, parts per "
            f"{cell['luck_parts'][:-1]}), "
            f"{cell['firings']} firings ({cell['firing_share']:.1%} of bars)",
            f"    after a firing {cell['after_firing_bp']:+.2f} bp, on other days "
            f"{cell['on_other_days_bp']:+.2f} bp; right way {cell['hit_rate']:.1%} against "
            f"{cell['hit_rate_on_other_days']:.1%}",
            f"    by piece: {pieces or 'none'}; names with the edge "
            f"{_number(cell['names_positive'], '{:.0%}')} of {cell['names_measured']}; "
            f"less a {settings['round_trip_cost'] * 1e4:g} bp round trip "
            f"{cell['edge_less_cost_bp']:+.2f} bp",
        ]
    if not passed:
        out.append("- none")
    return "\n".join(out)
