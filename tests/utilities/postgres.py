"""A real Postgres for the tests that cannot be honest on SQLite.

Advisory locks, migrations and the migrated schema only exist on Postgres. The tests that need
them are marked ``integration`` and find the server here.

Where the URL comes from, first match wins:

1. ``TEST_POSTGRES_URL``;
2. ``DATABASE_URL``, when it names a Postgres database (this is what CI sets).

With neither, the tests skip on a developer's machine. In CI (``CI`` set, as GitHub Actions
does) a missing or unreachable Postgres is a failure, not a skip: a test that silently did not
run is how a check stops protecting anything.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import OperationalError

TEST_POSTGRES_URL_ENV_VAR = "TEST_POSTGRES_URL"


def _is_postgres_url(value: str | None) -> bool:
    return bool(value) and str(value).startswith(("postgresql://", "postgresql+"))


def configured_postgres_url() -> str | None:
    for name in (TEST_POSTGRES_URL_ENV_VAR, "DATABASE_URL"):
        value = os.environ.get(name)
        if _is_postgres_url(value):
            return value
    return None


def postgres_unavailable(reason: str) -> None:
    """Skip on a developer's machine, fail in CI."""
    if os.environ.get("CI"):
        pytest.fail(f"Postgres is required in CI: {reason}", pytrace=False)
    pytest.skip(reason)


def require_postgres_url() -> str:
    """The Postgres URL for integration tests; skips (fails in CI) when there is none."""
    url = configured_postgres_url()
    if url is None:
        postgres_unavailable(
            f"set {TEST_POSTGRES_URL_ENV_VAR} or a PostgreSQL DATABASE_URL to run this test"
        )
        raise AssertionError("unreachable")
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError as exc:
        postgres_unavailable(
            f"Postgres at {make_url(url).render_as_string(hide_password=True)}: {exc}"
        )
        raise AssertionError("unreachable") from exc
    finally:
        engine.dispose()
    return url


@contextmanager
def scratch_database(prefix: str) -> Iterator[str]:
    """Create an empty database beside the configured one, yield its URL, drop it afterwards.

    For tests that change the schema (a migration downgrade): they must never run against a
    database that holds anything.
    """
    base_url: URL = make_url(require_postgres_url())
    name = f"{prefix}_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        try:
            yield base_url.set(database=name).render_as_string(hide_password=False)
        finally:
            with admin.connect() as connection:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        admin.dispose()
