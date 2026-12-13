"""``atp research event-test``: its options, ``--describe``, ``--reach``, ``--run``, and
the exit codes."""

from __future__ import annotations

import json

import pytest

from autonomous_trading_platform.cli.commands import research as research_cmd
from autonomous_trading_platform.cli.main import build_parser
from autonomous_trading_platform.research.event_test import ideas
from autonomous_trading_platform.research.event_test.ideas import (
    DIVIDEND_MONTH,
    DIVIDEND_MONTH_OFF_INDEX,
    EARNINGS_MONTH,
)

_BASE = ["research", "event-test"]
_DATA = [*_BASE, "--daily-history", "daily_history_x", "--dividend-dates", "dividend_dates_y"]
_REACH = [*_DATA, "--reach"]
_RUN = [*_DATA, "--run"]
_EARNINGS = [*_BASE, "--idea", "earnings_month", "--daily-history", "daily_history_x"]
_EARNINGS_DATA = [*_EARNINGS, "--earnings-dates", "earnings_dates_z"]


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
    assert args.earnings_dates is None
    assert (args.plants, args.flips, args.seed, args.output) == (0, None, None, None)
    assert (args.run, args.placebo) == (False, False)
    args = build_parser().parse_args([*_RUN, "--placebo", "--flips", "200"])
    assert (args.run, args.placebo, args.reach, args.flips) == (True, True, False, 200)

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
    assert described["lags"] == [3, 6, 9, 12]
    assert described["measured_only"] is False and described["confirmed"] is True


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
    # Nothing is read without saying which of the two, and not both at once.
    for neither_or_both in (_DATA, [*_REACH, "--run"]):
        assert research_cmd.handle_event_test(parse(neither_or_both)) == 2
        assert "say one of --reach" in capsys.readouterr().out
    assert research_cmd.handle_event_test(parse([*_REACH, "--placebo"])) == 2
    assert "--placebo goes with --run" in capsys.readouterr().out
    assert research_cmd.handle_event_test(parse([*_RUN, "--plants", "3"])) == 2
    assert "--plants goes with --reach" in capsys.readouterr().out


def test_the_one_run_is_at_the_cards_own_settings_and_on_the_confirmed_card(monkeypatch, capsys):
    """Refused before a session is opened: the edge is the same at any draws and seed,
    so a run at others, or of another card, would be another look."""
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    parse = build_parser().parse_args
    for other in (["--flips", "200"], ["--seed", "5"]):
        assert research_cmd.handle_event_test(parse([*_RUN, *other])) == 2
        said = capsys.readouterr().out
        assert "idea dividend_month is run at its card's own draws and seed" in said
        assert "--run --placebo" in said

    monkeypatch.setattr(ideas, "CONFIRMED", {"dividend_month": "0" * 64})
    assert research_cmd.handle_event_test(parse(_RUN)) == 2
    assert "is not the card that was confirmed" in capsys.readouterr().out
    monkeypatch.setattr(ideas, "CONFIRMED", {})
    assert research_cmd.handle_event_test(parse(_RUN)) == 2
    assert "idea dividend_month has no confirmed card: it is not run" in capsys.readouterr().out
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({"dividend_month"}))
    assert research_cmd.handle_event_test(parse(_RUN)) == 2
    assert "is declared to be measured, not yet to be run" in capsys.readouterr().out


def _run_report(*, placebo: bool = False, flips: int | None = None) -> dict:
    from autonomous_trading_platform.research.event_test.month_run import run_month_idea
    from tests.research.event_test.world import FOUND, SESSIONS, made_up_returns

    return run_month_idea(
        FOUND,
        made_up_returns(seed=2, drift=0.0005),
        idea=DIVIDEND_MONTH,
        sessions=SESSIONS,
        placebo=placebo,
        flips=flips,
    )


