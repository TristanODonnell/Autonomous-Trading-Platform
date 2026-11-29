"""``atp research signal-screen``: its options, ``--describe``, and the exit codes."""

from __future__ import annotations

import json

import pytest

from autonomous_trading_platform.cli.commands import research as research_cmd
from autonomous_trading_platform.cli.main import build_parser
from autonomous_trading_platform.research.signal_screen.libraries import V1

_BASE = ["research", "signal-screen"]
_RUN = [*_BASE, "--dataset-version", "raw_bars_x", "--universe-timeline", "universe_timeline_y"]


def test_the_command_is_registered_with_its_defaults():
    args = build_parser().parse_args(_BASE)
    assert args.func is research_cmd.handle_signal_screen
    assert (args.library, args.describe, args.format) == ("v1", False, "text")
    assert args.dataset_version is None and args.universe_timeline is None
    assert args.scale is None and args.flips is None and args.seed is None

    args = build_parser().parse_args(
        [*_RUN, "--scale", "daily", "--flips", "200", "--seed", "5", "--output", "out.json"]
    )
    assert (args.scale, args.flips, args.seed, args.output) == (["daily"], 200, 5, "out.json")
    with pytest.raises(SystemExit):
        build_parser().parse_args([*_BASE, "--scale", "hourly"])


def test_describe_prints_the_library_and_reads_nothing(monkeypatch, capsys):
    def no_database():
        raise AssertionError("--describe must not open a database session")

    monkeypatch.setattr(research_cmd, "get_session", no_database)
    assert research_cmd.handle_signal_screen(build_parser().parse_args([*_BASE, "--describe"])) == 0
    text = capsys.readouterr().out
    assert text.splitlines()[0] == "Library v1: 80 rows"
    assert "5m.z20_low_15" in text and f"hash {V1.content_hash()}" in text

    args = build_parser().parse_args([*_BASE, "--describe", "--format", "json"])
    assert research_cmd.handle_signal_screen(args) == 0
    described = json.loads(capsys.readouterr().out)
    assert described["hash"] == V1.content_hash() and len(described["rows"]) == 80
    assert described["rows"][0]["condition"] == "rate_of_change(lookback=10) > 0"


def test_a_run_needs_a_dataset_and_a_timeline(monkeypatch, capsys):
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    assert research_cmd.handle_signal_screen(build_parser().parse_args(_BASE)) == 2
    assert "--dataset-version and --universe-timeline are needed" in capsys.readouterr().out
    args = build_parser().parse_args([*_BASE, "--library", "v9", "--describe"])
    assert research_cmd.handle_signal_screen(args) == 2
    assert "no library named 'v9'" in capsys.readouterr().out


class _Session:
    closed = False

    def close(self) -> None:
        self.closed = True


def test_a_run_hands_the_service_its_options_and_writes_the_result(monkeypatch, capsys, tmp_path):
    from autonomous_trading_platform.application.services import signal_screen_service as service

    session = _Session()
    seen: dict = {}
    report = {"library": {"name": "v1"}, "marker": 1}

    def source(given, *, dataset_version, universe_timeline):
        seen["source"] = (given, dataset_version, universe_timeline)
        return "the source"

    def run(given, *, library, scales, settings, progress):
        seen["run"] = (given, library, scales, settings.flips, settings.seed)
        progress("bars AAA")
        return report

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "signal_screen_source", source)
    monkeypatch.setattr(service, "run_signal_screen", run)
    output = tmp_path / "screen" / "result.json"
    args = build_parser().parse_args(
        [
            *_RUN,
            "--scale",
            "daily",
            "--flips",
            "200",
            "--format",
            "json",
            "--output",
            str(output),
        ]
    )
    assert research_cmd.handle_signal_screen(args) == 0
    assert seen["source"] == (session, "raw_bars_x", "universe_timeline_y")
    # The seed stays the declared one when only the flips are changed.
    assert seen["run"] == ("the source", V1, ("daily",), 200, 20261127)
    assert session.closed
    captured = capsys.readouterr()
    assert json.loads(captured.out) == report and "bars AAA" in captured.err
    assert json.loads(output.read_text(encoding="utf-8")) == report

    # Without --scale or --flips: both scales, the declared settings.
    assert (
        research_cmd.handle_signal_screen(build_parser().parse_args([*_RUN, "--format", "json"]))
        == 0
    )
    assert seen["run"][2:] == (("5min", "daily"), 10_000, 20261127)


