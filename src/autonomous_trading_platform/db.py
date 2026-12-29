from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from autonomous_trading_platform.config.settings import Settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is not None:
        return _engine

    settings = Settings()
    if settings.database_url.startswith("sqlite"):
        _engine = create_engine(
            settings.database_url,
            connect_args={"check_same_thread": False},
        )
        from sqlalchemy import JSON, String, Text  # noqa: PLC0415
        from sqlalchemy.dialects import sqlite as _sqlite  # noqa: PLC0415

        from autonomous_trading_platform.storage.sor.models import Base  # noqa: PLC0415

        _sqlite.base.SQLiteTypeCompiler.visit_JSONB = (  # type: ignore[attr-defined]
            lambda self, type_, **kw: self.visit_JSON(JSON(), **kw)
        )
        _sqlite.base.SQLiteTypeCompiler.visit_ARRAY = (  # type: ignore[attr-defined]
            lambda self, type_, **kw: self.visit_TEXT(Text(), **kw)
        )
        _sqlite.base.SQLiteTypeCompiler.visit_UUID = (  # type: ignore[attr-defined]
            lambda self, type_, **kw: self.visit_VARCHAR(String(36), **kw)
        )
        Base.metadata.create_all(bind=_engine)
    else:
        _engine = create_engine(
            settings.database_url,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            pool_recycle=1800,
        )
    return _engine


def _get_session_factory() -> sessionmaker[Session]:
    """The process-wide sessionmaker, built once per engine.

    It is rebuilt only if the cached engine has been replaced (tests reset ``_engine``).
    """
    global _session_factory
    engine = get_engine()
    if _session_factory is None or _session_factory.kw.get("bind") is not engine:
        _session_factory = sessionmaker(
            bind=engine,
            autoflush=False,
            autocommit=False,
        )
    return _session_factory


def get_session() -> Session:
    """Open a new session. The caller owns it and must close it.

    This is a plain factory for jobs, the CLI and services that take a
    ``session_factory``. Do not use it as a FastAPI dependency: FastAPI can only close
    what a dependency yields. Routes use ``Depends(get_request_session)``.
    """
    return _get_session_factory()()


def get_request_session() -> Generator[Session, None, None]:
    """FastAPI dependency: one session per request, closed when the request is done.

    Closing rolls back anything the handler did not commit and returns the connection
    to the pool; without it the connection stays checked out ("idle in transaction")
    until the garbage collector finds the session.
    """
    session = get_session()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def rollback_only_session() -> Generator[Session, None, None]:
    """A session whose work never reaches the database, for dry runs of code that
    commits as it goes.

    The session runs inside one outer transaction that is always rolled back; a commit
    on the session only releases a savepoint inside it. Rows the code changes stay
    locked until the block exits, so keep the block short on a box that is trading.
    """
    connection = get_engine().connect()
    outer = connection.begin()
    session = Session(
        bind=connection,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
