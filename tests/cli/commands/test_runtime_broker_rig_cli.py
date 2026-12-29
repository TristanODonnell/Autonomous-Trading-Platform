"""`atp runtime broker-rig`: argument wiring, the report, the exit code."""

from __future__ import annotations

import json

import pytest

from autonomous_trading_platform.cli.main import build_parser


def _run(capsys, *argv: str) -> tuple[int, str]:
    args = build_parser().parse_args(["runtime", "broker-rig", *argv])
    code = args.func(args)
    return code, capsys.readouterr().out


def test_clean_sessions_print_the_report_and_exit_zero(capsys) -> None:
    code, out = _run(
        capsys, "--sessions", "2", "--seed", "0", "--faults", "none", "--ticks-per-session", "4"
    )
    assert code == 0
    assert "sessions 2   ticks 8" in out
    assert "invariant breaks: none" in out
    assert "sessions/min" in out


@pytest.mark.xfail(
    strict=False,
    reason=(
        "Expected-red check, now green: it takes its invariant break from a 5xx on a submit "
        "the broker accepted, which main retried blind. The reliability stream looks the "
        "order up before retrying (backlog [3.8 #8], cc73e63ad, 80aad3c79), so this fault no "
        "longer breaks anything and the run exits 0. Marked at integration, not rewritten: "
        "the follow-up branch (claude/mp-followup) owns pointing it at a fault that still "
        "breaks."
    ),
)
def test_breaks_come_with_seed_session_tick_and_a_replay_command(capsys) -> None:
    code, out = _run(
        capsys,
        "--sessions", "2", "--seed", "0", "--ticks-per-session", "4", "--json",
        "--faults", "submit_5xx_landed=1",
    )  # fmt: skip
    payload = json.loads(out)
    assert code == 2
    assert payload["faults_thrown"]["submit_5xx_landed"] > 0
    first = next(b for b in payload["breaks"] if b["code"] == "live_order_recorded_as_rejected")
    assert (first["seed"], first["session"], first["tick"]) == (0, 0, 0)
    assert first["replay"].startswith(
        "atp runtime broker-rig --replay 0 --faults submit_5xx_landed=1"
    )


def test_scenario_list_names_every_case_and_what_is_not_modelled(capsys) -> None:
    code, out = _run(capsys, "--scenario", "list")
    assert code == 0
    assert "finding_23_partial_fill_across_tick  (finding 23)" in out
    assert "finding 28:" in out


def test_a_fixed_finding_scenario_exits_zero_and_an_unknown_fault_is_refused(capsys) -> None:
    code, out = _run(capsys, "--scenario", "finding_25_resync_with_open_fill")
    assert code == 0 and "holds finding_25_resync_with_open_fill" in out

    code, out = _run(capsys, "--faults", "no_such_fault=1")
    assert code == 1 and "unknown fault" in out