def test_a_run_that_cannot_be_loaded_says_why_and_exits_one(monkeypatch, capsys):
    from autonomous_trading_platform.application.services import signal_screen_service as service

    session = _Session()

    def source(given, *, dataset_version, universe_timeline):
        raise service.SignalScreenError("dataset version raw_bars_x is not registered")

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "signal_screen_source", source)
    assert research_cmd.handle_signal_screen(build_parser().parse_args(_RUN)) == 1
    assert "signal screen: dataset version raw_bars_x is not registered" in capsys.readouterr().out
    assert session.closed


# --------------------------------------------------------------------- stage 2: a daily history

_HISTORY = [*_BASE, "--library", "v2", "--daily-history", "daily_history_z"]


def test_describe_prints_library_v2_with_its_ranking_rows(capsys):
    from autonomous_trading_platform.research.signal_screen.libraries import V2

    args = build_parser().parse_args([*_BASE, "--library", "v2", "--describe"])
    assert args.daily_history is None
    assert research_cmd.handle_signal_screen(args) == 0
    text = capsys.readouterr().out
    assert text.splitlines()[0] == "Library v2: 52 rows"
    assert "r.mom_12_1_top" in text and f"hash {V2.content_hash()}" in text


def test_a_library_is_run_on_the_data_it_was_declared_for(monkeypatch, capsys):
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    parse = build_parser().parse_args

    assert research_cmd.handle_signal_screen(parse([*_BASE, "--library", "v2"])) == 2
    assert "--daily-history is needed to run library v2" in capsys.readouterr().out
    for extra in (
        ["--dataset-version", "raw_bars_x"],
        ["--universe-timeline", "universe_timeline_y"],
        ["--scale", "daily"],
    ):
        assert research_cmd.handle_signal_screen(parse([*_HISTORY, *extra])) == 2
        assert "library v2 is run on a daily history" in capsys.readouterr().out
    # v1 was declared for the research window: a daily history is not its data.
    assert research_cmd.handle_signal_screen(parse([*_RUN, "--daily-history", "d"])) == 2
    assert "--daily-history does not apply" in capsys.readouterr().out


def test_a_v2_run_reads_the_daily_history_and_writes_the_result(monkeypatch, capsys, tmp_path):
    from autonomous_trading_platform.application.services import (
        history_screen_service as history_service,
    )
    from autonomous_trading_platform.application.services import signal_screen_service as service
    from autonomous_trading_platform.research.signal_screen.libraries import V2

    session = _Session()
    seen: dict = {}
    report = {"library": {"name": "v2"}, "marker": 2}

    def source(given, *, daily_history):
        seen["source"] = (given, daily_history)
        return "the history"

    def run(given, *, library, settings, progress):
        seen["run"] = (given, library, settings.flips, settings.seed)
        progress("bars AAA")
        return report

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(history_service, "history_screen_source", source)
    monkeypatch.setattr(history_service, "run_history_screen", run)
    # The stage 1 reader is not touched by a v2 run.
    monkeypatch.setattr(service, "signal_screen_source", lambda *a, **k: pytest.fail("stage 1"))
    output = tmp_path / "result.json"
    args = build_parser().parse_args([*_HISTORY, "--format", "json", "--output", str(output)])
    assert research_cmd.handle_signal_screen(args) == 0
    assert seen["source"] == (session, "daily_history_z")
    assert seen["run"] == ("the history", V2, 10_000, 20261127)
    assert session.closed
    captured = capsys.readouterr()
    assert json.loads(captured.out) == report and "bars AAA" in captured.err
    assert json.loads(output.read_text(encoding="utf-8")) == report


def test_a_v2_run_that_cannot_be_loaded_says_why_and_exits_one(monkeypatch, capsys):
    from autonomous_trading_platform.application.services import (
        history_screen_service as history_service,
    )
    from autonomous_trading_platform.application.services.daily_history_loader import (
        DailyHistoryLoadError,
    )

    for error in (
        history_service.HistoryScreenError("nothing from 2026-05-18 on may be read"),
        DailyHistoryLoadError("dataset version daily_history_z is not registered"),
    ):
        session = _Session()

        def source(given, *, daily_history, error=error):
            raise error

        monkeypatch.setattr(research_cmd, "get_session", lambda session=session: session)
        monkeypatch.setattr(history_service, "history_screen_source", source)
        assert research_cmd.handle_signal_screen(build_parser().parse_args(_HISTORY)) == 1
        assert f"signal screen: {error}" in capsys.readouterr().out
        assert session.closed
