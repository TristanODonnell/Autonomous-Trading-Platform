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
# Every defect the rig was built on is fixed (see tests/broker_rig/test_broker_rig.py for
# the scenario and the put-back test of each), so their kinds are no longer listed and a
# long run fails on any of them.
KNOWN_OPEN: dict[str, str] = {
    "tick_failed": "by design: a broker read failing inside reconciliation fails the tick "
    "and freezes trading until the operator resets it (the runs have no operator, so a "
    "frozen world stays frozen)",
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
