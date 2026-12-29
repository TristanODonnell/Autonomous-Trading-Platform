import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session


def copy_column_values(*, source: Any, target: Any) -> None:
    """Copy every mapped column of ``source`` onto ``target`` (same ORM class).

    Walks the mapper's column attributes and copies by attribute key. Do not walk
    ``Model.__table__.columns`` and copy by ``column.name``: that is the database
    name, and where the two differ (``fills.metadata`` and ``order_intents.metadata``
    are mapped as ``meta``, because ``metadata`` is reserved on declarative classes)
    the column is skipped without an error.
    """
    for attr in inspect(type(target)).column_attrs:
        setattr(target, attr.key, getattr(source, attr.key))


_write_stamp_lock = threading.Lock()
_last_write_stamp: datetime | None = None


def next_write_stamp() -> datetime:
    """The time of a write, for ``recorded_at`` columns that order rows by write.

    Wall-clock UTC, except that within this process it never repeats and never goes
    back: two writes in the same microsecond (or across a clock step) still order as
    they were made. The account ledger reads "the row written last" on every fill, so
    a tie there forks the cash book.
    """
    global _last_write_stamp
    with _write_stamp_lock:
        stamp = datetime.now(UTC)
        if _last_write_stamp is not None and stamp <= _last_write_stamp:
            stamp = _last_write_stamp + timedelta(microseconds=1)
        _last_write_stamp = stamp
        return stamp


class BaseRepository:
    """
    Base class for repository objects.

    Provides shared access to the SQLAlchemy session used for
    database operations.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
