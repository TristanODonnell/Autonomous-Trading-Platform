"""Read what a bench brings beside its bars: its manifest, checked against its
registration (the wider bench, step 2d).

A bench's bars are a daily history and are read as one (``daily_history_loader.py``).
What the 500 takes from a member file and two lists made by hand, a bench brings in
its manifest: who is a member and when, the ends written off, the days left out. A
test asks here whether the history it was handed is a bench's, and takes the three
from it when it is.

**Which names are an index's** (``index_names``; the wider bench, piece 4). A test of an
idea already run on the 500 reads a bench without the 500's names. The manifest does
not say which they are: they are read from the securities the bench was cut from and
the index's member file, by two rules that each find what the other misses. Held on
the top 3,000 against the bars the 500's tests read (2026-12-11): the two together left
out every one of the 693 names those tests read, and nine more.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.daily_history_loader import DailyHistory
from autonomous_trading_platform.application.services.securities_loader import (
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.runtime.bench import BENCH_SOURCE, BenchManifest
from autonomous_trading_platform.contracts.runtime.securities import Security
from autonomous_trading_platform.research.signal_screen.history import LeftOut
from autonomous_trading_platform.storage.parquet.repositories.parquet_daily_history_repository import (
    ParquetDailyHistoryRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    IndexConstituents,
    load_sp500_constituents,
)

# A ticker's stays in an index: the first day, and the day it left (None: still in).
Stays = Mapping[str, Sequence[tuple[date, date | None]]]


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


def index_names(
    manifest: BenchManifest, securities: Iterable[Security], stays: Stays
) -> frozenset[str]:
    """The names of a bench that are an index's.

    A name is the index's when either holds:

    - its security is one the index's member days own, by the securities' own word
      (``Security.in_index``). That is read off the bars, so it finds a company that has
      changed its ticker since;
    - one of the lookups its bars come from carries an index ticker's letters over days
      that overlap a stay of that ticker in the index. The index asks each ticker once,
      so of two members that used the same letters one after the other the first rule
      finds the later one only; this finds the earlier.

    Both err towards calling a name the index's: the second also takes a company that
    took a member's letters while the member's stay was still running.

    Raises ValueError when a member's security is not among ``securities``."""
    by_id = {security.security_id: security for security in securities}
    found: set[str] = set()
    for member in manifest.members:
        security = by_id.get(member.security_id)
        if security is None:
            raise ValueError(
                f"member {member.name} is security {member.security_id}, which the "
                "securities do not hold"
            )
        if security.in_index or any(
            piece.first_session < (left or date.max) and piece.last_session >= first
            for piece in security.pieces
            for first, left in stays.get(piece.symbol, ())
        ):
            found.add(member.name)
    return frozenset(found)


def load_index_names(
    session: Session,
    bench: Bench,
    *,
    constituents: IndexConstituents | None = None,
    base_path: str | Path | None = None,
) -> frozenset[str]:
    """``index_names`` of a loaded bench: from the securities its manifest names and the
    index's member file (``constituents``; the S&P 500's unless given).

    Raises BenchLoadError when those securities cannot be read, are not the ones the
    bench was cut from, were made for another index than the member file's, or do not
    hold a member's security."""
    manifest = bench.manifest
    try:
        securities = load_securities(session, manifest.securities, base_path=base_path)
    except SecuritiesLoadError as exc:
        raise BenchLoadError(f"bench {manifest.name}: {exc}") from exc
    if securities.content_hash != manifest.securities_content_hash:
        raise BenchLoadError(
            f"bench {manifest.name} was cut from securities {manifest.securities} "
            f"({manifest.securities_content_hash[:12]}); they are now "
            f"{securities.content_hash[:12]}"
        )
    members = constituents or load_sp500_constituents()
    if members.index_name != securities.manifest.index_name:
        raise BenchLoadError(
            f"securities {manifest.securities} were made for the index "
            f"{securities.manifest.index_name!r}, and the member file here is of "
            f"{members.index_name!r}"
        )
    stays = {
        symbol: [(spell.start, spell.end) for spell in spells]
        for symbol, spells in members.spells_between(manifest.first_day, manifest.last_day).items()
    }
    try:
        return index_names(manifest, securities.manifest.securities, stays)
    except ValueError as exc:
        raise BenchLoadError(f"bench {manifest.name}: {exc}") from exc
