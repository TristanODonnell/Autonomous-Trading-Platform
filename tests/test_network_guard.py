"""The suite-wide network guard (tests/conftest.py::network_guard)."""

from __future__ import annotations

import os
import socket
from contextlib import suppress

import pytest
import requests

from tests.utilities.network_guard import (
    DUMMY_PAPER_BROKER_API_KEY,
    NetworkGuard,
    UnexpectedNetworkAccessError,
)

# TEST-NET-1 (RFC 5737): never routed, so even an unguarded connect would reach nobody.
_NON_LOCAL_ADDRESS = ("192.0.2.1", 9)


def test_connect_to_a_non_local_address_is_blocked(network_guard: NetworkGuard) -> None:
    with pytest.raises(UnexpectedNetworkAccessError, match="192.0.2.1"):
        socket.create_connection(_NON_LOCAL_ADDRESS, timeout=0.2)

    # The violation names the address and the line of this repository's code that called.
    (violation,) = network_guard.violations
    assert violation.startswith("connect to ('192.0.2.1', 9) (from tests/test_network_guard.py:")
    network_guard.violations.clear()  # deliberate: this test is about the block itself


def test_connect_ex_to_a_non_local_address_is_blocked(network_guard: NetworkGuard) -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock,
        pytest.raises(UnexpectedNetworkAccessError),
    ):
        sock.connect_ex(_NON_LOCAL_ADDRESS)
    network_guard.violations.clear()


def test_dns_lookup_of_a_non_local_name_is_blocked(network_guard: NetworkGuard) -> None:
    with pytest.raises(UnexpectedNetworkAccessError, match="paper-api.alpaca.markets"):
        socket.getaddrinfo("paper-api.alpaca.markets", 443)
    network_guard.violations.clear()


def test_an_http_call_to_the_paper_broker_is_blocked(network_guard: NetworkGuard) -> None:
    # The error is not a requests exception, so `except requests.RequestException` in the
    # code under test does not hide it.
    with pytest.raises(UnexpectedNetworkAccessError):
        requests.get("https://paper-api.alpaca.markets/v2/account", timeout=0.2)
    assert network_guard.violations
    network_guard.violations.clear()


def test_loopback_connections_still_work(network_guard: NetworkGuard) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=2):
            pass
    assert socket.getaddrinfo("localhost", 80)
    assert network_guard.violations == []


def test_a_proxy_on_loopback_counts_as_egress(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:36033")
    guard = NetworkGuard()

    assert guard.connect_is_allowed(socket.AF_INET, ("127.0.0.1", 36033)) is False
    assert guard.connect_is_allowed(socket.AF_INET, ("127.0.0.1", 5433)) is True


def test_unix_sockets_and_allow_listed_hosts_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_NETWORK_ALLOWED_HOSTS", "postgres, 10.0.0.5")
    guard = NetworkGuard()

    assert guard.connect_is_allowed(socket.AF_UNIX, "/tmp/some.sock") is True
    assert guard.connect_is_allowed(socket.AF_INET, ("postgres", 5432)) is True
    assert guard.connect_is_allowed(socket.AF_INET, ("10.0.0.5", 5432)) is True
    assert guard.connect_is_allowed(socket.AF_INET, ("10.0.0.6", 5432)) is False
    assert guard.lookup_is_allowed("postgres") is True
    assert guard.lookup_is_allowed("data.alpaca.markets") is False


def test_a_swallowed_violation_is_still_reported() -> None:
    guard = NetworkGuard()
    # What a broad handler in the code under test does with the guard's error.
    with guard.active(), suppress(Exception):
        socket.create_connection(_NON_LOCAL_ADDRESS, timeout=0.2)

    message = guard.failure_message()
    assert message is not None
    assert "192.0.2.1" in message
    assert "swallowed" in message


def test_the_guard_restores_the_socket_module() -> None:
    before = (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo)
    with NetworkGuard().active():
        assert socket.socket.connect is not before[0]
    assert (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo) == before


@pytest.mark.external
def test_external_tests_are_not_guarded(network_guard: NetworkGuard | None) -> None:
    # Marked external only to check the opt-out; it makes no network call.
    assert network_guard is None


def test_the_suite_has_dummy_broker_credentials_by_default() -> None:
    # tests/conftest.py sets them before any app import; a real value from the shell would
    # win, which is how the external Alpaca smoke tests get theirs.
    assert os.environ.get("PAPER_BROKER_API_KEY")
    assert os.environ.get("PAPER_BROKER_API_SECRET")
    assert DUMMY_PAPER_BROKER_API_KEY == "test-paper-key-not-real"
