import argparse

from dotenv import load_dotenv

from autonomous_trading_platform.cli.commands import (
    admin,
    backtesting,
    controls,
    datasets,
    diagnostics,
    execution,
    features,
    governance,
    ingestion,
    ledger,
    operations,
    platform,
    portfolio,
    research,
    risk,
    runtime,
    safety,
    settings,
    strategy,
    universe,
    worker,
)
from autonomous_trading_platform.cli.runner import run_handler


def build_parser():
    parser = argparse.ArgumentParser(prog="atp")
    subparsers = parser.add_subparsers(dest="domain", required=True)

    safety.register(subparsers)
    diagnostics.register(subparsers)
    ingestion.register(subparsers)
    strategy.register(subparsers)
    execution.register(subparsers)
    runtime.register(subparsers)
    controls.register(subparsers)
    backtesting.register(subparsers)
    admin.register(subparsers)
    operations.register(subparsers)
    portfolio.register(subparsers)
    universe.register(subparsers)
    features.register(subparsers)
    research.register(subparsers)
    settings.register(subparsers)
    risk.register(subparsers)
    governance.register(subparsers)
    platform.register(subparsers)
    datasets.register(subparsers)
    worker.register(subparsers)
    ledger.register(subparsers)
    return parser


def main() -> int:
    load_dotenv()

    from autonomous_trading_platform.observability.telemetry import setup_telemetry

    setup_telemetry("atp-cli")

    parser = build_parser()
    args = parser.parse_args()

    if not hasattr(args, "func"):
        parser.print_help()
        return 1

    return run_handler(args.func, args)


if __name__ == "__main__":
    raise SystemExit(main())