def test_a_run_hands_the_service_its_options_and_prints_the_reading(monkeypatch, capsys, tmp_path):
    from autonomous_trading_platform.application.services import event_test_service as service

    session = _Session()
    seen: dict = {}

    def source(given, *, daily_history, dividend_dates, earnings_dates, index_names):
        seen["source"] = (given, daily_history, dividend_dates, earnings_dates)
        seen["index_names"] = index_names
        return "the source"

    def run(given, *, idea, placebo, flips, seed, progress):
        seen["run"] = (given, idea, placebo, flips, seed)
        progress("the gap and its luck")
        return _run_report(placebo=placebo, flips=flips)

    def no_reach(*args, **kwargs):
        raise AssertionError("--run must not work out the reach on its own")

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "event_test_source", source)
    monkeypatch.setattr(service, "run_event_idea", run)
    monkeypatch.setattr(service, "run_event_reach", no_reach)

    assert research_cmd.handle_event_test(build_parser().parse_args(_RUN)) == 0
    assert seen["source"] == (session, "daily_history_x", "dividend_dates_y", None)
    # The dividend month counts every member: which are the index's is not loaded.
    assert seen["index_names"] is False
    assert seen["run"] == ("the source", DIVIDEND_MONTH, False, None, None)
    assert session.closed
    captured = capsys.readouterr()
    assert "the gap and its luck" in captured.err
    lines = captured.out.splitlines()
    assert lines[0].startswith("The one run of dividend_month (card 5570627e3939)")
    assert any(line.startswith("  a finding: ") for line in lines)
    assert "Reading (adopted by the user on 2026-12-01" in captured.out

    # A rehearsal: a placebo, at any settings; the result as JSON and as a file.
    output = tmp_path / "event" / "run.json"
    args = build_parser().parse_args(
        [*_RUN, "--placebo", "--flips", "200", "--format", "json", "--output", str(output)]
    )
    assert research_cmd.handle_event_test(args) == 0
    assert seen["run"] == ("the source", DIVIDEND_MONTH, True, 200, None)
    printed = json.loads(capsys.readouterr().out)
    assert printed["settings"]["placebo"] is True and printed["of"].startswith("a placebo")
    assert json.loads(output.read_text(encoding="utf-8")) == printed
    args = build_parser().parse_args([*_RUN, "--placebo"])
    assert research_cmd.handle_event_test(args) == 0
    assert capsys.readouterr().out.startswith("A rehearsal of the run of dividend_month")


def test_a_rehearsal_on_a_placebo_is_not_held_to_the_confirmed_card(monkeypatch, capsys):
    """It reads no result of the idea, so it runs while the idea is measured only."""
    from autonomous_trading_platform.application.services import event_test_service as service

    seen: list = []
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({"dividend_month"}))
    monkeypatch.setattr(research_cmd, "get_session", _Session)
    monkeypatch.setattr(service, "event_test_source", lambda *args, **kwargs: "the source")
    monkeypatch.setattr(
        service,
        "run_event_idea",
        lambda given, **kwargs: seen.append(kwargs["placebo"]) or _run_report(placebo=True),
    )
    assert research_cmd.handle_event_test(build_parser().parse_args([*_RUN, "--placebo"])) == 0
    assert seen == [True]
    assert "A rehearsal of the run" in capsys.readouterr().out


def test_a_reach_hands_the_service_its_options_and_writes_the_result(monkeypatch, capsys, tmp_path):
    from autonomous_trading_platform.application.services import event_test_service as service

    session = _Session()
    seen: dict = {}
    report = _report()

    def source(given, *, daily_history, dividend_dates, earnings_dates, index_names):
        seen["source"] = (given, daily_history, dividend_dates, earnings_dates)
        seen["index_names"] = index_names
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
    assert seen["source"] == (session, "daily_history_x", "dividend_dates_y", None)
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

    def source(given, *, daily_history, dividend_dates, earnings_dates, index_names):
        raise RuntimeError("dataset version dividend_dates_y is not registered in this database")

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "event_test_source", source)
    assert research_cmd.handle_event_test(build_parser().parse_args(_REACH)) == 1
    assert "event test: dataset version dividend_dates_y is not registered" in (
        capsys.readouterr().out
    )
    assert session.closed
    # The run says why in the same way, and reads out nothing.
    session.closed = False
    assert research_cmd.handle_event_test(build_parser().parse_args(_RUN)) == 1
    assert "event test: dataset version dividend_dates_y is not registered" in (
        capsys.readouterr().out
    )
    assert session.closed


