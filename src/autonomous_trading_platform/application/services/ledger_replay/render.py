"""Text and CSV forms of a ``LedgerReplayReport``. Pure formatting."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from zoneinfo import ZoneInfo

from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    DifferenceItem,
    DifferenceVerdict,
    LedgerReplayReport,
    ReplayEventKind,
    ReplayRow,
)

_NEW_YORK = ZoneInfo("America/New_York")
_VERDICT_LABEL = {
    None: "ok",
    DifferenceVerdict.EXPLAINED: "explained",
    DifferenceVerdict.HAND_REPAIR: "hand repair",
    DifferenceVerdict.UNEXPLAINED: "UNEXPLAINED",
}
CSV_COLUMNS = (
    "sequence",
    "time_new_york",
    "time_utc",
    "session",
    "event",
    "run_id",
    "tick_status",
    "reconciled",
    "by_hand",
    "fills_applied",
    "ledger_cash",
    "broker_cash",
    "cash_difference",
    "position_differences",
    "sleeve_differences",
    "verdict",
    "causes",
    "items",
    "note",
)


def _number(value: Decimal | None, places: str = "0.01") -> str:
    if value is None:
        return "-"
    return f"{value.quantize(Decimal(places)):,}"


def _shares(differences: dict[str, Decimal]) -> str:
    if not differences:
        return "-"
    return " ".join(
        f"{symbol}{quantity.normalize():+f}" for symbol, quantity in differences.items()
    )


def _causes(row: ReplayRow) -> str:
    seen: list[str] = []
    for item in sorted(row.items, key=lambda i: _rank(i)):
        if item.cause.value not in seen:
            seen.append(item.cause.value)
    return ",".join(seen)


def _rank(item: DifferenceItem) -> int:
    return {
        DifferenceVerdict.UNEXPLAINED: 0,
        DifferenceVerdict.HAND_REPAIR: 1,
        DifferenceVerdict.EXPLAINED: 2,
    }[item.verdict]


def _event(row: ReplayRow) -> str:
    if row.kind is ReplayEventKind.TICK:
        if row.reconciled:
            return "tick"
        return f"tick ({row.tick_status or 'no reconcile'}, did not reconcile)"
    label = row.kind.value.replace("_", " ")
    if row.by_hand is True:
        return f"{label} (by hand)"
    return label


def _item_text(item: DifferenceItem) -> str:
    where = item.book.value + (f" {item.symbol}" if item.symbol else "")
    if item.book.value == "cash":
        amount = f"{item.amount.quantize(Decimal('0.01')):+,} $"
    else:
        amount = f"{item.amount.normalize():+f} sh"
    order = f" order {item.broker_order_id}" if item.broker_order_id else ""
    return f"{item.verdict.value}: {item.cause.value} [{where}] {amount}{order} - {item.detail}"


def render_text(report: LedgerReplayReport, *, all_ticks: bool = False) -> str:
    out = io.StringIO()
    ticks = report.tick_rows
    unexplained = report.unexplained_rows
    out.write("LEDGER REPLAY\n")
    out.write(f"sessions {report.start} to {report.cutoff} (cut-off; nothing after it was read)\n")
    out.write(
        f"read: {len(ticks)} ticks, {report.fills_read} fills, {report.activities_read} broker "
        f"activities ({report.activities_after_cutoff_ignored} after the cut-off ignored)\n"
    )
    for key, value in report.inputs.items():
        out.write(f"  {key}: {value}\n")
    out.write("\n")

    out.write("PER SESSION\n")
    out.write(
        f"{'session':<12}{'ticks':>6}{'ok':>6}{'explained':>11}{'hand repair':>13}"
        f"{'UNEXPLAINED':>13}{'fills':>7}{'rewrites':>10}  code\n"
    )
    for session in report.sessions:
        out.write(
            f"{session.session_date!s:<12}{session.ticks:>6}{session.clean:>6}"
            f"{session.explained:>11}{session.hand_repair:>13}{session.unexplained:>13}"
            f"{session.fills_applied:>7}{session.resyncs:>10}  "
            f"{','.join(session.code_versions)}\n"
        )
    out.write("\n")

    shown = [
        row
        for row in report.rows
        if all_ticks or row.verdict is not None or row.kind is not ReplayEventKind.TICK
    ]
    out.write(
        "PER TICK"
        + (
            ""
            if all_ticks
            else " (ticks whose books equal the broker are left out; --all-ticks shows them)"
        )
        + "\n"
    )
    out.write(
        f"{'#':>5}  {'time (New York)':<20}{'event':<34}{'fills':>5}{'ledger cash':>16}"
        f"{'broker cash':>16}{'cash diff':>13}  {'position diff':<22}{'sleeve diff':<22}"
        f"{'verdict':<12} causes\n"
    )
    for row in shown:
        out.write(
            f"{row.sequence:>5}  {row.at.astimezone(_NEW_YORK):%Y-%m-%d %H:%M:%S} "
            f"{_event(row):<34}{row.fills_applied:>5}{_number(row.ledger_cash):>16}"
            f"{_number(row.broker_cash):>16}{_number(row.cash_difference):>13}  "
            f"{_shares(row.position_differences):<22}{_shares(row.sleeve_differences):<22}"
            f"{_VERDICT_LABEL[row.verdict]:<12} {_causes(row)}\n"
        )
        if row.verdict is DifferenceVerdict.UNEXPLAINED or all_ticks:
            for item in sorted(row.items, key=_rank):
                out.write(f"{'':>7}{_item_text(item)}\n")
        if row.note and (row.verdict is not None or all_ticks):
            out.write(f"{'':>7}note: {row.note}\n")
    if not shown:
        out.write("       (none)\n")
    out.write("\n")

    if report.checkpoints:
        gaps = report.checkpoint_gaps
        out.write(
            f"BROKER BOOK CHECK: {len(report.checkpoints) - len(gaps)} recorded broker "
            f"balances reproduced by the activity file, {len(gaps)} not\n"
        )
        for gap in gaps:
            where = gap.book.value + (f" {gap.symbol}" if gap.symbol else "")
            out.write(
                f"  GAP {gap.at.astimezone(_NEW_YORK):%Y-%m-%d %H:%M:%S} {where}: recorded "
                f"{gap.recorded}, activity gives {gap.from_activity} ({gap.source})\n"
            )
        out.write("\n")
    for warning in report.warnings:
        out.write(f"warning: {warning}\n")

    out.write("SUMMARY\n")
    clean = sum(1 for row in ticks if row.verdict is None)
    explained = sum(1 for row in ticks if row.verdict is DifferenceVerdict.EXPLAINED)
    repaired = sum(1 for row in ticks if row.verdict is DifferenceVerdict.HAND_REPAIR)
    red = sum(1 for row in ticks if row.verdict is DifferenceVerdict.UNEXPLAINED)
    rewrites = sum(1 for row in report.rows if row.kind is not ReplayEventKind.TICK)
    out.write(
        f"ticks: {len(ticks)}  books equal the broker: {clean}  explained (fill not yet "
        f"applied): {explained}  hand repair: {repaired}  UNEXPLAINED: {red}\n"
    )
    out.write(f"rewrites and other events between ticks: {rewrites}\n")
    if report.unexplained_by_cause:
        out.write("unexplained, by cause (events):\n")
        for cause, count in sorted(report.unexplained_by_cause.items()):
            out.write(f"  {cause}: {count}\n")
    if unexplained:
        first = unexplained[0]
        out.write(
            f"first unexplained: #{first.sequence} "
            f"{first.at.astimezone(_NEW_YORK):%Y-%m-%d %H:%M:%S} New York ({_causes(first)})\n"
        )
    out.write(
        "RESULT: PASS - zero unexplained differences\n"
        if report.passed
        else "RESULT: FAIL - unexplained differences\n"
    )
    return out.getvalue()


def render_csv(report: LedgerReplayReport) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in report.rows:
        writer.writerow(
            [
                row.sequence,
                row.at.astimezone(_NEW_YORK).isoformat(),
                row.at.isoformat(),
                row.session_date.isoformat(),
                row.kind.value,
                row.run_id or "",
                row.tick_status or "",
                "" if row.reconciled is None else str(row.reconciled).lower(),
                "" if row.by_hand is None else str(row.by_hand).lower(),
                row.fills_applied,
                "" if row.ledger_cash is None else str(row.ledger_cash),
                "" if row.broker_cash is None else str(row.broker_cash),
                str(row.cash_difference),
                _shares(row.position_differences),
                _shares(row.sleeve_differences),
                _VERDICT_LABEL[row.verdict],
                _causes(row),
                " | ".join(_item_text(item) for item in sorted(row.items, key=_rank)),
                row.note,
            ]
        )
    return out.getvalue()
