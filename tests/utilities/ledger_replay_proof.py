"""Proof run of the ledger replay on Postgres, on histories the platform generates.

    DATABASE_URL=postgresql+psycopg://USER:PASS@HOST:PORT/ratp_replay \\
    PYTHONPATH=src python -m tests.utilities.ledger_replay_proof --work-dir /some/dir

1. Drives the real trading cycle against the simulated broker for four full
   sessions (78 five-minute ticks each, two strategies; ``--sessions 3`` for a
   shorter run) into the database named in
   ``DATABASE_URL``, which must be migrated and empty, with the nightly broker
   reconciliation and one hand resync.
2. For every scenario in ``ledger_replay_harness.SCENARIOS`` copies that database
   (``CREATE DATABASE <name>_<n> TEMPLATE <name>``), rewrites the recorded data into
   the scenario, and runs ``atp ledger replay`` on the copy as its own process.
3. Checks each run's exit code, first unexplained tick and classes against what the
   scenario must give, prints one line per scenario, and exits non-zero on any miss.

This exercises the replay, never the paper account: a pass here is not a score.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import pickle
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from tests.utilities.ledger_replay_harness import (
    SCENARIOS,
    SESSION_DAYS,
    GeneratedHistory,
    RecordedHistory,
    apply_scenario,
    generate_history,
    write_activity_file,
)


def _admin(url: str, statement: str) -> None:
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            connection.execute(text(statement))
    finally:
        engine.dispose()


def _generate(url: str, work_dir: Path, sessions: int) -> GeneratedHistory:
    engine = create_engine(url)
    session = Session(bind=engine, autoflush=False)
    patcher = pytest.MonkeyPatch()
    patcher.chdir(work_dir)
    try:
        ticks = session.execute(text("select count(*) from runtime_job_runs")).scalar()
        if ticks:
            raise SystemExit(
                f"{url} already holds {ticks} job runs; the proof needs an empty database"
            )
        # Bars are written fresh each time (dataset versions are immutable on disk).
        shutil.rmtree(work_dir / "data", ignore_errors=True)
        return generate_history(
            session,
            patcher,
            data_root=work_dir / "data",
            session_days=SESSION_DAYS[:sessions],
            resync_after=(SESSION_DAYS[1],),
        )
    finally:
        patcher.undo()
        session.close()
        engine.dispose()


def _replay(url: str, activity: Path, out_dir: Path, name: str, cutoff: str) -> tuple[int, dict]:
    report = out_dir / f"{name}.json"
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "autonomous_trading_platform.cli.main",
            "ledger",
            "replay",
            "--database-url",
            url,
            "--activity-file",
            str(activity),
            "--cutoff",
            cutoff,
            "--json-out",
            str(report),
            "--table-out",
            str(out_dir / f"{name}.csv"),
        ],
        capture_output=True,
        text=True,
        check=False,
        # Importing the CLI imports the REST app, which wants a JWT secret.
        env={"JWT_SECRET": "proof-run-only-not-a-secret-0000000", **os.environ},
    )
    (out_dir / f"{name}.txt").write_text(process.stdout + process.stderr, encoding="utf-8")
    return process.returncode, (json.loads(report.read_text()) if report.is_file() else {})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--reuse", action="store_true", help="Reuse the history already generated.")
    parser.add_argument(
        "--sessions", type=int, default=len(SESSION_DAYS), choices=range(3, len(SESSION_DAYS) + 1)
    )
    parser.add_argument("--keep", action="store_true", help="Keep the scenario databases.")
    parser.add_argument("--only", default=None, help="Comma-separated scenario names.")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)

    url = os.environ["DATABASE_URL"]
    base = make_url(url)
    if not base.drivername.startswith("postgresql") or base.database in (None, "ratp", "postgres"):
        raise SystemExit("DATABASE_URL must name a Postgres database of the proof's own")
    work_dir: Path = args.work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir = work_dir / "runs"
    out_dir.mkdir(exist_ok=True)
    history_file = work_dir / "history.pkl"

    if args.reuse and history_file.is_file():
        history: GeneratedHistory = pickle.loads(history_file.read_bytes())
    else:
        started = datetime.now(UTC)
        history = _generate(url, work_dir, args.sessions)
        history_file.write_bytes(pickle.dumps(history))
        print(
            f"generated {len(history.ticks)} ticks over {len(history.session_days)} sessions, "
            f"{len(history.activities)} broker fills, in {(datetime.now(UTC) - started).seconds}s"
        )
    cutoff = history.session_days[-1].isoformat()

    names = [n for n in SCENARIOS if args.only is None or n in args.only.split(",")]
    failures = 0
    print(
        f"{'scenario':<34}{'exit':>5}  {'first unexplained tick (UTC)':<30}{'classes':<28}verdict"
    )
    for index, name in enumerate(names):
        copy_name = f"{base.database}_{index}"
        copy_url = base.set(database=copy_name).render_as_string(hide_password=False)
        admin_url = base.set(database="postgres").render_as_string(hide_password=False)
        _admin(admin_url, f'DROP DATABASE IF EXISTS "{copy_name}"')
        _admin(admin_url, f'CREATE DATABASE "{copy_name}" TEMPLATE "{base.database}"')
        try:
            engine = create_engine(copy_url)
            session = Session(bind=engine, autoflush=False)
            try:
                recorded = RecordedHistory(session, history)
                expected = apply_scenario(recorded, name)
                activity = out_dir / f"{name}.activity.jsonl"
                write_activity_file(activity, recorded.activities)
            finally:
                session.close()
                engine.dispose()
            code, report = _replay(copy_url, activity, out_dir, name, cutoff)
        finally:
            if not args.keep:
                _admin(admin_url, f'DROP DATABASE IF EXISTS "{copy_name}"')

        rows = report.get("rows", [])
        red = [
            row
            for row in rows
            if row["kind"] == "tick"
            and any(item["verdict"] == "unexplained" for item in row["items"])
        ]
        first_red = datetime.fromisoformat(red[0]["at"].replace("Z", "+00:00")) if red else None
        causes = frozenset(report.get("unexplained_by_cause", {}))
        ok = (
            code == (0 if expected.passes else 2)
            and first_red == expected.first_red_tick
            and causes == expected.causes
        )
        failures += 0 if ok else 1
        print(
            f"{name:<34}{code:>5}  {(first_red.isoformat() if first_red else '-'):<30}"
            f"{(','.join(sorted(causes)) or '-'):<28}{'as expected' if ok else 'WRONG'}"
        )
        if not ok:
            print(
                f"    expected exit {0 if expected.passes else 2}, first "
                f"{expected.first_red_tick}, classes {sorted(expected.causes)}"
            )
    print(f"outputs in {out_dir}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