# ------------------------------------------------------------- the earnings month


def test_an_idea_is_given_the_kind_of_dates_its_card_names(monkeypatch, capsys):
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    parse = build_parser().parse_args
    # The earnings month reads earnings dates: dividend dates do not stand in for them.
    for without in ([*_EARNINGS, "--reach"], [*_EARNINGS, "--dividend-dates", "y", "--reach"]):
        assert research_cmd.handle_event_test(parse(without)) == 2
        assert "--daily-history and --earnings-dates are needed" in capsys.readouterr().out
    # One table, of the idea's kind: the other is not read beside it.
    both = [*_EARNINGS_DATA, "--dividend-dates", "y", "--reach"]
    assert research_cmd.handle_event_test(parse(both)) == 2
    assert "idea earnings_month reads --earnings-dates: --dividend-dates is not read" in (
        capsys.readouterr().out
    )
    assert research_cmd.handle_event_test(parse([*_REACH, "--earnings-dates", "z"])) == 2
    assert "idea dividend_month reads --dividend-dates: --earnings-dates is not read" in (
        capsys.readouterr().out
    )


def test_the_earnings_month_is_described_measured_and_run_on_its_card(monkeypatch, capsys):
    from autonomous_trading_platform.application.services import event_test_service as service

    parse = build_parser().parse_args
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    describe = [*_BASE, "--idea", "earnings_month", "--describe"]
    assert research_cmd.handle_event_test(parse(describe)) == 0
    text = capsys.readouterr().out
    assert text.splitlines()[0] == "Idea earnings_month"
    assert f"  hash {EARNINGS_MONTH.content_hash()}" in text
    assert (
        text.splitlines()[-1] == "  Confirmed by the user: declared to be run once, on this card."
    )
    # Its one run is at the card's own settings: at others it is refused before a
    # session is opened, as any idea's is.
    assert research_cmd.handle_event_test(parse([*_EARNINGS_DATA, "--run", "--flips", "200"])) == 2
    assert "idea earnings_month is run at its card's own draws and seed" in capsys.readouterr().out
    # And while an idea is declared to be measured, its run is refused whole.
    with monkeypatch.context() as patch:
        patch.setattr(ideas, "MEASURED_ONLY", frozenset({"earnings_month"}))
        assert research_cmd.handle_event_test(parse([*_EARNINGS_DATA, "--run"])) == 2
        assert "idea earnings_month is declared to be measured, not yet to be run" in (
            capsys.readouterr().out
        )

    # What a run could see is worked out, on the earnings dates.
    session = _Session()
    seen: dict = {}

    def source(given, *, daily_history, dividend_dates, earnings_dates, index_names):
        seen["source"] = (given, daily_history, dividend_dates, earnings_dates)
        seen["index_names"] = index_names
        return "the source"

    def reach(given, *, idea, plants, flips, seed, progress):
        seen["reach"] = (given, idea, plants)
        return {**_report(), "idea": EARNINGS_MONTH.describe()}

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "event_test_source", source)
    monkeypatch.setattr(service, "run_event_reach", reach)
    assert research_cmd.handle_event_test(parse([*_EARNINGS_DATA, "--reach"])) == 0
    assert seen["source"] == (session, "daily_history_x", None, "earnings_dates_z")
    assert seen["index_names"] is False
    assert seen["reach"] == ("the source", EARNINGS_MONTH, 0)
    assert capsys.readouterr().out.startswith("What a run of earnings_month could see")
    assert session.closed

    # Its one run: the confirmed card, on the earnings dates, at the card's own settings.
    def run(given, *, idea, placebo, flips, seed, progress):
        seen["run"] = (given, idea, placebo, flips, seed)
        return {**_run_report(), "idea": EARNINGS_MONTH.describe()}

    monkeypatch.setattr(service, "run_event_idea", run)
    assert research_cmd.handle_event_test(parse([*_EARNINGS_DATA, "--run"])) == 0
    assert seen["source"] == (session, "daily_history_x", None, "earnings_dates_z")
    assert seen["run"] == ("the source", EARNINGS_MONTH, False, None, None)
    assert capsys.readouterr().out.startswith("The one run of earnings_month (card fe43123ced6a)")


