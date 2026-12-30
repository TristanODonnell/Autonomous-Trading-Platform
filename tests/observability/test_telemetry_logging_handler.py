"""observability/telemetry.py must import on OpenTelemetry 1.41 (the boxes) and 1.46+.

1.46.0 removed ``LoggingHandler`` from ``opentelemetry.sdk._logs`` and moved it
to the separate ``opentelemetry-instrumentation-logging`` package. With a
module-level import of the old name, 49 test files could not be imported on a
fresh install (2026-12-04), which is why pyproject caps OpenTelemetry below 1.46.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import opentelemetry.sdk._logs as sdk_logs
import pytest

from autonomous_trading_platform.observability import telemetry

TELEMETRY_SOURCE = Path(telemetry.__file__)
NEW_HOME = "opentelemetry.instrumentation.logging.handler"


def _hide_the_sdk_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    """What 1.46 did: the name is gone from opentelemetry.sdk._logs."""
    monkeypatch.delattr(sdk_logs, "LoggingHandler")


def _hide_the_instrumentation_package(monkeypatch: pytest.MonkeyPatch) -> None:
    # None in sys.modules makes the import raise ImportError, installed or not.
    for name in (
        "opentelemetry.instrumentation",
        "opentelemetry.instrumentation.logging",
        NEW_HOME,
    ):
        monkeypatch.setitem(sys.modules, name, None)


def _provide_the_instrumentation_package(monkeypatch: pytest.MonkeyPatch) -> type[logging.Handler]:
    class InstrumentationLoggingHandler(logging.Handler):
        def __init__(self, level: int = logging.NOTSET, logger_provider: object = None) -> None:
            super().__init__(level=level)
            self.logger_provider = logger_provider

    parent = ModuleType("opentelemetry.instrumentation")
    package = ModuleType("opentelemetry.instrumentation.logging")
    module = ModuleType(NEW_HOME)
    module.LoggingHandler = InstrumentationLoggingHandler  # type: ignore[attr-defined]
    parent.__path__ = []  # type: ignore[attr-defined]
    package.__path__ = []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "opentelemetry.instrumentation", parent)
    monkeypatch.setitem(sys.modules, "opentelemetry.instrumentation.logging", package)
    monkeypatch.setitem(sys.modules, NEW_HOME, module)
    return InstrumentationLoggingHandler


def _import_a_fresh_copy() -> ModuleType:
    """Run telemetry.py's module-level imports again without touching the real module."""
    spec = importlib.util.spec_from_file_location("telemetry_fresh_copy", TELEMETRY_SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_installed_version_resolves_the_sdk_handler() -> None:
    assert telemetry.resolve_logging_handler() is sdk_logs.LoggingHandler
    assert telemetry.LoggingHandler is sdk_logs.LoggingHandler


def test_module_imports_when_the_sdk_no_longer_has_the_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The failure of 2026-12-04: ImportError at import time, on every file that imports it."""
    _hide_the_sdk_handler(monkeypatch)
    _hide_the_instrumentation_package(monkeypatch)

    module = _import_a_fresh_copy()

    assert module.LoggingHandler is None
    assert callable(module.setup_telemetry)


def test_handler_is_taken_from_the_instrumentation_package_on_1_46(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _hide_the_sdk_handler(monkeypatch)
    new_handler = _provide_the_instrumentation_package(monkeypatch)

    assert telemetry.resolve_logging_handler() is new_handler
    assert _import_a_fresh_copy().LoggingHandler is new_handler


def test_log_export_attaches_one_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    new_handler = _provide_the_instrumentation_package(monkeypatch)
    target = logging.Logger("attach-check")
    provider = object()

    assert telemetry.attach_log_export(provider, new_handler, target=target) is True
    assert telemetry.attach_log_export(provider, new_handler, target=target) is True

    assert [type(handler) for handler in target.handlers] == [new_handler]
    assert target.handlers[0].level == logging.INFO
    attached: Any = target.handlers[0]
    assert attached.logger_provider is provider


def test_missing_handler_is_reported_not_raised(caplog: pytest.LogCaptureFixture) -> None:
    """No handler means no logs in Loki: say so loudly, but do not stop the process."""
    target = logging.Logger("attach-check")

    with caplog.at_level(logging.WARNING, logger=telemetry.__name__):
        attached = telemetry.attach_log_export(object(), None, target=target)

    assert attached is False
    assert target.handlers == []
    assert any("opentelemetry-instrumentation-logging" in r.getMessage() for r in caplog.records)
