"""Keep the test suite off the network.

A test that is not marked ``external`` must not open a socket to a non-local host. Two things
make that a rule worth enforcing rather than a convention:

- the broker client talks to ``paper-api.alpaca.markets``; an unmarked test that reaches it
  places or reads real paper orders whenever real keys happen to be in the environment;
- a test that depends on the network passes or fails with the network, not with the code.

``NetworkGuard`` patches the Python socket layer for the duration of one test. A blocked call
raises ``UnexpectedNetworkAccessError`` and is also recorded, so that a test whose code under test
swallows the exception (a broad ``except Exception`` around a broker call) still fails at
teardown.

Limits, stated so nobody reads more into the guard than it does: it sees Python-level sockets
(``requests``, ``httpx``, ``urllib``, ``alpaca-py``, ``boto3``, ``asyncio``). It does not see
sockets opened in C (libpq behind psycopg, gRPC behind the OTLP exporter), it does not follow a
test into a subprocess it starts, and it does not cover code that runs at import time or before
the first function-scoped fixture.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

# Dummy broker credentials for the suite. They satisfy config/broker_config_validator.py and
# are obviously not real; tests/external/alpaca treats them as "no credentials".
DUMMY_PAPER_BROKER_API_KEY = "test-paper-key-not-real"
DUMMY_PAPER_BROKER_API_SECRET = "test-paper-secret-not-real"

# Extra hosts a developer may allow (comma separated), e.g. a Postgres reached by name.
ALLOWED_HOSTS_ENV_VAR = "TEST_NETWORK_ALLOWED_HOSTS"

_PROXY_ENV_VARS = (
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
_LOCAL_NAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", ""})


class UnexpectedNetworkAccessError(RuntimeError):
    """A test that is not marked ``external`` tried to reach a non-local host."""


def _proxy_endpoints() -> frozenset[tuple[str, int]]:
    """Proxies named in the environment: a connection to one is egress even on loopback."""
    endpoints: set[tuple[str, int]] = set()
    for name in _PROXY_ENV_VARS:
        value = os.environ.get(name)
        if not value:
            continue
        parts = urlsplit(value if "://" in value else f"http://{value}")
        if parts.hostname and parts.port:
            endpoints.add((parts.hostname.lower(), parts.port))
    return frozenset(endpoints)


def _allowed_hosts() -> frozenset[str]:
    raw = os.environ.get(ALLOWED_HOSTS_ENV_VAR, "")
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def _is_loopback_literal(host: str) -> bool | None:
    """True/False for an IP literal, None when ``host`` is a name."""
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return None
    return address.is_loopback or address.is_unspecified


def _calling_code() -> str | None:
    """The innermost frame of this repository's code on the stack: who made the call."""
    for frame in reversed(traceback.extract_stack()):
        path = frame.filename.replace(os.sep, "/")
        if path.endswith("tests/utilities/network_guard.py"):
            continue
        for marker in ("/src/autonomous_trading_platform/", "/tests/", "/scripts/"):
            if marker in path:
                relative = marker.strip("/") + "/" + path.split(marker, 1)[1]
                return f"{relative}:{frame.lineno} in {frame.name}"
    return None


class NetworkGuard:
    """Blocks and records socket use that leaves the machine."""

    def __init__(self) -> None:
        self.violations: list[str] = []
        self._proxies = _proxy_endpoints()
        self._allowed = _allowed_hosts()
        try:
            self._own_name = socket.gethostname().lower()
        except OSError:  # pragma: no cover - no hostname is not our problem
            self._own_name = ""

    # -- classification ---------------------------------------------------------------------

    def _host_is_local(self, host: str) -> bool:
        host = host.lower()
        if host in self._allowed:
            return True
        literal = _is_loopback_literal(host)
        if literal is not None:
            return literal
        return host in _LOCAL_NAMES or host == self._own_name

    def connect_is_allowed(self, family: int, address: Any) -> bool:
        if family not in (socket.AF_INET, socket.AF_INET6):
            return True  # unix sockets, socketpair: never leave the machine
        if not isinstance(address, tuple) or len(address) < 2:
            return True
        host, port = address[0], address[1]
        if isinstance(host, bytes):
            host = host.decode("ascii", "replace")
        if not isinstance(host, str):
            return True
        if isinstance(port, int) and (host.lower(), port) in self._proxies:
            return False
        return self._host_is_local(host)

    def lookup_is_allowed(self, host: Any) -> bool:
        if host is None:
            return True
        if isinstance(host, bytes):
            host = host.decode("ascii", "replace")
        if not isinstance(host, str):
            return True
        if _is_loopback_literal(host) is not None:
            return True  # resolving an IP literal sends nothing; connect() decides
        return self._host_is_local(host)

    # -- reporting --------------------------------------------------------------------------

    def block(self, what: str) -> UnexpectedNetworkAccessError:
        origin = _calling_code()
        if origin:
            what = f"{what} (from {origin})"
        self.violations.append(what)
        return UnexpectedNetworkAccessError(
            f"{what}: this test is not marked `external` and must not use the network. "
            "Stub the client, or mark the test `@pytest.mark.external`."
        )

    def failure_message(self) -> str | None:
        if not self.violations:
            return None
        listed = "; ".join(dict.fromkeys(self.violations))
        return (
            f"network access from a test not marked `external`: {listed}. "
            "The call was blocked, but the code under test swallowed the error. "
            "Stub the client, or mark the test `@pytest.mark.external`."
        )

    # -- patching ---------------------------------------------------------------------------

    @contextmanager
    def active(self) -> Iterator[NetworkGuard]:
        real_connect = socket.socket.connect
        real_connect_ex = socket.socket.connect_ex
        real_getaddrinfo = socket.getaddrinfo
        guard = self

        def guarded_connect(sock: socket.socket, address: Any) -> Any:
            if not guard.connect_is_allowed(sock.family, address):
                raise guard.block(f"connect to {address!r}")
            return real_connect(sock, address)

        def guarded_connect_ex(sock: socket.socket, address: Any) -> Any:
            if not guard.connect_is_allowed(sock.family, address):
                raise guard.block(f"connect to {address!r}")
            return real_connect_ex(sock, address)

        def guarded_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
            if not guard.lookup_is_allowed(host):
                raise guard.block(f"DNS lookup of {host!r}")
            return real_getaddrinfo(host, *args, **kwargs)

        socket.socket.connect = guarded_connect  # type: ignore[method-assign, assignment]
        socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign, assignment]
        socket.getaddrinfo = guarded_getaddrinfo
        try:
            yield self
        finally:
            socket.socket.connect = real_connect  # type: ignore[method-assign]
            socket.socket.connect_ex = real_connect_ex  # type: ignore[method-assign]
            socket.getaddrinfo = real_getaddrinfo
