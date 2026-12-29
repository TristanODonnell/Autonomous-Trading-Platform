"""The ledger replay against histories the platform's own trading cycle recorded."""

from __future__ import annotations

from autonomous_trading_platform.application.services.ledger_replay.render import render_text
from autonomous_trading_platform.contracts.accounting.ledger_replay import ReplayEventKind


def test_clean_history_has_no_differences(recorded, replay) -> None:
    report = replay(recorded)

    print(render_text(report))
    assert report.fills_read > 20, "the generated history barely traded"
    assert len(report.tick_rows) == 120
    assert report.passed
    assert [row.sequence for row in report.tick_rows if row.verdict is not None] == []
    assert not report.checkpoint_gaps
    assert not report.warnings
    kinds = {row.kind for row in report.rows}
    assert ReplayEventKind.LEDGER_RESYNC in kinds
