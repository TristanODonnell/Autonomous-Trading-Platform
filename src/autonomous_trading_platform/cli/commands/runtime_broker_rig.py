"""``atp runtime broker-rig``: run the real trading cycle against a broker that misbehaves.

No network, no broker account, no Postgres: every world is a private in-memory database
and a scripted broker with its own books (see ``scheduler/broker_rig``). The command
prints sessions, ticks, orders, the faults thrown and every invariant break with the
seed, session and tick needed to replay it.

Examples::

    atp runtime broker-rig --sessions 200 --seed 1 --faults soak
    atp runtime broker-rig --sessions 40 --faults fills,process_death=0.5 --ticks-per-session all
    atp runtime broker-rig --replay 17 --faults soak        # one world again, every break printed
    atp runtime broker-rig --scenario all                    # the soak findings as replay cases
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from typing import Any

from autonomous_trading_platform.cli.formatters import print_error, print_header, print_json


def register_broker_rig(runtime_subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = runtime_subparsers.add_parser(
        "broker-rig",
        help="Drive the real trading cycle through simulated sessions against a scripted, "
        "misbehaving broker and check the books after every tick (no network)",
    )
    parser.add_argument("--sessions", type=int, default=20, help="Trading sessions to run")
    parser.add_argument("--seed", type=int, default=0, help="Seed of the first world")
    parser.add_argument(
        "--faults",
        default="soak",
        help="Fault mix: none, fills, submit, reads, operator, soak, and/or name=rate pairs, "
        "comma separated (e.g. 'fills,process_death=0.5'). --list-faults shows the names",
    )
    parser.add_argument(
        "--ticks-per-session",
        dest="ticks_per_session",
        default="12",
        help="Ticks per session: the first N-2 from the open and the last two before the "
        "close, or 'all' for every five-minute slot (default 12)",
    )
    parser.add_argument(
        "--sessions-per-world",
        dest="sessions_per_world",
        type=int,
        default=2,
        help="Consecutive sessions one world (database + broker) lives for (default 2)",
    )
    parser.add_argument(
        "--replay",
        type=int,
        default=None,
        metavar="SEED",
        help="Run only the world with this seed and print every break it produces",
    )
    parser.add_argument(
        "--scenario",
        default=None,
        help="Run a named replay case instead of seeded sessions: a name, 'all' or 'list'",
    )
    parser.add_argument("--stop-on-first-break", dest="stop_on_first_break", action="store_true")
    parser.add_argument(
        "--workers", type=int, default=1, help="Worlds to run in parallel processes (default 1)"
    )
    parser.add_argument("--list-faults", dest="list_faults", action="store_true")
    parser.add_argument("--json", action="store_true", help="Print the report as JSON")
    parser.set_defaults(func=handle_broker_rig)


def handle_broker_rig(args: argparse.Namespace) -> int:
    """Exit code 0: no invariant break. 2: at least one break (see the report)."""
    from autonomous_trading_platform.scheduler.broker_rig.runner import (  # noqa: PLC0415
        MIXES,
        RigRunConfig,
        parse_fault_mix,
        run_rig,
    )

    if args.list_faults:
        print_header("Broker Rig Fault Mixes")
        print_json({name: mix.describe() for name, mix in MIXES.items()})
        return 0
    if args.scenario is not None:
        return _run_scenarios(args)

    try:
        faults = parse_fault_mix(args.faults)
        ticks = None if args.ticks_per_session == "all" else int(args.ticks_per_session)
    except ValueError as exc:
        print_error(str(exc))
        return 1
    if args.replay is not None:
        seed, sessions = args.replay, args.sessions_per_world
    else:
        seed, sessions = args.seed, args.sessions
    config = RigRunConfig(
        seed=seed,
        sessions=sessions,
        faults=faults,
        fault_text=args.faults,
        ticks_per_session=ticks,
        sessions_per_world=args.sessions_per_world,
        stop_on_first_break=args.stop_on_first_break,
    )
    report = run_rig(config, workers=max(1, args.workers))

    if args.json:
        print_json(_report_payload(report))
    else:
        print_header("Broker Rig")
        print(report.format(max_examples=1000 if args.replay is not None else 2))
    return 2 if report.breaks else 0


def _run_scenarios(args: argparse.Namespace) -> int:
    from autonomous_trading_platform.scheduler.broker_rig.scenarios import (  # noqa: PLC0415
        NOT_MODELLED,
        SCENARIOS,
    )

    if args.scenario == "list":
        print_header("Broker Rig Scenarios")
        for scenario in SCENARIOS.values():
            findings = ", ".join(scenario.findings) or "-"
            state = f"  [open: {scenario.open_defect}]" if scenario.open_defect else ""
            print(f"{scenario.name}  (finding {findings}): {scenario.summary}{state}")
        print("\nNot modelled:")
        for finding, reason in NOT_MODELLED.items():
            print(f"  finding {finding}: {reason}")
        return 0
    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    unknown = [name for name in names if name not in SCENARIOS]
    if unknown:
        print_error(f"unknown scenario {unknown[0]!r}; use --scenario list")
        return 1

    print_header("Broker Rig Scenarios")
    rows: list[dict[str, Any]] = []
    unexpected = 0
    for name in names:
        scenario = SCENARIOS[name]
        result = scenario.run()
        caught = scenario.caught(result)
        if caught and scenario.open_defect is None:
            unexpected += 1
        verdict = "RED" if caught else "holds"
        expected = f" (open defect, {scenario.open_defect})" if scenario.open_defect else ""
        rows.append(
            {
                "scenario": name,
                "findings": list(scenario.findings),
                "verdict": verdict,
                "open_defect": scenario.open_defect,
                "breaks": [asdict(item) for item in result.breaks],
            }
        )
        if not args.json:
            print(f"{verdict:5} {name}{expected}: {scenario.summary}")
            for item in caught:
                print(f"        tick {item.tick} {item.code}: {item.detail}")
    if args.json:
        print_json(rows)
    return 2 if unexpected else 0


def _report_payload(report: Any) -> dict[str, Any]:
    return {
        "sessions": report.sessions,
        "ticks": report.ticks,
        "orders": report.orders,
        "seconds": round(report.seconds, 2),
        "sessions_per_minute": round(report.sessions_per_minute, 1),
        "fault_mix": report.config.fault_text,
        "faults_thrown": dict(report.faults),
        "breaks": [
            {**asdict(item), "replay": report.replay_command(item.seed)} for item in report.breaks
        ],
    }
