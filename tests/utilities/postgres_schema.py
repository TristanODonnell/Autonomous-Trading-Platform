"""A throwaway schema on a real Postgres, for tests that need what SQLite cannot show:
advisory locks, READ COMMITTED visibility between two connections, native enums.

The server is the one named by ``RATP_INTEGRATION_DATABASE_URL`` (default: the compose
Postgres CI starts, ``localhost:5433/ratp``). Nothing outside the schema this module
creates is read or written, and the schema is dropped afterwards, so the database needs
no migrations and may be one that is otherwise in use.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from autonomous_trading_platform.storage.sor.models.base import Base

DEFAULT_INTEGRATION_DATABASE_URL = "postgresql+psycopg://ratp:ratp_password@localhost:5433/ratp"


def integration_database_url() -> str:
    return os.environ.get("RATP_INTEGRATION_DATABASE_URL", DEFAULT_INTEGRATION_DATABASE_URL)


@contextmanager
def throwaway_postgres_schema() -> Iterator[tuple[Engine, sessionmaker[Session]]]:
    """Yield an engine and a session factory bound to a fresh schema holding every ORM
    table. Each session from the factory is its own connection, so two of them are two
    database sessions in the sense advisory locks and READ COMMITTED care about."""
    schema = f"it_{uuid.uuid4().hex[:16]}"
    admin = create_engine(integration_database_url())
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(
        integration_database_url(),
        # lock_timeout: a test that would wait on another session's lock fails after
        # ten seconds instead of hanging the run.
        connect_args={"options": f"-csearch_path={schema} -clock_timeout=10000"},
    )
    try:
        Base.metadata.create_all(bind=engine)
        yield engine, sessionmaker(bind=engine, autoflush=False, autocommit=False)
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
