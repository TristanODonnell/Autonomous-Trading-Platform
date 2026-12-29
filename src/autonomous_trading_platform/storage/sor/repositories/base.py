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


class BaseRepository:
    """
    Base class for repository objects.

    Provides shared access to the SQLAlchemy session used for
    database operations.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
