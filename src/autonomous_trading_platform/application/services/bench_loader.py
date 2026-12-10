"""Read what a bench brings beside its bars: its manifest, checked against its
registration (the wider bench, step 2d).

A bench's bars are a daily history and are read as one (``daily_history_loader.py``).
What the 500 takes from a member file and two lists made by hand, a bench brings in
its manifest: who is a member and when, the ends written off, the days left out. A
test asks here whether the history it was handed is a bench's, and takes the three
from it when it is.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.daily_history_loader import DailyHistory
from autonomous_trading_platform.contracts.runtime.bench import BENCH_SOURCE, BenchManifest
from autonomous_trading_platform.research.signal_screen.history import LeftOut
from autonomous_trading_platform.storage.parquet.repositories.parquet_daily_history_repository import (
    ParquetDailyHistoryRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class BenchLoadError(RuntimeError):
    """The history is registered as a bench's and its manifest cannot be used; nothing
    is returned."""


@dataclass(frozen=True)
class Bench:
    """What a test reads beside a bench's bars, in the shapes it reads the 500's in."""

    manifest: BenchManifest
    # Each name's member spells: (the rank day it came in, the rank day it left or None).
    spells: dict[str, list[tuple[date, date | None]]]
    # The ends written off: each name and the day of its last bar with trades.
    failures: dict[str, date]
    # The days a name is not counted for.
    left_out: tuple[LeftOut, ...]


def why_left_out(manifest: BenchManifest) -> str:
    settings = manifest.settings
    return (
        f"by the bench's rule: the adjusted close moves {settings.move:.0%} or more on the "
        f"day and stands {settings.apart:.0%} or more from the move of the close as traded"
    )


def bench_of(manifest: BenchManifest) -> Bench:
    """The manifest as a test reads it. Raises ValueError when it names a security
    twice, or writes off or leaves out a name that is not a member's."""
    names = [member.name for member in manifest.members]
    if len(set(names)) != len(names):
        raise ValueError("the manifest gives two members one name")
    known = set(names)
    strangers = sorted(
        {end.name for end in manifest.written_off if end.name not in known}
        | {out.name for out in manifest.left_out if out.name not in known}
    )
    if strangers:
        raise ValueError(
            f"the manifest writes off or leaves out {len(strangers)} name(s) that are no "
            f"member's: {', '.join(strangers[:5])}"
        )
    why = why_left_out(manifest)
    return Bench(
        manifest=manifest,
        spells={member.name: list(member.spells) for member in manifest.members},
        failures={end.name: end.last_bar for end in manifest.written_off},
        left_out=tuple(
            LeftOut(symbol=out.name, first=out.day, last=out.day, why=why)
            for out in manifest.left_out
        ),
    )


def load_bench(
    session: Session, history: DailyHistory, *, base_path: str | Path | None = None
) -> Bench | None:
    """What the bench that ``history`` is the bars of brings beside them; ``None`` when
    the history is not a bench's (the 500's is not).

    Raises BenchLoadError when the history is registered as a bench's and its manifest
    is not on disk, is not the one it was registered with, cannot be read, or is of
    another bench or another window than the history.
    """
    version = history.dataset_version_id
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version)
    if row is None:
        raise BenchLoadError(f"dataset version {version} is not registered in this database")
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    registered = metadata.get("manifest_sha256")
    if row.source != BENCH_SOURCE and registered is None:
        return None
    if row.source != BENCH_SOURCE or not isinstance(registered, str):
        raise BenchLoadError(
            f"daily history {version} is registered by {row.source!r} with a bench's "
            "manifest, or as a bench's without one"
        )
    try:
        text = ParquetDailyHistoryRepository(base_path=base_path).read_manifest(version)
    except FileNotFoundError as exc:
        raise BenchLoadError(str(exc)) from exc
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != registered:
        raise BenchLoadError(
            f"bench history {version}: the manifest on disk is not the one it was registered with"
        )
    try:
        manifest = BenchManifest.model_validate_json(text)
    except ValidationError as exc:
        raise BenchLoadError(
            f"bench history {version}: its manifest cannot be read ({exc.error_count()} error(s))"
        ) from exc
    if manifest.name != history.index_name:
        raise BenchLoadError(
            f"bench history {version} is registered as {history.index_name!r}; its manifest "
            f"is of {manifest.name!r}"
        )
    if (manifest.first_day, manifest.last_day) != (history.first_day, history.last_day):
        raise BenchLoadError(
            f"bench history {version} is registered from {history.first_day} to "
            f"{history.last_day}; its manifest is of {manifest.first_day} to {manifest.last_day}"
        )
    try:
        return bench_of(manifest)
    except ValueError as exc:
        raise BenchLoadError(f"bench history {version}: {exc}") from exc
