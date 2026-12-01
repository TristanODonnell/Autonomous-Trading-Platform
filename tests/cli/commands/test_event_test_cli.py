"""``atp research event-test``: its options, ``--describe``, and the exit codes."""

from __future__ import annotations

import json

import pytest

from autonomous_trading_platform.cli.commands import research as research_cmd
from autonomous_trading_platform.cli.main import build_parser
from autonomous_trading_platform.research.event_test import ideas
from autonomous_trading_platform.research.event_test.ideas import DIVIDEND_MONTH

_BASE = ["research", "event-test"]
_DATA = [*_BASE, "--daily-history", "daily_history_x", "--dividend-dates", "dividend_dates_y"]
_REACH = [*_DATA, "--reach"]


class _Session:
    closed = False

    def close(self) -> None:
        self.closed = True


def _report() -> dict:
    size = {"bp_a_session": 1.0, "pct_a_month": 0.2, "pct_a_year": 2.52}
    return {
        "idea": DIVIDEND_MONTH.describe(),
        "settings": {"flips": 200, "seed": 5, "cells": 1, "q": 0.1, "rehearsal": True},
        "months": {"held": 3, "first": "2017-03", "last": "2017-05", "not_known": 14},
        "sessions": {
            "counted": 60,
            "first": "2017-03-01",
            "last": "2017-05-31",
            "held_and_not_counted": 0,
            "a_month": 20.0,
        },
        "baskets": {"predicted": None, "others": None, "names_ever_held": 0},
        "luck": {"tested": True, "reason": None, "draws": 200, "blocks": 12, "block_sessions": 5},
        "reach": {"found_share": 0.8, "passes_alone": size, "found_4_in_5": size, "luck_sd": size},
        "placebos": None,
        "marker": 1,
    }


def test_the_command_is_registered_with_its_defaults():
    args = build_parser().parse_args(_BASE)
    assert args.func is research_cmd.handle_event_test
    assert (args.idea, args.describe, args.reach, args.format) == (
        "dividend_month",
        False,
        False,
        "text",
    )
    assert args.daily_history is None and args.dividend_dates is None
    assert (args.plants, args.flips, args.seed, args.output) == (0, None, None, None)

    args = build_parser().parse_args(
        [*_REACH, "--plants", "40", "--flips", "200", "--seed", "5", "--output", "out.json"]
    )
    assert (args.daily_history, args.dividend_dates) == ("daily_history_x", "dividend_dates_y")
    assert (args.reach, args.plants, args.flips, args.seed) == (True, 40, 200, 5)
    assert args.output == "out.json"


def test_describe_prints_the_card_and_reads_nothing(monkeypatch, capsys):
    def no_database():
        raise AssertionError("--describe must not open a database session")

    monkeypatch.setattr(research_cmd, "get_session", no_database)
    assert research_cmd.handle_event_test(build_parser().parse_args([*_BASE, "--describe"])) == 0
    text = capsys.readouterr().out
    assert text.splitlines()[0] == "Idea dividend_month"
    assert f"hash {DIVIDEND_MONTH.content_hash()}" in text

    args = build_parser().parse_args([*_BASE, "--describe", "--format", "json"])
    assert research_cmd.handle_event_test(args) == 0
    described = json.loads(capsys.readouterr().out)
    assert described["hash"] == DIVIDEND_MONTH.content_hash()
    assert described["lags"] == [3, 6, 9, 12] and described["measured_only"] is True


def test_what_cannot_be_asked_for_exits_two_and_opens_no_session(monkeypatch, capsys):
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    parse = build_parser().parse_args
    assert research_cmd.handle_event_test(parse([*_BASE, "--idea", "momentum", "--describe"])) == 2
    assert "no idea is named 'momentum'" in capsys.readouterr().out
    assert research_cmd.handle_event_test(parse([*_BASE, "--reach"])) == 2
    assert "--daily-history and --dividend-dates are needed" in capsys.readouterr().out
    assert research_cmd.handle_event_test(parse([*_BASE, "--daily-history", "x", "--reach"])) == 2
    assert "--daily-history and --dividend-dates are needed" in capsys.readouterr().out
    assert research_cmd.handle_event_test(parse([*_REACH, "--plants", "-1"])) == 2
    assert "--plants is not negative" in capsys.readouterr().out


def test_an_idea_is_not_run_before_it_is_declared_to_be(monkeypatch, capsys):
    """Without --reach nothing is read: a run waits for the card and the rule its result
    is read by to be confirmed."""
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    assert research_cmd.handle_event_test(build_parser().parse_args(_DATA)) == 2
    said = capsys.readouterr().out
    assert "idea dividend_month is declared to be measured, not yet to be run" in said
    assert "--reach works out what a run could see and reads out no result" in said
    # An idea no longer measured only still has no run built here.
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset())
    assert research_cmd.handle_event_test(build_parser().parse_args(_DATA)) == 2
    assert "no run is built for idea dividend_month" in capsys.readouterr().out


def test_a_reach_hands_the_service_its_options_and_writes_the_result(monkeypatch, capsys, tmp_path):
    from autonomous_trading_platform.application.services import event_test_service as service

    session = _Session()
    seen: dict = {}
    report = _report()

    def source(given, *, daily_history, dividend_dates):
        seen["source"] = (given, daily_history, dividend_dates)
        return "the source"

    def reach(given, *, idea, plants, flips, seed, progress):
        seen["reach"] = (given, idea, plants, flips, seed)
        progress("bars AAA")
        return report

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "event_test_source", source)
    monkeypatch.setattr(service, "run_event_reach", reach)
    output = tmp_path / "event" / "reach.json"
    args = build_parser().parse_args(
        [*_REACH, "--plants", "40", "--flips", "200", "--format", "json", "--output", str(output)]
    )
    assert research_cmd.handle_event_test(args) == 0
    assert seen["source"] == (session, "daily_history_x", "dividend_dates_y")
    # The seed stays the card's own (None here) when only the draws are changed.
    assert seen["reach"] == ("the source", DIVIDEND_MONTH, 40, 200, None)
    assert session.closed
    captured = capsys.readouterr()
    assert json.loads(captured.out) == report and "bars AAA" in captured.err
    assert json.loads(output.read_text(encoding="utf-8")) == report

    # As text: the lines of the reach. Without options: the card's own settings.
    assert research_cmd.handle_event_test(build_parser().parse_args(_REACH)) == 0
    assert seen["reach"][2:] == (0, None, None)
    text = capsys.readouterr().out
    assert text.splitlines()[0].startswith("What a run of dividend_month could see")
    assert "found four times in five at: 2.52% a year" in text


def test_data_that_cannot_be_loaded_says_why_and_exits_one(monkeypatch, capsys):
    from autonomous_trading_platform.application.services import event_test_service as service

    session = _Session()

    def source(given, *, daily_history, dividend_dates):
        raise RuntimeError("dataset version dividend_dates_y is not registered in this database")

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "event_test_source", source)
    assert research_cmd.handle_event_test(build_parser().parse_args(_REACH)) == 1
    assert "event test: dataset version dividend_dates_y is not registered" in (
        capsys.readouterr().out
    )
    assert session.closed
