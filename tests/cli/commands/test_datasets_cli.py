from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from autonomous_trading_platform.application.services import (
    research_window_dataset_service as window_service,
)
from autonomous_trading_platform.cli.commands import datasets as datasets_cmd
from autonomous_trading_platform.cli.main import build_parser
from autonomous_trading_platform.contracts.runtime.research_window_dataset import (
    PriceJump,
    ResearchWindowDatasetResult,
)


class TestDatasetsParserCoverage:
    def test_publish_registered(self) -> None:
        parser = build_parser()

        args = parser.parse_args(["datasets", "publish"])
        assert args.func is datasets_cmd.handle_publish
        assert args.trading_date is None
        assert args.data_root is None

        args = parser.parse_args(
            ["datasets", "publish", "--trading-date", "2026-10-12", "--data-root", "data"]
        )
        assert args.trading_date == date(2026, 10, 12)
        assert args.data_root == Path("data")

    def test_pull_registered_with_pinning_options(self) -> None:
        parser = build_parser()

        args = parser.parse_args(["datasets", "pull"])
        assert args.func is datasets_cmd.handle_pull
        assert args.as_of is None
        assert args.versions is None
        assert args.no_register is False

        args = parser.parse_args(["datasets", "pull", "--as-of", "2026-10-12", "--no-register"])
        assert args.as_of == date(2026, 10, 12)
        assert args.no_register is True

        args = parser.parse_args(
            ["datasets", "pull", "--version", "raw_bars_v1", "--version", "returns_v1"]
        )
        assert args.versions == ["raw_bars_v1", "returns_v1"]

        with pytest.raises(SystemExit):
            parser.parse_args(
                ["datasets", "pull", "--as-of", "2026-10-12", "--version", "raw_bars_v1"]
            )

    def test_list_remote_registered(self) -> None:
        parser = build_parser()

        args = parser.parse_args(["datasets", "list-remote"])
        assert args.func is datasets_cmd.handle_list_remote
        assert args.as_of is None

        args = parser.parse_args(["datasets", "list-remote", "--as-of", "2026-10-12"])
        assert args.as_of == date(2026, 10, 12)


def test_store_requires_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    # Settings() wants broker keys in paper mode. No broker is called; without these
    # the test would need a developer's local .env.
    monkeypatch.setenv("PAPER_BROKER_API_KEY", "test-key")
    monkeypatch.setenv("PAPER_BROKER_API_SECRET", "test-secret")
    monkeypatch.delenv("DATASET_S3_BUCKET", raising=False)
    from autonomous_trading_platform.config.settings import Settings

    with pytest.raises(RuntimeError, match="DATASET_S3_BUCKET"):
        datasets_cmd._store(Settings())


