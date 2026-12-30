"""A history generated once per test run by the platform's real trading cycle.

Generation drives ``run_trading_cycle`` against the simulated broker (see
``tests/utilities/ledger_replay_harness.py``) into a SQLite file; each test works
on its own copy of that file, so a scenario can rewrite the recorded data freely.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.ledger_replay.activity import (
    activity_lines,
    read_activity_lines,
)
from autonomous_trading_platform.application.services.ledger_replay.service import (
    LedgerReplayService,
    ReplayConfig,
    cutoff_instant,
)
from autonomous_trading_platform.contracts.accounting.ledger_replay import LedgerReplayReport
from autonomous_trading_platform.storage.sor.models import Base
from autonomous_trading_platform.storage.sor.repositories.core.ledger_replay_repository import (
    LedgerReplayRepository,
)
from tests.utilities.ledger_replay_harness import (
    SESSION_DAYS,
    GeneratedHistory,
    RecordedHistory,
    generate_history,
)

# Three sessions of 40 five-minute ticks; a hand resync after the second close.
TEST_SESSIONS = SESSION_DAYS[:3]
TEST_TICKS_PER_SESSION = 40
RESYNC_NIGHT = SESSION_DAYS[1]
LAST_DAY = TEST_SESSIONS[-1]


@dataclass(frozen=True)
class GeneratedDatabase:
    path: Path
    history: GeneratedHistory


@pytest.fixture(scope="session")
def generated_database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[GeneratedDatabase]:
    root = tmp_path_factory.mktemp("ledger_replay_history")
    path = root / "history.sqlite"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session = Session(bind=engine, autoflush=False)
    patcher = pytest.MonkeyPatch()
    patcher.chdir(root)
    try:
        history = generate_history(
            session,
            patcher,
            data_root=root / "data",
            session_days=TEST_SESSIONS,
            resync_after=(RESYNC_NIGHT,),
            ticks_per_session=TEST_TICKS_PER_SESSION,
        )
    finally:
        patcher.undo()
        session.close()
        engine.dispose()
    yield GeneratedDatabase(path=path, history=history)


@pytest.fixture()
def recorded(generated_database: GeneratedDatabase, tmp_path: Path) -> Iterator[RecordedHistory]:
    """This test's own copy of the generated database, open for rewriting."""
    copy = tmp_path / "scenario.sqlite"
    shutil.copy(generated_database.path, copy)
    engine = create_engine(f"sqlite:///{copy}", connect_args={"check_same_thread": False})
    session = Session(bind=engine, autoflush=False)
    try:
        yield RecordedHistory(session, generated_database.history)
    finally:
        session.close()
        engine.dispose()


def run_replay(
    history: RecordedHistory,
    *,
    cutoff: date = LAST_DAY,
    activities: list[dict[str, Any]] | None = None,
    **config: Any,
) -> LedgerReplayReport:
    before = cutoff_instant(cutoff)
    history.session.expire_all()
    recorded_ledger = LedgerReplayRepository(history.session).load(before=before)
    read = read_activity_lines(
        activity_lines(history.activities if activities is None else activities), before=before
    )
    return LedgerReplayService(ReplayConfig(cutoff=cutoff, **config)).replay(
        recorded_ledger,
        read.activities,
        activities_after_cutoff_ignored=read.after_cutoff_ignored,
    )


@pytest.fixture()
def replay() -> Callable[..., LedgerReplayReport]:
    return run_replay
