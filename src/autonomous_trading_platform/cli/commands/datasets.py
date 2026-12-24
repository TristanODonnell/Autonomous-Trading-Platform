"""``atp datasets``: move versioned Parquet datasets between a box and the S3 bucket.

``publish`` is what Box A's end-of-day chain runs; exposed here for a one-time seed from a
dev machine and for re-running after a failure. ``pull`` is the worker's nightly job.
Both read ``DATASET_S3_BUCKET`` / ``DATASET_S3_PREFIX`` / ``DATASET_S3_REGION`` and
authenticate with whatever the AWS SDK finds (instance role on a box, profile on a dev
machine).
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
from pathlib import Path

from autonomous_trading_platform.application.services.dataset_publish_service import (
    DatasetPublishService,
)
from autonomous_trading_platform.application.services.dataset_pull_service import (
    DatasetPullService,
)
from autonomous_trading_platform.cli.formatters import print_error, print_header, print_json
from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.db import session_scope
from autonomous_trading_platform.storage.parquet.object_store import ObjectStore, S3ObjectStore
from autonomous_trading_platform.universe.services.name_lists import (
    NAME_LISTS,
    name_list,
    name_list_constituents,
)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "datasets",
        help="Publish Parquet dataset versions to S3 (Box A) or pull them (worker).",
    )
    sub = parser.add_subparsers(dest="datasets_command", required=True)

    publish = sub.add_parser(
        "publish",
        help="Upload every local dataset version not yet in the bucket, then the day's index.",
    )
    publish.add_argument(
        "--trading-date",
        type=date.fromisoformat,
        default=None,
        help="Date for the publish index (default: today, UTC).",
    )
    publish.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    publish.set_defaults(func=handle_publish)

    pull = sub.add_parser(
        "pull",
        help="Download published dataset versions into DATA_ROOT and register them locally.",
    )
    scope = pull.add_mutually_exclusive_group()
    scope.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Pin to the set Box A held after this session's publish (YYYY-MM-DD).",
    )
    scope.add_argument(
        "--version",
        dest="versions",
        action="append",
        default=None,
        help="Pull only this dataset version id (repeatable).",
    )
    pull.add_argument(
        "--no-register",
        action="store_true",
        help="Download files only; do not insert dataset_versions rows.",
    )
    pull.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    pull.set_defaults(func=handle_pull)

    window = sub.add_parser(
        "build-window",
        help=(
            "Merge backfill versions into one checked raw-bars version for a research "
            "window. Refused, with nothing written, when a session is missing or short."
        ),
    )
    window.add_argument("--start", type=date.fromisoformat, required=True, help="First day.")
    window.add_argument("--end", type=date.fromisoformat, required=True, help="Last day.")
    names = window.add_mutually_exclusive_group(required=True)
    names.add_argument("--symbols", help="Comma-separated symbols, e.g. AAPL,MSFT")
    names.add_argument(
        "--symbols-file", type=Path, help="A file of symbols, separated by commas or lines."
    )
    mode = window.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--plan", action="store_true", help="List the versions it would merge; read no bars."
    )
    mode.add_argument("--enforce", action="store_true", help="Merge, check and register.")
    window.add_argument(
        "--exclude-session",
        dest="exclude_sessions",
        type=date.fromisoformat,
        action="append",
        default=None,
        help=(
            "Leave this session out (repeatable). Only for a session the feed has no "
            "usable data for: excluding a complete session is refused."
        ),
    )
    window.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    window.set_defaults(func=handle_build_window)

    history = sub.add_parser(
        "build-daily-history",
        help=(
            "Fetch daily bars of every index member between two days into one versioned "
            "dataset, with a report of what the bars hold. Nothing from the holdout is asked for."
        ),
    )
    history.add_argument("--start", type=date.fromisoformat, required=True, help="First day.")
    history.add_argument("--end", type=date.fromisoformat, required=True, help="Last day.")
    history_mode = history.add_mutually_exclusive_group(required=True)
    history_mode.add_argument(
        "--plan", action="store_true", help="Count the names and the requests; read no bars."
    )
    history_mode.add_argument("--enforce", action="store_true", help="Fetch, check and register.")
    history.add_argument(
        "--feed",
        choices=["iex", "sip"],
        default=None,
        help=(
            "The provider feed to ask. Default: the feed the platform trades on. Another "
            "feed is the screen-only exception to the one-feed rule; the version is "
            "labelled with it."
        ),
    )
    history.add_argument(
        "--names",
        choices=sorted(NAME_LISTS),
        default=None,
        help=(
            "A fixed list of names in place of the index's members: every name on every "
            "day of the window, registered under the list's name. Default: the index's "
            "members."
        ),
    )
    history.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    history.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    history.set_defaults(func=handle_build_daily_history)

    dividends = sub.add_parser(
        "build-dividend-dates",
        help=(
            "Read the ex-dividend dates of a daily history from its two closes and the "
            "provider's dividend records into one versioned dataset, with a report of "
            "where the two agree. Nothing from the holdout is read."
        ),
    )
    dividends.add_argument(
        "--daily-history", required=True, help="The daily history's dataset version id."
    )
    dividends_mode = dividends.add_mutually_exclusive_group(required=True)
    dividends_mode.add_argument(
        "--plan", action="store_true", help="Count the names and the requests; ask nothing."
    )
    dividends_mode.add_argument(
        "--enforce", action="store_true", help="Ask for the records, read the dates, register."
    )
    dividends.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    dividends.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    dividends.set_defaults(func=handle_build_dividend_dates)

    earnings = sub.add_parser(
        "build-earnings-dates",
        help=(
            "Read the results announcements of a daily history's tickers from the SEC's "
            "public filing lists into one versioned dataset, with a report of what was "
            "matched. A bench's history takes each name's company from its securities' "
            "owners; another history from the SEC's list of current tickers. Needs "
            "SEC_USER_AGENT. Nothing from the holdout is read."
        ),
    )
    earnings.add_argument(
        "--daily-history", required=True, help="The daily history's dataset version id."
    )
    earnings_mode = earnings.add_mutually_exclusive_group(required=True)
    earnings_mode.add_argument(
        "--plan",
        action="store_true",
        help="Count the tickers, and a bench's companies to ask; ask the SEC nothing.",
    )
    earnings_mode.add_argument(
        "--enforce", action="store_true", help="Ask for the filing lists, read the dates, register."
    )
    earnings.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    earnings.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    earnings.set_defaults(func=handle_build_earnings_dates)

    companies = sub.add_parser(
        "build-listed-companies",
        help=(
            "Read the companies that filed an annual or quarterly report, and the ticker "
            "each names its data files by, from the SEC's quarterly lists of filings into "
            "one versioned dataset, with a report graded against the S&P 500's members. "
            "Needs SEC_USER_AGENT. Nothing from the holdout is read."
        ),
    )
    companies.add_argument(
        "--first-quarter", required=True, help="The first quarter read, written like 2015q1."
    )
    companies.add_argument(
        "--last-quarter", required=True, help="The last quarter read, written like 2026q2."
    )
    companies_mode = companies.add_mutually_exclusive_group(required=True)
    companies_mode.add_argument(
        "--plan", action="store_true", help="Count the quarters; ask the SEC nothing."
    )
    companies_mode.add_argument(
        "--enforce",
        action="store_true",
        help="Ask for each quarter's list (some hundred megabytes each), read it, register.",
    )
    companies.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    companies.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    companies.set_defaults(func=handle_build_listed_companies)

    lookups = sub.add_parser(
        "build-bar-lookups",
        help=(
            "Ask the daily bars, as traded, of every ticker of a company list (each as of "
            "the first and of the last day a report was filed under it), of the SEC's "
            "tickers of today and of the index's members, and keep each answer in a file "
            "of its own. A build that stopped goes on where it stopped. Needs "
            "SEC_USER_AGENT. Nothing from the holdout is asked for. With --adjusted-for: "
            "the adjusted bars of the lookups a securities version is made of."
        ),
    )
    lookups.add_argument(
        "--listed-companies",
        default=None,
        help=(
            "The company list to ask from: a dataset version id (build-listed-companies). "
            "Given with --start and --end, and not with --adjusted-for."
        ),
    )
    lookups.add_argument("--start", type=date.fromisoformat, default=None, help="First day.")
    lookups.add_argument("--end", type=date.fromisoformat, default=None, help="Last day.")
    lookups.add_argument(
        "--adjusted-for",
        default=None,
        metavar="SECURITIES",
        help=(
            "Ask adjusted prices instead (splits, dividends and spin-offs taken out), and "
            "only of the lookups that give this securities version its bars (a dataset "
            "version id, build-securities), over its own window. Asks nothing of the SEC. "
            "Name the feed its bars as traded came from."
        ),
    )
    lookups_mode = lookups.add_mutually_exclusive_group(required=True)
    lookups_mode.add_argument(
        "--plan",
        action="store_true",
        help=(
            "Count the lookups and the requests, without the SEC's tickers of today; ask nothing."
        ),
    )
    lookups_mode.add_argument(
        "--enforce",
        action="store_true",
        help="Ask, write each answer, and register the version once every answer is there.",
    )
    lookups.add_argument(
        "--feed",
        choices=["iex", "sip"],
        default=None,
        help=(
            "The provider feed to ask. Default: the feed the platform trades on. The "
            "version is labelled with the feed asked."
        ),
    )
    lookups.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    lookups.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    lookups.set_defaults(func=handle_build_bar_lookups)

    securities = sub.add_parser(
        "build-securities",
        help=(
            "Make securities of a bar lookups version: cut each answer where trading "
            "stops, keep a piece only when a company was filing reports while it traded, "
            "and make one of the pieces that hold the same bars. Asks nothing of anyone: "
            "it reads what build-bar-lookups kept."
        ),
    )
    securities.add_argument(
        "--bar-lookups",
        required=True,
        help="The bar lookups to read: a dataset version id (build-bar-lookups).",
    )
    securities_mode = securities.add_mutually_exclusive_group(required=True)
    securities_mode.add_argument(
        "--plan",
        action="store_true",
        help="Work everything out and count it; write nothing.",
    )
    securities_mode.add_argument(
        "--enforce", action="store_true", help="Write the securities and register the version."
    )
    securities.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    securities.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    securities.set_defaults(func=handle_build_securities)

    ranks = sub.add_parser(
        "build-security-ranks",
        help=(
            "Rank every security of a securities version on each month's first session, "
            "by its middle day's trading in dollars over the three calendar months "
            "before. Asks nothing of anyone: it reads the bars build-securities stored. "
            "Every rank is stored; who is on a bench is cut from them afterwards."
        ),
    )
    ranks.add_argument(
        "--securities",
        required=True,
        help="The securities to rank: a dataset version id (build-securities).",
    )
    ranks_mode = ranks.add_mutually_exclusive_group(required=True)
    ranks_mode.add_argument(
        "--plan",
        action="store_true",
        help="Work the ranks out and count them; write nothing.",
    )
    ranks_mode.add_argument(
        "--enforce", action="store_true", help="Write the ranks and register the version."
    )
    ranks.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    ranks.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    ranks.set_defaults(func=handle_build_security_ranks)

    records = sub.add_parser(
        "build-corporate-action-records",
        help=(
            "Pull every corporate-action record the provider files over the window of a "
            "securities version (dividends, splits, mergers, changes of name), asked a "
            "month at a time with no ticker named, and store them as they came. Whose a "
            "record is, is read from them afterwards."
        ),
    )
    records.add_argument(
        "--securities",
        required=True,
        help="The securities whose window is asked for: a dataset version id (build-securities).",
    )
    records.add_argument(
        "--days-after",
        type=int,
        default=0,
        help=(
            "Also ask for records the provider processed up to this many days after the "
            "window's last day. It processes a dividend days to weeks after its ex-date, "
            "so without this the window's last weeks are short of records. A record of a "
            "day after the window's last is dropped before anything is stored, and only "
            "counted. Default 0: nothing past the last day is asked for."
        ),
    )
    records_mode = records.add_mutually_exclusive_group(required=True)
    records_mode.add_argument(
        "--plan",
        action="store_true",
        help="Count the months to ask for; ask nothing and write nothing.",
    )
    records_mode.add_argument(
        "--enforce", action="store_true", help="Pull the records and register the version."
    )
    records.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    records.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    records.set_defaults(func=handle_build_corporate_action_records)

    sorted_records = sub.add_parser(
        "build-security-dividends",
        help=(
            "Sort the cash-dividend records to the securities that paid them, and read "
            "each security's dividend days from the sorting: confirmed, too small to "
            "tell, disagreeing, a step with no record, and a step that is another "
            "security's dividend carried falsely. Asks nothing of anyone: it reads the "
            "records, the adjusted bars and the securities already stored."
        ),
    )
    sorted_records.add_argument(
        "--records",
        required=True,
        help="The records to sort: a dataset version id (build-corporate-action-records).",
    )
    sorted_records.add_argument(
        "--adjusted",
        required=True,
        help=(
            "The adjusted bars of the securities: a dataset version id (build-bar-lookups "
            "with --securities). The securities are the ones it was pulled for."
        ),
    )
    sorted_mode = sorted_records.add_mutually_exclusive_group(required=True)
    sorted_mode.add_argument(
        "--plan",
        action="store_true",
        help="Sort the records and count the rows; write nothing.",
    )
    sorted_mode.add_argument(
        "--enforce", action="store_true", help="Write the rows and register the version."
    )
    sorted_records.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    sorted_records.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    sorted_records.set_defaults(func=handle_build_security_dividends)

    pair = sub.add_parser(
        "build-security-adjusted-bars",
        help=(
            "Lay an adjusted close and an adjusted volume beside each security's bar as "
            "traded: the provider's adjusted closes with the steps taken out that are "
            "another security's dividend, the answers of two lookups on one footing, and "
            "a volume restated for the splits kept. Asks nothing of anyone: it reads the "
            "security dividends, and the adjusted bars and the securities they were "
            "sorted on."
        ),
    )
    pair.add_argument(
        "--dividends",
        required=True,
        help=(
            "The security dividends: a dataset version id (build-security-dividends). "
            "The adjusted bars and the securities are the ones it was sorted on."
        ),
    )
    pair_mode = pair.add_mutually_exclusive_group(required=True)
    pair_mode.add_argument(
        "--plan",
        action="store_true",
        help="Work the rows out and count them; write nothing.",
    )
    pair_mode.add_argument(
        "--enforce", action="store_true", help="Write the rows and register the version."
    )
    pair.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    pair.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    pair.set_defaults(func=handle_build_security_adjusted_bars)

    bench = sub.add_parser(
        "build-bench",
        help=(
            "Cut a bench: each month's most traded securities among those who count (a "
            "company filing by the day, not once a year, no commodity fund), written as a "
            "daily history and its dividend dates, in the shape the tests read, with the "
            "member days, the ends written off and the days left out beside the bars. "
            "Asks nothing of anyone: it reads the security adjusted bars, the ranks, and "
            "the dividends and the company list those were made from."
        ),
    )
    bench.add_argument(
        "--adjusted-bars",
        required=True,
        help="The bars: a dataset version id (build-security-adjusted-bars).",
    )
    bench.add_argument(
        "--ranks",
        required=True,
        help="The ranks of the same securities: a dataset version id (build-security-ranks).",
    )
    bench.add_argument(
        "--top",
        type=int,
        required=True,
        help="How many securities the bench takes in on a rank day.",
    )
    bench_mode = bench.add_mutually_exclusive_group(required=True)
    bench_mode.add_argument(
        "--plan",
        action="store_true",
        help="Work the bench out and count it; write nothing.",
    )
    bench_mode.add_argument(
        "--enforce", action="store_true", help="Write the two versions and register them."
    )
    bench.add_argument(
        "--output", type=Path, default=None, help="Also write the result, report included, here."
    )
    bench.add_argument("--data-root", type=Path, default=None, help="Override DATA_ROOT.")
    bench.set_defaults(func=handle_build_bench)

    remote = sub.add_parser("list-remote", help="List dataset versions published to the bucket.")
    remote.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="List the set from this session's publish index instead of every manifest.",
    )
    remote.set_defaults(func=handle_list_remote)


def _store(settings: Settings) -> ObjectStore:
    if not settings.dataset_s3_bucket:
        raise RuntimeError("DATASET_S3_BUCKET is not set")
    return S3ObjectStore(settings.dataset_s3_bucket, region=settings.dataset_s3_region)


def handle_publish(args: argparse.Namespace) -> int:
    settings = Settings()
    trading_date = args.trading_date or datetime.now(UTC).date()
    print_header(f"Publishing dataset versions to s3://{settings.dataset_s3_bucket}")
    with session_scope() as session:
        result = DatasetPublishService(
            _store(settings),
            session=session,
            data_root=args.data_root,
            prefix=settings.dataset_s3_prefix,
            git_sha=settings.git_sha,
        ).publish_new_versions(trading_date=trading_date)
    print_json(result.summary())
    return 0


def handle_pull(args: argparse.Namespace) -> int:
    settings = Settings()
    print_header(f"Pulling dataset versions from s3://{settings.dataset_s3_bucket}")
    with session_scope() as session:
        result = DatasetPullService(
            _store(settings),
            session=session,
            data_root=args.data_root,
            prefix=settings.dataset_s3_prefix,
        ).pull(versions=args.versions, as_of=args.as_of, register=not args.no_register)
    print_json(result.summary())
    return 0


_PRICE_JUMPS_PRINTED = 50


def handle_build_window(args: argparse.Namespace) -> int:
    from autonomous_trading_platform.application.services.research_window_dataset_service import (
        ResearchWindowDatasetService,
    )

    text = args.symbols if args.symbols else args.symbols_file.read_text(encoding="utf-8")
    # Commas, spaces and line breaks all separate names.
    symbols = text.replace(",", " ").split()
    print_header(f"Research window dataset {args.start} to {args.end}")
    try:
        with session_scope() as session:
            result = ResearchWindowDatasetService(session, base_path=args.data_root).build_window(
                start=args.start,
                end=args.end,
                symbols=symbols,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                exclude_sessions=args.exclude_sessions or [],
            )
    except ValueError as exc:
        print_error(f"Window dataset not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    # A long list of jumps would bury the rest: print the first ones and the count.
    payload["price_jump_count"] = len(result.price_jumps)
    payload["price_jumps"] = payload["price_jumps"][:_PRICE_JUMPS_PRINTED]
    print_json(payload)
    if result.status == "refused":
        print_error("Window dataset not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_daily_history(args: argparse.Namespace) -> int:
    from autonomous_trading_platform.application.services.daily_history_service import (
        DailyHistoryService,
    )

    feed = f", feed {args.feed}" if args.feed else ""
    listed = f", the list {args.names}" if args.names else ""
    print_header(f"Daily history {args.start} to {args.end}{feed}{listed}")
    try:
        with session_scope() as session:
            # No feed named: the service asks the feed the platform trades on. A list is
            # handed over only when one is named: with none the service is built as it
            # always was, and reads the index's members.
            if args.names:
                service = DailyHistoryService(
                    session,
                    base_path=args.data_root,
                    feed=args.feed,
                    constituents=name_list_constituents(name_list(args.names)),
                )
            else:
                service = DailyHistoryService(session, base_path=args.data_root, feed=args.feed)
            result = service.build(
                start=args.start,
                end=args.end,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
            )
    except ValueError as exc:
        print_error(f"Daily history not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Daily history not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_dividend_dates(args: argparse.Namespace) -> int:
    from autonomous_trading_platform.application.services.dividend_dates_service import (
        DividendDatesService,
    )

    print_header(f"Dividend dates of {args.daily_history}")
    with session_scope() as session:
        result = DividendDatesService(session, base_path=args.data_root).build(
            daily_history=args.daily_history,
            now_utc=datetime.now(UTC),
            plan_only=args.plan,
        )
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Dividend dates not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_earnings_dates(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.earnings_dates_service import (
        EarningsDatesService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Earnings dates of {args.daily_history}")
    with session_scope() as session:
        result = EarningsDatesService(session, base_path=args.data_root).build(
            daily_history=args.daily_history,
            now_utc=datetime.now(UTC),
            plan_only=args.plan,
            progress=say,
        )
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Earnings dates not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_listed_companies(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.listed_companies_service import (
        ListedCompaniesService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Listed companies {args.first_quarter} to {args.last_quarter}")
    with session_scope() as session:
        result = ListedCompaniesService(session, base_path=args.data_root).build(
            first_quarter=args.first_quarter,
            last_quarter=args.last_quarter,
            now_utc=datetime.now(UTC),
            plan_only=args.plan,
            progress=say,
        )
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Listed companies not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_bar_lookups(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.bar_lookups_service import (
        BarLookupsService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    adjusted = args.adjusted_for is not None
    window = (args.listed_companies, args.start, args.end)
    if adjusted and any(value is not None for value in window):
        print_error(
            "Bar lookups not built: with --adjusted-for the lookups and the window are the "
            "securities' own; --listed-companies, --start and --end are not given"
        )
        return 1
    if not adjusted and any(value is None for value in window):
        print_error(
            "Bar lookups not built: give --listed-companies, --start and --end, or --adjusted-for"
        )
        return 1
    feed = f", feed {args.feed}" if args.feed else ""
    print_header(
        f"Adjusted bar lookups of {args.adjusted_for}{feed}"
        if adjusted
        else f"Bar lookups {args.start} to {args.end}{feed}"
    )
    try:
        with session_scope() as session:
            # No feed named: the service asks the feed the platform trades on.
            service = BarLookupsService(session, base_path=args.data_root, feed=args.feed)
            if adjusted:
                result = service.build_adjusted(
                    securities=args.adjusted_for,
                    now_utc=datetime.now(UTC),
                    plan_only=args.plan,
                    progress=say,
                )
            else:
                result = service.build(
                    listed_companies=args.listed_companies,
                    start=args.start,
                    end=args.end,
                    now_utc=datetime.now(UTC),
                    plan_only=args.plan,
                    progress=say,
                )
    except ValueError as exc:
        print_error(f"Bar lookups not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status in ("refused", "incomplete"):
        print_error("Bar lookups not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_securities(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.securities_service import (
        SecuritiesService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Securities of {args.bar_lookups}")
    try:
        with session_scope() as session:
            result = SecuritiesService(session, base_path=args.data_root).build(
                bar_lookups=args.bar_lookups,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                progress=say,
            )
    except ValueError as exc:
        # What was written does not hold what was made, or an answer changed while it
        # was read: the build has removed its own folder.
        print_error(f"Securities not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Securities not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_security_ranks(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.security_ranks_service import (
        SecurityRanksService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Security ranks of {args.securities}")
    try:
        with session_scope() as session:
            result = SecurityRanksService(session, base_path=args.data_root).build(
                securities=args.securities,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                progress=say,
            )
    except ValueError as exc:
        # The securities' files do not hold what their manifest says, or what was
        # written does not read back: the build has removed its own folder.
        print_error(f"Security ranks not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Security ranks not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_corporate_action_records(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.corporate_action_records_service import (
        CorporateActionRecordsService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Corporate action records of {args.securities}")
    try:
        with session_scope() as session:
            result = CorporateActionRecordsService(
                session, base_path=args.data_root, days_after=args.days_after
            ).build(
                securities=args.securities,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                progress=say,
            )
    except ValueError as exc:
        # A count of days below zero, or what was written does not read back: the pull
        # has removed its own folder.
        print_error(f"Corporate action records not pulled: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status in ("refused", "failed"):
        print_error("Corporate action records not pulled: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_security_dividends(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.security_dividends_service import (
        SecurityDividendsService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Security dividends of {args.records}")
    try:
        with session_scope() as session:
            result = SecurityDividendsService(session, base_path=args.data_root).build(
                records=args.records,
                adjusted=args.adjusted,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                progress=say,
            )
    except ValueError as exc:
        # A version's files do not hold what it was registered with, or what was
        # written does not read back: the build has removed its own folder.
        print_error(f"Security dividends not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Security dividends not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_security_adjusted_bars(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.security_adjusted_bars_service import (
        SecurityAdjustedBarsService,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"Security adjusted bars of {args.dividends}")
    try:
        with session_scope() as session:
            result = SecurityAdjustedBarsService(session, base_path=args.data_root).build(
                dividends=args.dividends,
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                progress=say,
            )
    except ValueError as exc:
        # A version's files do not hold what it was registered with, or what was
        # written does not read back: the build has removed its own folder.
        print_error(f"Security adjusted bars not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Security adjusted bars not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_build_bench(args: argparse.Namespace) -> int:
    import sys

    from autonomous_trading_platform.application.services.bench_service import (
        BenchService,
        bench_settings,
    )

    def say(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    print_header(f"A bench of the top {args.top} of {args.adjusted_bars}")
    try:
        with session_scope() as session:
            result = BenchService(session, base_path=args.data_root).build(
                adjusted_bars=args.adjusted_bars,
                ranks=args.ranks,
                settings=bench_settings(args.top),
                now_utc=datetime.now(UTC),
                plan_only=args.plan,
                progress=say,
            )
    except ValueError as exc:
        # A version's files do not hold what it was registered with, or what was
        # written does not read back: the build has removed its own folder.
        print_error(f"Bench not built: {exc}")
        return 1
    payload = result.model_dump(mode="json")
    if args.output is not None:
        import json

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print_json(payload)
    if result.status == "refused":
        print_error("Bench not built: " + "; ".join(result.errors))
        return 1
    return 0


def handle_list_remote(args: argparse.Namespace) -> int:
    settings = Settings()
    service = DatasetPullService(_store(settings), prefix=settings.dataset_s3_prefix)
    versions = service.versions_as_of(args.as_of) if args.as_of else service.remote_versions()
    print_json({"bucket": settings.dataset_s3_bucket, "count": len(versions), "versions": versions})
    return 0
