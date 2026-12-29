"""``atp ledger replay`` / ``export-activity``: the command, the cut-off, the exit codes."""

from __future__ import annotations

import csv
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from autonomous_trading_platform.application.services.ledger_replay.service import cutoff_instant
from autonomous_trading_platform.cli.commands import ledger as ledger_cli
from autonomous_trading_platform.cli.main import build_parser
from autonomous_trading_platform.config.enums import TradingEnvironment
from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    DifferenceCause,
    DifferenceVerdict,
)
from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.storage.sor.repositories.core.ledger_replay_repository import (
    LedgerReplayRepository,
)
from tests.application.ledger_replay.conftest import LAST_DAY, RESYNC_NIGHT, TEST_SESSIONS
from tests.utilities.ledger_replay_harness import PARITY_SYMBOLS, write_activity_file


def _run(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


def _replay_argv(recorded, tmp_path, *extra: str, cutoff=LAST_DAY) -> list[str]:
    activity = tmp_path / "activity.jsonl"
    write_activity_file(activity, recorded.activities)
    url = str(recorded.session.get_bind().url)
    return [
        "ledger",
        "replay",
        "--database-url",
        url,
        "--activity-file",
        str(activity),
        "--cutoff",
        cutoff.isoformat(),
        *extra,
    ]


def test_clean_history_passes_and_writes_the_table(recorded, tmp_path, capsys) -> None:
    table, report = tmp_path / "out" / "table.csv", tmp_path / "out" / "report.json"

    code = _run(
        _replay_argv(recorded, tmp_path, "--table-out", str(table), "--json-out", str(report))
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "RESULT: PASS - zero unexplained differences" in out
    assert "ticks: 120  books equal the broker: 120" in out
    rows = list(csv.DictReader(table.open()))
    assert sum(1 for row in rows if row["event"] == "tick") == 120
    assert {row["verdict"] for row in rows} == {"ok"}
    payload = json.loads(report.read_text())
    assert payload["passed"] is True and len(payload["rows"]) == len(rows)


def test_unexplained_difference_exits_two(recorded, tmp_path, capsys) -> None:
    day_ticks = recorded.ticks_with_fills(RESYNC_NIGHT)
    fill = recorded.pick_fill(day_ticks[len(day_ticks) // 2], side=Side.SELL)
    recorded.drop_fill(fill.fill_id)

    code = _run(_replay_argv(recorded, tmp_path))

    out = capsys.readouterr().out
    assert code == 2
    assert "RESULT: FAIL - unexplained differences" in out
    assert "missed_fill" in out and "first unexplained: #" in out


def test_nothing_after_the_cutoff_is_read(recorded, tmp_path, capsys) -> None:
    cutoff = TEST_SESSIONS[1]
    before = cutoff_instant(cutoff)

    loaded = LedgerReplayRepository(recorded.session).load(before=before)
    code = _run(_replay_argv(recorded, tmp_path, cutoff=cutoff))

    out = capsys.readouterr().out
    assert code == 0
    assert f"sessions 2023-12-31 to {cutoff}" in out
    assert LAST_DAY.isoformat() not in out
    assert "ticks: 80 " in out
    held_back = sum(1 for a in recorded.activities if a["transaction_time"] >= before.isoformat())
    assert held_back > 0 and f"({held_back} after the cut-off ignored)" in out
    # The repository itself returns nothing at or after the cut-off.
    assert max(t.started_at for t in loaded.ticks) < before
    assert max(f.applied_at for f in loaded.fills) < before
    assert max(s.timestamp for s in loaded.cash_snapshots) < before
    assert max(s.timestamp for s in loaded.position_snapshots) < before
    assert max(e.timestamp for e in loaded.sleeve_entries) < before
    assert max(o.at for o in loaded.observations) < before
    assert max(a.at for a in loaded.resync_audits) < before
    assert all(o.submitted_at is None or o.submitted_at < before for o in loaded.orders)


def test_cutoff_after_the_allowed_one_is_refused(recorded, tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.setenv(ledger_cli.MAX_CUTOFF_ENV, TEST_SESSIONS[1].isoformat())
    opened: list[str] = []
    monkeypatch.setattr(ledger_cli, "read_only_session", lambda url: opened.append(url))

    code = _run(_replay_argv(recorded, tmp_path, cutoff=LAST_DAY))

    assert code == 3
    assert "sessions after it are held back" in capsys.readouterr().out
    assert opened == [], "the database was opened although the cut-off was refused"


def test_replay_can_start_at_a_later_session(recorded, tmp_path, capsys) -> None:
    code = _run(_replay_argv(recorded, tmp_path, "--from", LAST_DAY.isoformat()))

    out = capsys.readouterr().out
    assert code == 0
    assert f"sessions {LAST_DAY} to {LAST_DAY}" in out
    assert "ticks: 40  books equal the broker: 40" in out


def test_trade_made_at_the_broker_by_hand(recorded, tmp_path, capsys) -> None:
    tick = recorded.ticks_with_fills(LAST_DAY)[3]
    order_id = recorded.add_broker_only_trade(
        at=tick + timedelta(seconds=90),
        symbol=PARITY_SYMBOLS[1],
        side=Side.BUY,
        quantity=4,
        price=Decimal("50.5"),
    )

    undeclared = _run(_replay_argv(recorded, tmp_path))
    first = capsys.readouterr().out
    orders_file = tmp_path / "operator_orders.txt"
    orders_file.write_text(f"# dashboard trades\n{order_id}  # bought by hand\n")
    declared = _run(_replay_argv(recorded, tmp_path, "--operator-orders", f"@{orders_file}"))
    second = capsys.readouterr().out

    assert undeclared == 2 and "unknown_broker_order" in first
    assert declared == 0 and "operator_trade" in second and "hand repair" in second
    assert "UNEXPLAINED: 0" in second


def test_broker_cash_that_moved_without_a_trade(recorded, replay) -> None:
    dividend = {
        "id": "20240111000000000::dividend",
        "activity_type": "DIV",
        "date": LAST_DAY.isoformat(),
        "net_amount": "12.40",
        "symbol": PARITY_SYMBOLS[0],
        "qty": "48",
        "per_share_amount": "0.2583",
    }

    report = replay(recorded, activities=[*recorded.activities, dividend])

    assert not report.passed
    assert set(report.unexplained_by_cause) == {"cash_activity_not_booked"}
    red = [r for r in report.tick_rows if r.verdict is DifferenceVerdict.UNEXPLAINED]
    assert {r.session_date for r in red} == {LAST_DAY} and len(red) == 40
    (item,) = red[0].items
    assert item.cause is DifferenceCause.CASH_ACTIVITY_NOT_BOOKED
    assert item.amount == Decimal("-12.40")
    assert not report.checkpoint_gaps


def test_activity_file_with_a_hole_is_reported(recorded, replay) -> None:
    """A fill missing from the file: the recorded broker balances no longer add up."""
    day_one = [a for a in recorded.activities if a["transaction_time"].startswith("2024-01-10")]
    missing = day_one[len(day_one) // 2]

    report = replay(recorded, activities=[a for a in recorded.activities if a is not missing])

    assert not report.passed
    assert report.checkpoint_gaps
    assert "broker_activity_gap" in report.unexplained_by_cause


def test_bad_activity_line_is_an_input_error(recorded, tmp_path, capsys) -> None:
    argv = _replay_argv(recorded, tmp_path)
    activity = tmp_path / "activity.jsonl"
    activity.write_text(activity.read_text() + '{"id": "x", "activity_type": "FILL"}\n')

    code = _run(argv)

    assert code == 3
    assert "is missing" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# export-activity (the broker is a stub; nothing here touches the network)
# ---------------------------------------------------------------------------


class _StubBroker:
    pages: list[dict] = []
    error: Exception | None = None
    calls: list[dict] = []

    def __init__(self, settings) -> None:
        pass

    def iter_account_activities(self, **kwargs):
        type(self).calls.append(kwargs)
        if self.error is not None:
            raise self.error
        yield from self.pages

    def close(self) -> None:
        pass


@pytest.fixture()
def stub_broker(monkeypatch):
    import autonomous_trading_platform.config.settings as settings_module
    import autonomous_trading_platform.execution.clients.alpaca_broker_client as client_module

    _StubBroker.pages, _StubBroker.error, _StubBroker.calls = [], None, []
    monkeypatch.setattr(client_module, "AlpacaBrokerClient", _StubBroker)
    environment = SimpleNamespace(trading_environment=TradingEnvironment.PAPER)
    monkeypatch.setattr(settings_module, "Settings", lambda: environment)
    return environment


def _fill_activity(when: str, order_id: str = "o-1") -> dict:
    return {
        "id": f"{when}::{order_id}",
        "activity_type": "FILL",
        "transaction_time": when,
        "type": "fill",
        "price": "10.5",
        "qty": "3",
        "side": "buy",
        "symbol": "AAA",
        "leaves_qty": "0",
        "order_id": order_id,
        "cum_qty": "3",
        "order_status": "filled",
    }


def test_export_writes_one_line_per_activity_and_nothing_after_until(
    stub_broker, tmp_path, capsys
) -> None:
    _StubBroker.pages = [
        _fill_activity("2026-12-04T15:00:00Z", "o-2"),
        _fill_activity("2026-12-03T15:00:00Z", "o-1"),
        {"id": "d-1", "activity_type": "DIV", "date": "2026-12-04", "net_amount": "1.20"},
        _fill_activity("2026-12-07T15:00:00Z", "o-3"),  # after --until: must not be written
    ]
    out = tmp_path / "exports" / "activity.jsonl"

    code = _run(
        [
            "ledger",
            "export-activity",
            "--out",
            str(out),
            "--after",
            "2026-11-02",
            "--until",
            "2026-12-04",
        ]
    )

    assert code == 0
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    assert [line["id"].split("::")[-1] for line in lines] == ["o-1", "d-1", "o-2"]
    call = _StubBroker.calls[0]
    assert call["after"].isoformat() == "2026-11-02T05:00:00+00:00"
    assert call["until"].isoformat() == "2026-12-05T05:00:00+00:00"
    printed = capsys.readouterr().out
    assert "3 activities" in printed and "FILL: 2" in printed and "1 outside" in printed


def test_export_reports_a_wrong_path_and_writes_nothing(stub_broker, tmp_path, capsys) -> None:
    request = httpx.Request("GET", "https://paper-api.alpaca.markets/v2/account/activities")
    _StubBroker.error = httpx.HTTPStatusError(
        "404", request=request, response=httpx.Response(404, request=request)
    )
    out = tmp_path / "activity.jsonl"

    code = _run(
        [
            "ledger",
            "export-activity",
            "--out",
            str(out),
            "--after",
            "2026-11-02",
            "--until",
            "2026-12-04",
        ]
    )

    assert code == 3
    assert not out.exists()
    assert "answered 404" in capsys.readouterr().out


def test_export_refuses_live_and_a_held_back_date(
    stub_broker, tmp_path, capsys, monkeypatch
) -> None:
    argv = [
        "ledger",
        "export-activity",
        "--out",
        str(tmp_path / "a.jsonl"),
        "--after",
        "2026-11-02",
    ]
    monkeypatch.setenv(ledger_cli.MAX_CUTOFF_ENV, "2026-12-04")
    assert _run([*argv, "--until", "2026-12-11"]) == 3
    assert "held back" in capsys.readouterr().out

    stub_broker.trading_environment = TradingEnvironment.LIVE
    assert _run([*argv, "--until", "2026-12-04"]) == 3
    assert "refusing to call the live broker" in capsys.readouterr().out
    assert _StubBroker.calls == []
