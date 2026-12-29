"""Long seeded runs of the broker rig. Skipped unless selected::

    python -m pytest tests/broker_rig -m rig_soak -s

Each run prints its report. A run fails only when it finds a *kind* of break that is
not already written down below: the sessions are never a score, and the kinds listed
here are open defects with a backlog label or a line in the rig's report, not accepted
behaviour. When one is fixed, delete its line so the run guards it from then on.

Set ``RIG_SOAK_SESSIONS`` / ``RIG_SOAK_SEED`` to run more or different worlds overnight.
"""

from __future__ import annotations

import os

import pytest

from autonomous_trading_platform.scheduler.broker_rig.runner import (
    RigRunConfig,
    parse_fault_mix,
    run_rig,
)

pytestmark = pytest.mark.rig_soak

# code -> where it is written down. Consequences of one defect share its label.
_FILL_PRICE = "new: an incremental fill is booked at the order's running average price"
_CASH_FORK = "new: one tick booking fills of two runs forks the cash ledger"
_BLIND_RETRY = "known [3.8 #8]: a 5xx on submit is retried blind"
_CRASH = "new: an order accepted just before a crash is never looked for"
_FREEZE = "known gap (failure-modes.md): TradingFreezeService is a stub and stops nothing"
_KILL = "new: the kill switch is not re-read between orders of one tick"
KNOWN_OPEN: dict[str, str] = {
    "fill_booked_at_wrong_price": _FILL_PRICE,
    "cash_ledger_does_not_sum_its_own_fills": _CASH_FORK,
    "cash_ledger_differs_from_broker": f"{_FILL_PRICE}; {_CASH_FORK}; {_BLIND_RETRY}; {_CRASH}",
    "position_ledger_differs_from_broker": f"{_BLIND_RETRY}; {_CRASH}",
    "sleeves_differ_from_broker": f"{_BLIND_RETRY}; {_CRASH}",
    "order_sent_again_after_broker_had_it": _BLIND_RETRY,
    "live_order_recorded_as_rejected": _BLIND_RETRY,
    "broker_order_unknown_to_platform": _CRASH,
    "fill_received_but_not_booked": f"{_BLIND_RETRY}; {_CRASH} (the stray shares are sold, "
    "the ledger cannot book the sale)",
    "drawdown_peak_above_any_real_equity": "new: one failed account read makes the drawdown "
    "guard fall back to the (drifted) ledger equity and its peak keeps it",
    "order_sent_after_trading_freeze": _FREEZE,
    "order_sent_with_kill_switch_on": _KILL,
    "order_marked_cancelled_but_not_cancelled_at_broker": "new: the kill switch marks open "
    "orders canceled in our table and never asks the broker to cancel them",
    "tick_failed": "by design: a broker read failing inside reconciliation fails the tick "
    f"and asks for a freeze ({_FREEZE})",
}


def _run(mix: str, *, sessions: int, ticks: int | None = 12) -> None:
    sessions = int(os.environ.get("RIG_SOAK_SESSIONS", sessions))
    seed = int(os.environ.get("RIG_SOAK_SEED", 0))
    config = RigRunConfig(
        seed=seed,
        sessions=sessions,
        faults=parse_fault_mix(mix),
        fault_text=mix,
        ticks_per_session=ticks,
    )
    report = run_rig(config)
    print(f"\n=== broker rig: {mix} ===\n{report.format()}")
    unknown = {code: items[0] for code, items in report.by_code().items() if code not in KNOWN_OPEN}
    assert not unknown, "new kinds of invariant break:\n" + "\n".join(
        f"  {code}: seed {item.seed} session {item.session} tick {item.tick}: {item.detail}\n"
        f"    replay: {report.replay_command(item.seed)}"
        for code, item in unknown.items()
    )


def test_no_faults_means_no_breaks_at_all() -> None:
    config = RigRunConfig(seed=100, sessions=40, ticks_per_session=12)
    report = run_rig(config)
    print(f"\n=== broker rig: none ===\n{report.format()}")
    assert report.breaks == []


@pytest.mark.parametrize("mix", ["fills", "submit", "reads", "operator"])
def test_one_fault_family_at_a_time(mix: str) -> None:
    _run(mix, sessions=60)


def test_everything_at_once() -> None:
    _run("soak", sessions=160)


def test_whole_days_every_five_minute_slot() -> None:
    _run("soak", sessions=12, ticks=None)