class TestBuildWindowCli:
    """``atp datasets build-window``: options, the symbols file, and the exit codes."""

    _BASE = ["datasets", "build-window", "--start", "2024-10-01", "--end", "2026-11-16"]
    # What the stand-in service returns, or raises when it is an exception.
    result: ResearchWindowDatasetResult | Exception

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                pass

            def build_window(self, **kwargs: Any) -> ResearchWindowDatasetResult:
                calls.append(kwargs)
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(window_service, "ResearchWindowDatasetService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> ResearchWindowDatasetResult:
        return ResearchWindowDatasetResult(
            status=status,  # type: ignore[arg-type]
            start=date(2024, 10, 1),
            end=date(2026, 11, 16),
            symbols=["AAPL", "MSFT"],
            **fields,
        )

    def test_registered_and_needs_a_mode_and_names(self) -> None:
        parser = build_parser()

        args = parser.parse_args([*self._BASE, "--symbols", "AAPL,MSFT", "--plan"])
        assert args.func is datasets_cmd.handle_build_window
        assert (args.start, args.end) == (date(2024, 10, 1), date(2026, 11, 16))
        assert args.plan is True and args.enforce is False

        for incomplete in (
            [*self._BASE, "--symbols", "AAPL"],
            [*self._BASE, "--enforce"],
            [*self._BASE, "--symbols", "AAPL", "--plan", "--enforce"],
            [*self._BASE, "--symbols", "AAPL", "--symbols-file", "names.txt", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_names_come_from_a_file_and_a_built_dataset_exits_zero(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        names = tmp_path / "names.txt"
        names.write_text("AAPL,MSFT\nNVDA\n", encoding="utf-8")
        self.result = self._result("created", dataset_version_id="raw_bars_x", rows=10)

        args = build_parser().parse_args([*self._BASE, "--symbols-file", str(names), "--enforce"])
        code = args.func(args)

        assert code == 0
        assert [n.strip() for n in built[0]["symbols"]] == ["AAPL", "MSFT", "NVDA"]
        assert built[0]["plan_only"] is False
        assert (built[0]["start"], built[0]["end"]) == (date(2024, 10, 1), date(2026, 11, 16))
        assert '"dataset_version_id": "raw_bars_x"' in capsys.readouterr().out

    def test_sessions_to_leave_out_are_passed_on(self, built: list[dict[str, Any]]) -> None:
        self.result = self._result("created", dataset_version_id="raw_bars_x")
        parser = build_parser()

        args = parser.parse_args([*self._BASE, "--symbols", "AAPL", "--enforce"])
        assert args.exclude_sessions is None
        assert args.func(args) == 0
        assert built[0]["exclude_sessions"] == []

        args = parser.parse_args(
            [
                *self._BASE,
                "--symbols",
                "AAPL",
                "--enforce",
                "--exclude-session",
                "2024-12-23",
                "--exclude-session",
                "2025-03-10",
            ]
        )
        assert args.func(args) == 0
        assert built[1]["exclude_sessions"] == [date(2024, 12, 23), date(2025, 3, 10)]

    def test_a_refused_dataset_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["1 session(s) have no bars for any symbol"])

        args = build_parser().parse_args([*self._BASE, "--symbols", "AAPL,MSFT", "--enforce"])
        code = args.func(args)

        assert code == 1
        printed = capsys.readouterr()
        assert "Window dataset not built: 1 session(s) have no bars" in printed.out + printed.err

    def test_a_bad_request_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("--end 2024-01-01 is before --start 2024-10-01")

        args = build_parser().parse_args([*self._BASE, "--symbols", "AAPL", "--plan"])
        code = args.func(args)

        assert code == 1
        assert built[0]["plan_only"] is True
        printed = capsys.readouterr()
        assert "Window dataset not built: --end 2024-01-01" in printed.out + printed.err

    def test_a_long_list_of_price_jumps_is_cut_and_counted(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        jump = PriceJump(
            symbol="AAPL",
            timestamp=datetime(2025, 1, 2, 14, 30, tzinfo=UTC),
            previous_close=100.0,
            close=10.0,
            change=-0.9,
        )
        self.result = self._result("created", price_jumps=[jump] * 60)

        args = build_parser().parse_args([*self._BASE, "--symbols", "AAPL", "--enforce"])
        code = args.func(args)

        out = capsys.readouterr().out
        assert code == 0
        assert '"price_jump_count": 60' in out
        assert out.count('"previous_close"') == 50


class TestBuildDailyHistoryCli:
    """``atp datasets build-daily-history``: options, the result file, the exit codes."""

    _BASE = ["datasets", "build-daily-history", "--start", "2020-07-27", "--end", "2026-05-15"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            daily_history_service as history_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None, feed: Any = None) -> None:
                calls.append({"base_path": base_path, "feed": feed})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(history_service, "DailyHistoryService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.daily_history import (
            DailyHistoryBuildResult,
        )

        return DailyHistoryBuildResult(
            status=status,  # type: ignore[arg-type]
            start=date(2020, 7, 27),
            end=date(2026, 5, 15),
            feed="iex",
            index_name="sp500",
            **fields,
        )

    def test_registered_and_needs_a_window_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_daily_history
        assert (args.start, args.end) == (date(2020, 7, 27), date(2026, 5, 15))
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        # No feed named: the feed the platform trades on.
        assert args.feed is None
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-daily-history", "--start", "2020-07-27", "--plan"],
            [*self._BASE, "--plan", "--feed", "otc"],  # a feed is iex or sip
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_feed_is_asked_for_by_name_and_only_then(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Decided by the user on 2026-11-29: the screen, and nothing else, may read SIP
        daily bars. The command passes on a feed that is named and none otherwise."""
        self.result = self._result("planned", tickers=736, lookup_days=140)
        named = build_parser().parse_args([*self._BASE, "--plan", "--feed", "sip"])
        assert named.func(named) == 0
        assert built[-1]["feed"] == "sip"
        assert "feed sip" in capsys.readouterr().out
        plain = build_parser().parse_args([*self._BASE, "--plan"])
        assert plain.func(plain) == 0
        assert built[-1]["feed"] is None
        assert "feed sip" not in capsys.readouterr().out

    def test_a_plan_reads_no_bars_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned", tickers=623, lookup_days=101)
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert (built[0]["start"], built[0]["end"]) == (date(2020, 7, 27), date(2026, 5, 15))
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        out = capsys.readouterr().out
        assert '"status": "planned"' in out and '"tickers": 623' in out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="daily_history_x", tickers=623, content_hash="ab" * 32
        )
        output = tmp_path / "pull" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == ("created", "daily_history_x")
        assert written["end"] == "2026-05-15" and written["content_hash"] == "ab" * 32
        assert '"dataset_version_id": "daily_history_x"' in capsys.readouterr().out

    def test_a_refusal_or_a_bad_window_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result(
            "refused", errors=["the window ends on 2026-05-18; nothing from 2026-05-18 on"]
        )
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Daily history not built: the window ends on 2026-05-18" in capsys.readouterr().out

        self.result = ValueError("start must be on or before end")
        assert args.func(args) == 1
        assert "Daily history not built: start must be on or before end" in capsys.readouterr().out

    @pytest.fixture()
    def listed(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """As ``built``, with a stand-in that also takes the membership handed in."""
        from autonomous_trading_platform.application.services import (
            daily_history_service as history_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(
                self,
                session: Any,
                *,
                base_path: Any = None,
                feed: Any = None,
                constituents: Any = None,
            ) -> None:
                calls.append({"base_path": base_path, "feed": feed, "constituents": constituents})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(history_service, "DailyHistoryService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def test_a_list_is_named_only_from_the_lists_there_are(self) -> None:
        parser = build_parser()
        named = parser.parse_args([*self._BASE, "--plan", "--names", "faber_funds"])
        assert named.names == "faber_funds"
        assert parser.parse_args([*self._BASE, "--plan"]).names is None
        with pytest.raises(SystemExit):
            parser.parse_args([*self._BASE, "--plan", "--names", "nope"])

    def test_a_named_list_is_handed_to_the_service_as_its_membership(
        self, listed: list[dict[str, Any]]
    ) -> None:
        self.result = self._result("planned", tickers=6, lookup_days=1)
        args = build_parser().parse_args(
            [
                *self._BASE,
                "--plan",
                "--names",
                "faber_funds",
                "--feed",
                "sip",
                "--data-root",
                "data",
            ]
        )
        assert args.func(args) == 0
        assert (listed[0]["base_path"], listed[0]["feed"]) == (Path("data"), "sip")
        assert listed[0]["plan_only"] is True
        constituents = listed[0]["constituents"]
        assert constituents.index_name == "faber_funds"
        assert constituents.members_as_of(date(2020, 7, 27)) == [
            "BIL",
            "DBC",
            "EFA",
            "IEF",
            "SPY",
            "VNQ",
        ]

    def test_the_header_names_the_list_only_when_one_is_named(
        self, listed: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned", tickers=6, lookup_days=1)
        named = build_parser().parse_args([*self._BASE, "--plan", "--names", "faber_funds"])
        assert named.func(named) == 0
        assert "the list faber_funds" in capsys.readouterr().out
        plain = build_parser().parse_args([*self._BASE, "--plan"])
        assert plain.func(plain) == 0
        assert "the list" not in capsys.readouterr().out


class TestBuildDividendDatesCli:
    """``atp datasets build-dividend-dates``: options, the result file, the exit codes."""

    _BASE = ["datasets", "build-dividend-dates", "--daily-history", "daily_history_x"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            dividend_dates_service as dates_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(dates_service, "DividendDatesService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.dividend_dates import (
            DividendDatesBuildResult,
        )

        return DividendDatesBuildResult(
            status=status,  # type: ignore[arg-type]
            daily_history="daily_history_x",
            first_day=date(2016, 1, 4),
            last_day=date(2026, 5, 15),
            **fields,
        )

    def test_registered_and_needs_a_history_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_dividend_dates
        assert args.daily_history == "daily_history_x"
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-dividend-dates", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_asks_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned", tickers=734, requests=15)
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert built[0]["daily_history"] == "daily_history_x"
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        out = capsys.readouterr().out
        assert "Dividend dates of daily_history_x" in out
        assert '"status": "planned"' in out and '"requests": 15' in out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="dividend_dates_x", tickers=734, content_hash="cd" * 32
        )
        output = tmp_path / "dates" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == ("created", "dividend_dates_x")
        assert written["last_day"] == "2026-05-15" and written["content_hash"] == "cd" * 32
        assert '"dataset_version_id": "dividend_dates_x"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result(
            "refused", errors=["dataset version daily_history_x is not registered"]
        )
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert (
            "Dividend dates not built: dataset version daily_history_x" in capsys.readouterr().out
        )


class TestBuildEarningsDatesCli:
    """``atp datasets build-earnings-dates``: options, the result file, the exit codes."""

    _BASE = ["datasets", "build-earnings-dates", "--daily-history", "daily_history_x"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            earnings_dates_service as dates_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("company 0 of 583")
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(dates_service, "EarningsDatesService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.earnings_dates import (
            EarningsDatesBuildResult,
        )

        return EarningsDatesBuildResult(
            status=status,  # type: ignore[arg-type]
            daily_history="daily_history_x",
            first_day=date(2016, 1, 4),
            last_day=date(2026, 5, 15),
            **fields,
        )

    def test_registered_and_needs_a_history_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_earnings_dates
        assert args.daily_history == "daily_history_x"
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-earnings-dates", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_asks_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned", tickers=734)
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert built[0]["daily_history"] == "daily_history_x"
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Earnings dates of daily_history_x" in captured.out
        assert '"status": "planned"' in captured.out and '"tickers": 734' in captured.out
        # How far the asking is goes to the other stream: the result stays JSON alone.
        assert "company 0 of 583" in captured.err and "company 0 of" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created",
            dataset_version_id="earnings_dates_x",
            tickers=734,
            requests=1195,
            content_hash="ef" * 32,
        )
        output = tmp_path / "dates" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == ("created", "earnings_dates_x")
        assert written["requests"] == 1195 and written["content_hash"] == "ef" * 32
        assert '"dataset_version_id": "earnings_dates_x"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["SEC_USER_AGENT is not set"])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Earnings dates not built: SEC_USER_AGENT is not set" in capsys.readouterr().out


class TestBuildListedCompaniesCli:
    """``atp datasets build-listed-companies``: options, the result file, the exit codes."""

    _BASE = [
        "datasets",
        "build-listed-companies",
        "--first-quarter",
        "2015q1",
        "--last-quarter",
        "2026q2",
    ]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            listed_companies_service as companies_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("quarter 2015q1 (1 of 46)")
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(companies_service, "ListedCompaniesService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.listed_companies import (
            ListedCompaniesBuildResult,
        )

        return ListedCompaniesBuildResult(
            status=status,  # type: ignore[arg-type]
            first_quarter="2015q1",
            last_quarter="2026q2",
            quarters=46,
            **fields,
        )

    def test_registered_and_needs_both_quarters_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_listed_companies
        assert (args.first_quarter, args.last_quarter) == ("2015q1", "2026q2")
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-listed-companies", "--first-quarter", "2015q1", "--plan"],
            ["datasets", "build-listed-companies", "--last-quarter", "2026q2", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_asks_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert (built[0]["first_quarter"], built[0]["last_quarter"]) == ("2015q1", "2026q2")
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Listed companies 2015q1 to 2026q2" in captured.out
        assert '"status": "planned"' in captured.out and '"quarters": 46' in captured.out
        # How far the asking is goes to the other stream: the result stays JSON alone.
        assert "quarter 2015q1 (1 of 46)" in captured.err and "1 of 46" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created",
            dataset_version_id="listed_companies_x",
            requests=46,
            content_hash="ab" * 32,
        )
        output = tmp_path / "companies" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == (
            "created",
            "listed_companies_x",
        )
        assert written["requests"] == 46 and written["content_hash"] == "ab" * 32
        assert '"dataset_version_id": "listed_companies_x"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["SEC_USER_AGENT is not set"])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Listed companies not built: SEC_USER_AGENT is not set" in capsys.readouterr().out


class TestBuildBarLookupsCli:
    """``atp datasets build-bar-lookups``: options, the result file, the exit codes."""

    _BASE = [
        "datasets",
        "build-bar-lookups",
        "--listed-companies",
        "listed_companies_x",
        "--start",
        "2016-01-04",
        "--end",
        "2026-05-15",
    ]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            bar_lookups_service as lookups_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None, feed: Any = None) -> None:
                calls.append({"base_path": base_path, "feed": feed})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs, asked="as traded")
                kwargs["progress"]("part 1 of 4800: 25 ticker(s) as of 2016-02-26")
                return test.result

            def build_adjusted(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs, asked="adjusted")
                kwargs["progress"]("part 1 of 1500: 25 ticker(s) as of 2016-02-26")
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(lookups_service, "BarLookupsService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.bar_lookups import (
            BarLookupsBuildResult,
        )

        return BarLookupsBuildResult(
            status=status,  # type: ignore[arg-type]
            listed_companies="listed_companies_x",
            start=date(2016, 1, 4),
            end=date(2026, 5, 15),
            lookups=33000,
            parts=4800,
            **fields,
        )

    def test_registered_and_needs_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_bar_lookups
        assert args.listed_companies == "listed_companies_x"
        assert (args.start, args.end) == (date(2016, 1, 4), date(2026, 5, 15))
        assert (args.plan, args.enforce, args.feed) == (True, False, None)
        assert (args.output, args.data_root) == (None, None)
        assert parser.parse_args([*self._BASE, "--enforce", "--feed", "sip"]).feed == "sip"
        assert args.adjusted_for is None
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            [*self._BASE, "--plan", "--feed", "otc"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_without_the_list_or_a_day_of_the_window_nothing_is_built(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        without_the_list = [word for word in self._BASE if "listed" not in word]
        for incomplete in (
            [*self._BASE[:-2], "--plan"],
            [*self._BASE[:4], *self._BASE[6:], "--plan"],
            [*without_the_list, "--plan"],
        ):
            args = build_parser().parse_args(incomplete)
            assert args.func(args) == 1
            assert "give --listed-companies, --start and --end" in capsys.readouterr().out
        assert built == []

    def test_adjusted_bars_are_asked_for_a_securities_version_and_nothing_else_is_given(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned", securities="securities_x", adjustment="all")
        asked = ["datasets", "build-bar-lookups", "--adjusted-for", "securities_x"]
        args = build_parser().parse_args([*asked, "--plan", "--feed", "sip"])
        assert args.func(args) == 0
        assert built[0]["asked"] == "adjusted" and built[0]["securities"] == "securities_x"
        assert built[0]["plan_only"] is True and built[0]["feed"] == "sip"
        assert "listed_companies" not in built[0] and "start" not in built[0]
        assert built[0]["now_utc"].tzinfo is UTC
        captured = capsys.readouterr()
        assert "Adjusted bar lookups of securities_x, feed sip" in captured.out
        assert '"adjustment": "all"' in captured.out
        assert "part 1 of 1500" in captured.err

        # The lookups and the window are the securities' own: naming either is refused.
        for extra in (
            ["--listed-companies", "listed_companies_x"],
            ["--start", "2016-01-04"],
            ["--end", "2026-05-15"],
        ):
            args = build_parser().parse_args([*asked, *extra, "--enforce"])
            assert args.func(args) == 1
            assert "with --adjusted-for" in capsys.readouterr().out
        assert len(built) == 1

    def test_a_plan_asks_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert built[0]["asked"] == "as traded"
        # No feed named: the service is left to ask the feed the platform trades on.
        assert built[0]["feed"] is None
        assert built[0]["listed_companies"] == "listed_companies_x"
        assert (built[0]["start"], built[0]["end"]) == (date(2016, 1, 4), date(2026, 5, 15))
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Bar lookups 2016-01-04 to 2026-05-15" in captured.out
        assert '"status": "planned"' in captured.out and '"lookups": 33000' in captured.out
        # How far the asking is goes to the other stream: the result stays JSON alone.
        assert "part 1 of 4800" in captured.err and "part 1 of 4800" not in captured.out

    def test_a_build_asks_the_feed_named_and_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created",
            dataset_version_id="bar_lookups_x",
            feed="sip",
            requests=4800,
            content_hash="ab" * 32,
        )
        output = tmp_path / "lookups" / "result.json"
        args = build_parser().parse_args(
            [*self._BASE, "--enforce", "--feed", "sip", "--output", str(output)]
        )
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["feed"] == "sip"
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == ("created", "bar_lookups_x")
        assert written["requests"] == 4800 and written["content_hash"] == "ab" * 32
        captured = capsys.readouterr()
        assert "Bar lookups 2016-01-04 to 2026-05-15, feed sip" in captured.out
        assert '"dataset_version_id": "bar_lookups_x"' in captured.out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["SEC_USER_AGENT is not set"])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Bar lookups not built: SEC_USER_AGENT is not set" in capsys.readouterr().out

    def test_a_build_with_parts_missing_exits_one_so_a_job_is_not_taken_for_done(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "incomplete",
            dataset_version_id="bar_lookups_x",
            parts_missing=3,
            errors=["3 request(s) failed and their parts are missing"],
        )
        output = tmp_path / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 1
        assert "Bar lookups not built: 3 request(s) failed" in capsys.readouterr().out
        # The result is written all the same: it names the version to go on from.
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["parts_missing"]) == ("incomplete", 3)
        assert written["dataset_version_id"] == "bar_lookups_x"

    def test_settings_the_service_will_not_take_exit_one(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from autonomous_trading_platform.application.services import (
            bar_lookups_service as lookups_service,
        )

        class _Service:
            def __init__(self, session: Any, **_: Any) -> None:
                pass

            def build(self, **_: Any) -> Any:
                raise ValueError("start must be on or before end")

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(lookups_service, "BarLookupsService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Bar lookups not built: start must be on or before end" in capsys.readouterr().out


class TestBuildSecuritiesCli:
    """``atp datasets build-securities``: options, the result file, the exit codes."""

    _BASE = ["datasets", "build-securities", "--bar-lookups", "bar_lookups_x"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import securities_service

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("read 500 of 3441 parts; 5000 pieces kept")
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(securities_service, "SecuritiesService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.securities import (
            SecuritiesBuildResult,
            SecuritiesReport,
        )

        return SecuritiesBuildResult(
            status=status,  # type: ignore[arg-type]
            bar_lookups="bar_lookups_x",
            report=SecuritiesReport(lookups=33000, securities=14000),
            **fields,
        )

    def test_registered_and_needs_the_lookups_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_securities
        assert args.bar_lookups == "bar_lookups_x"
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-securities", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_writes_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert built[0]["bar_lookups"] == "bar_lookups_x"
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Securities of bar_lookups_x" in captured.out
        assert '"status": "planned"' in captured.out and '"securities": 14000' in captured.out
        # How far the build is goes to the other stream: the result stays JSON alone.
        assert "read 500 of 3441 parts" in captured.err
        assert "read 500 of 3441 parts" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="securities_x", parts=60, content_hash="cd" * 32
        )
        output = tmp_path / "securities" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["base_path"] is None
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == ("created", "securities_x")
        assert written["parts"] == 60 and written["content_hash"] == "cd" * 32
        assert written["report"]["securities"] == 14000
        assert '"dataset_version_id": "securities_x"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["bar lookups bar_lookups_x is not whole"])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert "Securities not built: bar lookups bar_lookups_x is not whole" in out

    def test_a_build_that_stops_on_what_it_wrote_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("the parts hold 4 securities and the manifest 5")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert "Securities not built: the parts hold 4 securities and the manifest 5" in out


class TestBuildSecurityRanksCli:
    """``atp datasets build-security-ranks``: options, the result file, the exit codes."""

    _BASE = ["datasets", "build-security-ranks", "--securities", "securities_x"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import security_ranks_service

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("read part 3 of 36: 400000 bars")
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(security_ranks_service, "SecurityRanksService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.security_ranks import (
            SecurityRanksBuildResult,
            SecurityRanksReport,
        )

        return SecurityRanksBuildResult(
            status=status,  # type: ignore[arg-type]
            securities="securities_x",
            months_before=3,
            report=SecurityRanksReport(securities=9198, rank_days=122, rows=650000),
            **fields,
        )

    def test_registered_and_needs_the_securities_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_security_ranks
        assert args.securities == "securities_x"
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-security-ranks", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_writes_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert built[0]["securities"] == "securities_x"
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Security ranks of securities_x" in captured.out
        assert '"status": "planned"' in captured.out and '"rank_days": 122' in captured.out
        # How far the build is goes to the other stream: the result stays JSON alone.
        assert "read part 3 of 36" in captured.err and "read part 3 of 36" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="security_ranks_x", content_hash="ef" * 32
        )
        output = tmp_path / "ranks" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["base_path"] is None
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == ("created", "security_ranks_x")
        assert written["content_hash"] == "ef" * 32 and written["report"]["rows"] == 650000
        assert '"dataset_version_id": "security_ranks_x"' in capsys.readouterr().out

    def test_ranks_already_built_exit_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("up_to_date", dataset_version_id="security_ranks_x")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 0
        assert '"status": "up_to_date"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["securities securities_x is not whole"])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert "Security ranks not built: securities securities_x is not whole" in out

    def test_a_build_that_stops_on_what_it_read_or_wrote_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("the parts hold 9 bars, the manifest 10")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert "Security ranks not built: the parts hold 9 bars, the manifest 10" in out


class TestBuildCorporateActionRecordsCli:
    """``atp datasets build-corporate-action-records``: options, the result file, the
    exit codes."""

    _BASE = ["datasets", "build-corporate-action-records", "--securities", "securities_x"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            corporate_action_records_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None, days_after: int = 0) -> None:
                if days_after < 0:
                    raise ValueError(f"days_after is {days_after}: it cannot be negative")
                calls.append({"base_path": base_path, "days_after": days_after})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("2019-03: 3054 record(s) kept")
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(
            corporate_action_records_service, "CorporateActionRecordsService", _Service
        )
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.corporate_action_records import (
            CorporateActionRecordsBuildResult,
            CorporateActionRecordsReport,
        )

        return CorporateActionRecordsBuildResult(
            status=status,  # type: ignore[arg-type]
            securities="securities_x",
            months=125,
            report=CorporateActionRecordsReport(months_asked=125, rows=380000),
            **fields,
        )

    def test_registered_and_needs_the_securities_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_corporate_action_records
        assert args.securities == "securities_x"
        # Nothing past the window's last day is asked for unless it is said.
        assert args.days_after == 0
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        assert parser.parse_args([*self._BASE, "--plan", "--days-after", "90"]).days_after == 90
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-corporate-action-records", "--plan"],
            [*self._BASE, "--plan", "--days-after", "many"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_asks_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert (built[0]["securities"], built[0]["days_after"]) == ("securities_x", 0)
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Corporate action records of securities_x" in captured.out
        assert '"status": "planned"' in captured.out and '"months": 125' in captured.out
        # How far the pull is goes to the other stream: the result stays JSON alone.
        assert "2019-03: 3054" in captured.err and "2019-03: 3054" not in captured.out

    def test_a_pull_passes_the_days_after_and_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="corporate_action_records_x", content_hash="ab" * 32
        )
        output = tmp_path / "records" / "result.json"
        args = build_parser().parse_args(
            [*self._BASE, "--enforce", "--days-after", "90", "--output", str(output)]
        )
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["base_path"] is None
        assert built[0]["days_after"] == 90
        written = json.loads(output.read_text(encoding="utf-8"))
        assert written["status"] == "created"
        assert written["dataset_version_id"] == "corporate_action_records_x"
        assert written["content_hash"] == "ab" * 32 and written["report"]["rows"] == 380000
        assert '"dataset_version_id": "corporate_action_records_x"' in capsys.readouterr().out

    def test_records_already_pulled_exit_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("up_to_date", dataset_version_id="corporate_action_records_x")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 0
        assert '"status": "up_to_date"' in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("status", "error"),
        [
            ("refused", "securities securities_x is not whole"),
            ("failed", "2016-03-01 to 2016-03-31: not answered after 4 tries (status 429)"),
        ],
    )
    def test_a_refusal_or_a_request_never_answered_exits_one_and_says_why(
        self,
        built: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
        status: str,
        error: str,
    ) -> None:
        self.result = self._result(status, errors=[error])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert f"Corporate action records not pulled: {error}" in capsys.readouterr().out

    def test_a_pull_that_stops_on_what_it_wrote_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("what was written does not read back as it was pulled")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert "Corporate action records not pulled: what was written does not read back" in out

    def test_a_count_of_days_below_zero_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--days-after", "-5"])
        assert args.func(args) == 1
        assert built == []
        assert "Corporate action records not pulled: days_after is -5" in capsys.readouterr().out


class TestBuildSecurityDividendsCli:
    """``atp datasets build-security-dividends``: options, the result file, the exit
    codes."""

    _BASE = [
        "datasets",
        "build-security-dividends",
        "--records",
        "corporate_action_records_x",
        "--adjusted",
        "bar_lookups_x",
    ]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import security_dividends_service

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("read 500 of 9000 parts of adjusted bars")
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(security_dividends_service, "SecurityDividendsService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.security_dividends import (
            SecurityDividendsBuildResult,
            SecurityDividendsReport,
        )

        return SecurityDividendsBuildResult(
            status=status,  # type: ignore[arg-type]
            records="corporate_action_records_x",
            adjusted="bar_lookups_x",
            securities="securities_x",
            change=2.0,
            report=SecurityDividendsReport(securities=9198, rows=90000, another_security=413),
            **fields,
        )

    def test_registered_and_needs_both_versions_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_security_dividends
        assert (args.records, args.adjusted) == ("corporate_action_records_x", "bar_lookups_x")
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            [*self._BASE[:4], "--plan"],
            ["datasets", "build-security-dividends", "--adjusted", "bar_lookups_x", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_writes_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert (built[0]["records"], built[0]["adjusted"]) == (
            "corporate_action_records_x",
            "bar_lookups_x",
        )
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Security dividends of corporate_action_records_x" in captured.out
        assert '"status": "planned"' in captured.out and '"another_security": 413' in captured.out
        # How far the build is goes to the other stream: the result stays JSON alone.
        assert "read 500 of 9000" in captured.err and "read 500 of 9000" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="security_dividends_x", content_hash="ab" * 32
        )
        output = tmp_path / "dividends" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["base_path"] is None
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == (
            "created",
            "security_dividends_x",
        )
        assert written["content_hash"] == "ab" * 32 and written["report"]["rows"] == 90000
        assert '"dataset_version_id": "security_dividends_x"' in capsys.readouterr().out

    def test_rows_already_built_exit_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("up_to_date", dataset_version_id="security_dividends_x")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 0
        assert '"status": "up_to_date"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result(
            "refused", errors=["bar lookups bar_lookups_x hold bars as traded"]
        )
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert '"status": "refused"' in out
        assert "Security dividends not built: bar lookups bar_lookups_x hold bars as traded" in out

    def test_files_that_do_not_match_their_registration_exit_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("corporate action records x: the file does not match")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Security dividends not built: corporate action records x" in capsys.readouterr().out


class TestBuildSecurityAdjustedBarsCli:
    """``atp datasets build-security-adjusted-bars``: options, the result file, the exit
    codes."""

    _BASE = ["datasets", "build-security-adjusted-bars", "--dividends", "security_dividends_x"]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import (
            security_adjusted_bars_service,
        )

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("worked out 10 of 36 parts: 3988276 bars")
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(security_adjusted_bars_service, "SecurityAdjustedBarsService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.security_adjusted_bars import (
            SecurityAdjustedBarsBuildResult,
            SecurityAdjustedBarsReport,
        )

        return SecurityAdjustedBarsBuildResult(
            status=status,  # type: ignore[arg-type]
            dividends="security_dividends_x",
            securities="securities_x",
            adjusted="bar_lookups_x",
            report=SecurityAdjustedBarsReport(securities=9198, rows=14000000, false_steps=410),
            **fields,
        )

    def test_registered_and_needs_the_dividends_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_security_adjusted_bars
        assert args.dividends == "security_dividends_x"
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            ["datasets", "build-security-adjusted-bars", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_writes_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert built[0]["dividends"] == "security_dividends_x"
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "Security adjusted bars of security_dividends_x" in captured.out
        assert '"status": "planned"' in captured.out and '"false_steps": 410' in captured.out
        # How far the build is goes to the other stream: the result stays JSON alone.
        assert "worked out 10 of 36" in captured.err and "worked out 10 of 36" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", dataset_version_id="security_adjusted_bars_x", content_hash="ab" * 32
        )
        output = tmp_path / "pair" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["base_path"] is None
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["dataset_version_id"]) == (
            "created",
            "security_adjusted_bars_x",
        )
        assert written["content_hash"] == "ab" * 32 and written["report"]["rows"] == 14000000
        assert '"dataset_version_id": "security_adjusted_bars_x"' in capsys.readouterr().out

    def test_rows_already_built_exit_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("up_to_date", dataset_version_id="security_adjusted_bars_x")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 0
        assert '"status": "up_to_date"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result(
            "refused", errors=["dataset version security_dividends_x is not registered"]
        )
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert '"status": "refused"' in out
        assert "Security adjusted bars not built: dataset version security_dividends_x" in out

    def test_files_that_do_not_match_their_registration_exit_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("securities x: the files do not match their registration")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Security adjusted bars not built: securities x" in capsys.readouterr().out


class TestBuildBenchCli:
    """``atp datasets build-bench``: options, the result file, the exit codes."""

    _BASE = [
        "datasets",
        "build-bench",
        "--adjusted-bars",
        "security_adjusted_bars_x",
        "--ranks",
        "security_ranks_x",
        "--top",
        "1000",
    ]
    result: Any

    @pytest.fixture()
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """Replaces the service: records each call and returns ``self.result``."""
        from autonomous_trading_platform.application.services import bench_service

        calls: list[dict[str, Any]] = []
        test = self

        class _Service:
            def __init__(self, session: Any, *, base_path: Any = None) -> None:
                calls.append({"base_path": base_path})

            def build(self, **kwargs: Any) -> Any:
                calls[-1].update(kwargs)
                kwargs["progress"]("read part 3 of 36: 400000 bars")
                if isinstance(test.result, Exception):
                    raise test.result
                return test.result

        @contextmanager
        def _scope() -> Iterator[object]:
            yield object()

        monkeypatch.setattr(bench_service, "BenchService", _Service)
        monkeypatch.setattr(datasets_cmd, "session_scope", _scope)
        return calls

    def _result(self, status: str, **fields: Any) -> Any:
        from autonomous_trading_platform.contracts.runtime.bench import (
            BenchBuildResult,
            BenchReport,
        )

        return BenchBuildResult(
            status=status,  # type: ignore[arg-type]
            name="bench_top1000",
            adjusted_bars="security_adjusted_bars_x",
            ranks="security_ranks_x",
            report=BenchReport(members_ever=2283, bars=4600000),
            **fields,
        )

    def test_registered_and_needs_the_bars_the_ranks_the_top_and_one_mode(self) -> None:
        parser = build_parser()
        args = parser.parse_args([*self._BASE, "--plan"])
        assert args.func is datasets_cmd.handle_build_bench
        assert (args.adjusted_bars, args.ranks) == ("security_adjusted_bars_x", "security_ranks_x")
        assert args.top == 1000
        assert (args.plan, args.enforce, args.output, args.data_root) == (True, False, None, None)
        for incomplete in (
            self._BASE,
            [*self._BASE, "--plan", "--enforce"],
            [*self._BASE[:6], "--plan"],
            [*self._BASE[:4], *self._BASE[6:], "--plan"],
            [*self._BASE[:2], *self._BASE[4:], "--plan"],
            [*self._BASE[:7], "many", "--plan"],
        ):
            with pytest.raises(SystemExit):
                parser.parse_args(incomplete)

    def test_a_plan_writes_nothing_and_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        from autonomous_trading_platform.application.services.bench_service import bench_settings

        self.result = self._result("planned")
        args = build_parser().parse_args([*self._BASE, "--plan", "--data-root", "data"])
        assert args.func(args) == 0
        assert built[0]["base_path"] == Path("data") and built[0]["plan_only"] is True
        assert (built[0]["adjusted_bars"], built[0]["ranks"]) == (
            "security_adjusted_bars_x",
            "security_ranks_x",
        )
        # The top asked for, and every other number the rules' own.
        assert built[0]["settings"] == bench_settings(1000)
        assert built[0]["now_utc"].tzinfo is UTC and isinstance(built[0]["now_utc"], datetime)
        captured = capsys.readouterr()
        assert "A bench of the top 1000 of security_adjusted_bars_x" in captured.out
        assert '"status": "planned"' in captured.out and '"members_ever": 2283' in captured.out
        # How far the build is goes to the other stream: the result stays JSON alone.
        assert "read part 3 of 36" in captured.err and "read part 3 of 36" not in captured.out

    def test_a_build_writes_its_result_to_the_output_file(
        self, built: list[dict[str, Any]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import json

        self.result = self._result(
            "created", daily_history="daily_history_x", dividend_dates="dividend_dates_x"
        )
        output = tmp_path / "bench" / "result.json"
        args = build_parser().parse_args([*self._BASE, "--enforce", "--output", str(output)])
        assert args.func(args) == 0
        assert built[0]["plan_only"] is False and built[0]["base_path"] is None
        written = json.loads(output.read_text(encoding="utf-8"))
        assert (written["status"], written["daily_history"], written["dividend_dates"]) == (
            "created",
            "daily_history_x",
            "dividend_dates_x",
        )
        assert written["report"]["bars"] == 4600000
        assert '"daily_history": "daily_history_x"' in capsys.readouterr().out

    def test_a_bench_already_built_exits_zero(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("up_to_date", daily_history="daily_history_x")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 0
        assert '"status": "up_to_date"' in capsys.readouterr().out

    def test_a_refusal_exits_one_and_says_why(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = self._result("refused", errors=["security ranks x are of other securities"])
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        out = capsys.readouterr().out
        assert '"status": "refused"' in out
        assert "Bench not built: security ranks x are of other securities" in out

    def test_a_build_that_stops_on_what_it_read_or_wrote_exits_one(
        self, built: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.result = ValueError("security ranks x: the file does not hold the ranks")
        args = build_parser().parse_args([*self._BASE, "--enforce"])
        assert args.func(args) == 1
        assert "Bench not built: security ranks x: the file" in capsys.readouterr().out