# ------------------------------------------------------- the index's members left out


def test_an_idea_that_leaves_the_indexs_members_out_has_them_loaded(monkeypatch, capsys):
    from autonomous_trading_platform.application.services import event_test_service as service

    parse = build_parser().parse_args
    off_index = [*_DATA[:2], "--idea", "dividend_month_off_index", *_DATA[2:]]
    monkeypatch.setattr(research_cmd, "get_session", lambda: pytest.fail("no session expected"))
    describe = [*_BASE, "--idea", "dividend_month_off_index", "--describe"]
    assert research_cmd.handle_event_test(parse(describe)) == 0
    text = capsys.readouterr().out
    assert text.splitlines()[0] == "Idea dividend_month_off_index"
    assert "  A name that is the index's is not counted (" in text
    assert text.splitlines()[-1] == (
        "  Confirmed by the user: declared to be run once, on this card."
    )
    # Declared to be measured again, its run is refused before a session is opened.
    with monkeypatch.context() as patch:
        patch.setattr(ideas, "MEASURED_ONLY", frozenset({"dividend_month_off_index"}))
        assert research_cmd.handle_event_test(parse([*off_index, "--run"])) == 2
        assert "idea dividend_month_off_index is declared to be measured" in (
            capsys.readouterr().out
        )

    # What a run could see is worked out, with the bench's index names asked for.
    session = _Session()
    seen: dict = {}

    def source(given, *, daily_history, dividend_dates, earnings_dates, index_names):
        seen["source"] = (given, daily_history, dividend_dates, earnings_dates, index_names)
        return "the source"

    def reach(given, *, idea, plants, flips, seed, progress):
        seen["reach"] = (given, idea, plants)
        return {**_report(), "idea": DIVIDEND_MONTH_OFF_INDEX.describe()}

    monkeypatch.setattr(research_cmd, "get_session", lambda: session)
    monkeypatch.setattr(service, "event_test_source", source)
    monkeypatch.setattr(service, "run_event_reach", reach)
    assert research_cmd.handle_event_test(parse([*off_index, "--reach", "--plants", "40"])) == 0
    assert seen["source"] == (session, "daily_history_x", "dividend_dates_y", None, True)
    assert seen["reach"] == ("the source", DIVIDEND_MONTH_OFF_INDEX, 40)
    assert capsys.readouterr().out.startswith("What a run of dividend_month_off_index could see")
    assert session.closed

    # Its one run asks for them too, and is handed the confirmed card.
    def run(given, *, idea, placebo, flips, seed, progress):
        seen["run"] = (given, idea, placebo, flips, seed)
        return {**_run_report(), "idea": DIVIDEND_MONTH_OFF_INDEX.describe()}

    seen.pop("source")
    monkeypatch.setattr(service, "run_event_idea", run)
    assert research_cmd.handle_event_test(parse([*off_index, "--run"])) == 0
    assert seen["source"] == (session, "daily_history_x", "dividend_dates_y", None, True)
    assert seen["run"] == ("the source", DIVIDEND_MONTH_OFF_INDEX, False, None, None)
    assert capsys.readouterr().out.startswith("The one run of dividend_month_off_index (card 54c3")

    # A history that is no bench's cannot say which they are: said, and nothing read out.
    def not_a_bench(given, **asked):
        raise service.EventTestError(
            "daily history daily_history_x is not a bench's: which of its names are an "
            "index's is not known"
        )

    monkeypatch.setattr(service, "event_test_source", not_a_bench)
    assert research_cmd.handle_event_test(parse([*off_index, "--reach"])) == 1
    assert "event test: daily history daily_history_x is not a bench's" in capsys.readouterr().out
