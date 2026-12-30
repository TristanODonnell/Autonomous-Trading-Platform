"""``atp ledger``: prove the books against the broker, tick by tick.

``replay`` reads the system-of-record database and a file of the broker's account
activity, and reports every recorded tick after which the books (cash, positions,
strategy sleeves) did not equal the broker, with a cause for each difference.
It writes nothing to the database and makes no network call.

``export-activity`` fetches that activity file from the broker (read-only), for the
owner to run with their own key.

Both take a cut-off date and never read a session after it. Setting
``ATP_LEDGER_REPLAY_MAX_CUTOFF=YYYY-MM-DD`` in the shell makes a later ``--cutoff``
an error: working runs set it to the last session they are allowed to see.

Exit codes of ``replay``: 0 no unexplained difference, 2 unexplained differences,
3 the inputs could not be read or do not support a replay.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.ledger_replay.activity import (
    ActivityFormatError,
    activity_lines,
    parse_activity,
    read_activity_lines,
)
from autonomous_trading_platform.application.services.ledger_replay.render import (
    render_csv,
    render_text,
)
from autonomous_trading_platform.application.services.ledger_replay.service import (
    LedgerReplayService,
    ReplayConfig,
    ReplayInputError,
    cutoff_instant,
    session_start,
)
from autonomous_trading_platform.cli.formatters import print_error
from autonomous_trading_platform.storage.sor.repositories.core.ledger_replay_repository import (
    LedgerReplayRepository,
)

MAX_CUTOFF_ENV = "ATP_LEDGER_REPLAY_MAX_CUTOFF"
EXIT_PASS = 0
EXIT_UNEXPLAINED = 2
EXIT_INPUT_ERROR = 3


class LedgerCliError(ValueError):
    """A usage or input problem; reported in one line, exit code 3."""


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "ledger",
        help="Ledger proof: replay recorded ticks against the broker's account activity.",
    )
    sub = parser.add_subparsers(dest="ledger_command", required=True)

    replay = sub.add_parser(
        "replay",
        help="Report every recorded tick after which the books did not equal the broker.",
    )
    replay.add_argument(
        "--activity-file",
        required=True,
        type=Path,
        action="append",
        help="Broker account activity, one JSON object per line (repeat for several files).",
    )
    replay.add_argument(
        "--cutoff",
        required=True,
        type=date.fromisoformat,
        help="Last session to read (YYYY-MM-DD, New York). Nothing after it is read.",
    )
    replay.add_argument(
        "--from",
        dest="start",
        type=date.fromisoformat,
        default=None,
        help="First session to replay (default: the first recorded event).",
    )
    replay.add_argument(
        "--database-url",
        default=None,
        help="Database to read (default: the configured DATABASE_URL). Opened read-only.",
    )
    replay.add_argument(
        "--operator-orders",
        default=None,
        help=(
            "Broker order ids placed by hand at the broker: comma-separated, or @file with "
            "one id per line. Their effect is classed as a hand repair."
        ),
    )
    replay.add_argument("--cash-tolerance", default="0.01", help="Dollars (default 0.01).")
    replay.add_argument("--all-ticks", action="store_true", help="Print every tick.")
    replay.add_argument("--table-out", type=Path, default=None, help="Write the full table as CSV.")
    replay.add_argument("--json-out", type=Path, default=None, help="Write the report as JSON.")
    replay.set_defaults(func=handle_replay)

    export = sub.add_parser(
        "export-activity",
        help="Fetch the broker's account activity into a file (read-only broker call).",
    )
    export.add_argument("--out", required=True, type=Path, help="File to write (JSON lines).")
    export.add_argument(
        "--after",
        required=True,
        type=date.fromisoformat,
        help="First day to fetch (YYYY-MM-DD, New York).",
    )
    export.add_argument(
        "--until",
        required=True,
        type=date.fromisoformat,
        help="Last day to fetch (YYYY-MM-DD, New York). Nothing after it is requested.",
    )
    export.add_argument(
        "--allow-live",
        action="store_true",
        help="Permit the call when TRADING_ENVIRONMENT=live (it only reads).",
    )
    export.set_defaults(func=handle_export_activity)


# ---------------------------------------------------------------------------
# replay
# ---------------------------------------------------------------------------


def handle_replay(args: argparse.Namespace) -> int:
    try:
        return _replay(args)
    except (LedgerCliError, ReplayInputError, ActivityFormatError) as exc:
        print_error(str(exc))
        return EXIT_INPUT_ERROR


def _replay(args: argparse.Namespace) -> int:
    enforce_max_cutoff(args.cutoff)
    if args.start is not None and args.start > args.cutoff:
        raise LedgerCliError(f"--from {args.start} is after --cutoff {args.cutoff}")
    try:
        cash_tolerance = Decimal(str(args.cash_tolerance))
    except InvalidOperation as exc:
        raise LedgerCliError(f"--cash-tolerance {args.cash_tolerance!r} is not a number") from exc
    before = cutoff_instant(args.cutoff)

    lines: list[str] = []
    for path in args.activity_file:
        if not path.is_file():
            raise LedgerCliError(f"activity file not found: {path}")
        lines.extend(path.read_text(encoding="utf-8").splitlines())
    activity = read_activity_lines(lines, before=before)

    with read_only_session(args.database_url) as session:
        recorded = LedgerReplayRepository(session).load(before=before)

    report = LedgerReplayService(
        ReplayConfig(
            cutoff=args.cutoff,
            start=args.start,
            cash_tolerance=cash_tolerance,
            operator_order_ids=_operator_orders(args.operator_orders),
        )
    ).replay(
        recorded,
        activity.activities,
        activities_after_cutoff_ignored=activity.after_cutoff_ignored,
        inputs={
            "activity_files": ", ".join(str(path) for path in args.activity_file),
            "activity_duplicates_ignored": activity.duplicates_ignored,
            "activity_canceled_ignored": activity.canceled_ignored,
        },
    )

    print(render_text(report, all_ticks=args.all_ticks), end="")
    if args.table_out is not None:
        args.table_out.parent.mkdir(parents=True, exist_ok=True)
        args.table_out.write_text(render_csv(report), encoding="utf-8")
        print(f"table written to {args.table_out}")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = report.model_dump(mode="json")
        payload["passed"] = report.passed
        args.json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"report written to {args.json_out}")
    return EXIT_PASS if report.passed else EXIT_UNEXPLAINED


def enforce_max_cutoff(cutoff: date) -> None:
    """The hold-back rule: refuse a cut-off later than the one the shell allows."""
    raw = os.environ.get(MAX_CUTOFF_ENV, "").strip()
    if not raw:
        return
    try:
        allowed = date.fromisoformat(raw)
    except ValueError as exc:
        raise LedgerCliError(f"{MAX_CUTOFF_ENV}={raw!r} is not a date (YYYY-MM-DD)") from exc
    if cutoff > allowed:
        raise LedgerCliError(
            f"refusing: the requested cut-off {cutoff} is after {MAX_CUTOFF_ENV}={allowed}; "
            "sessions after it are held back"
        )


def _operator_orders(value: str | None) -> frozenset[str]:
    if not value:
        return frozenset()
    if value.startswith("@"):
        path = Path(value[1:])
        if not path.is_file():
            raise LedgerCliError(f"operator orders file not found: {path}")
        entries = path.read_text(encoding="utf-8").splitlines()
    else:
        entries = value.split(",")
    return frozenset(
        entry.split("#", 1)[0].strip() for entry in entries if entry.split("#", 1)[0].strip()
    )


@contextmanager
def read_only_session(database_url: str | None) -> Iterator[Session]:
    """A session that cannot write: read-only transactions on Postgres, rolled back always."""
    if database_url is None:
        from autonomous_trading_platform.config.settings import Settings  # noqa: PLC0415

        database_url = Settings().database_url
    if database_url.startswith("sqlite"):
        path = database_url.split("///", 1)[-1]
        if path and path != ":memory:" and not Path(path).is_file():
            raise LedgerCliError(f"database file not found: {path}")
        engine = create_engine(database_url)
    else:
        engine = create_engine(
            database_url, connect_args={"options": "-c default_transaction_read_only=on"}
        )
    session = Session(bind=engine, autoflush=False)
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# export-activity
# ---------------------------------------------------------------------------


def handle_export_activity(args: argparse.Namespace) -> int:
    try:
        return _export_activity(args)
    except (LedgerCliError, ActivityFormatError) as exc:
        print_error(str(exc))
        return EXIT_INPUT_ERROR


def _export_activity(args: argparse.Namespace) -> int:
    import httpx  # noqa: PLC0415

    from autonomous_trading_platform.config.enums import TradingEnvironment  # noqa: PLC0415
    from autonomous_trading_platform.config.settings import Settings  # noqa: PLC0415
    from autonomous_trading_platform.execution.clients.alpaca_broker_client import (  # noqa: PLC0415
        ACCOUNT_ACTIVITIES_PATH,
        AlpacaBrokerClient,
    )

    enforce_max_cutoff(args.until)
    if args.after > args.until:
        raise LedgerCliError(f"--after {args.after} is later than --until {args.until}")
    settings = Settings()
    if settings.trading_environment is TradingEnvironment.LIVE and not args.allow_live:
        raise LedgerCliError(
            "refusing to call the live broker; re-run with --allow-live (the call only reads)"
        )
    after, until = session_start(args.after), cutoff_instant(args.until)

    client = AlpacaBrokerClient(settings)
    try:
        raw_activities = list(client.iter_account_activities(after=after, until=until))
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            raise LedgerCliError(
                f"the broker answered 404 for {ACCOUNT_ACTIVITIES_PATH}: the account-activities "
                "path is not what this build expects. Nothing was written. Send this line back."
            ) from exc
        raise LedgerCliError(
            f"the broker answered HTTP {status} for {ACCOUNT_ACTIVITIES_PATH}; nothing was written"
        ) from exc
    finally:
        client.close()

    # Whatever the broker's own filter returned, nothing after the cut-off is kept, and
    # every line must be an activity the replay can read.
    kept: dict[str, dict] = {}
    dropped = 0
    for raw in raw_activities:
        parsed = parse_activity(raw)
        if parsed is not None and not (after <= parsed.effective_at < until):
            dropped += 1
            continue
        kept[str(raw.get("id"))] = raw
    ordered = sorted(
        kept.values(), key=lambda a: (str(a.get("transaction_time") or a.get("date")), str(a["id"]))
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(line + "\n" for line in activity_lines(ordered)), encoding="utf-8")

    types = Counter(str(a.get("activity_type")) for a in ordered)
    print(f"{len(ordered)} activities from {args.after} to {args.until} written to {args.out}")
    for activity_type, count in sorted(types.items()):
        print(f"  {activity_type}: {count}")
    if dropped:
        print(f"  ({dropped} outside the requested days were not written)")
    if ordered:
        first, last = ordered[0], ordered[-1]
        print(
            f"  first {first.get('transaction_time') or first.get('date')}, "
            f"last {last.get('transaction_time') or last.get('date')}"
        )
    return 0
