"""Build a long history of daily bars for every index member, as one versioned dataset.

The stage 2 signal screen reads years of daily bars for every ticker that was an S&P 500
member at some time in the window, the ones that later left included (research plan,
"Signal screen, stage 2"; decided with the user on 2026-11-27). No stored dataset holds
that: the trading box ingests 5-minute bars of the 20 or so names it trades. This build
asks the provider for them once and registers what came back, so a screen names the
bars it ran on by version id.

How the bars are asked for:

- **The names** are the tickers with at least one member day in the window, from the
  point-in-time membership file the universe generator uses.
- **Each ticker is looked up on its last day as a member in the window** (the provider's
  ``asof``). A ticker can belong to one company then and another now: asked for plainly,
  the provider returns both under one symbol (FB is Meta until 2022-06-08 and an
  unrelated fund after). Looked up on a day it was a member, it means the member, and
  its bars follow that company through a later change of ticker.
- **Twice**: as traded, and adjusted for splits, dividends and spin-offs. The screen
  reads the adjusted pair; the prices as traded are kept to check it against.
- **One feed**: the feed the platform trades on, unless the caller names another.
  Research, the universe and trading read one tape (plan decision D1). The one written
  exception is the signal screen on a longer history (decided by the user on
  2026-11-29: SIP daily bars from 2016, for the screen only; research plan, "Signal
  screen, stage 2 on a longer history"). It is safe because no simulation reads a daily
  history or the screen's result, and it stays visible: the feed asked for is the feed
  stored with the version, and the screen copies it into what it writes.

**A fixed list of names** is built the same way (``universe/services/name_lists.py``;
Lane 1's six funds are the first). The list is handed in as a membership in which every
name is a member on every day, so each name is looked up on the window's last day and the
report counts every session as a member session. The version is registered under the
list's name where an index's history carries the index's, and each finds its own last
build by that name: a history of the funds and a history of the 500 never stand in for
each other. Lane 1's test of its rule reads SIP daily bars too, by the user's decision of
2026-12-14 (strategy roadmap, section 3a): research only, like the screen.

**Nothing from the holdout is asked for.** A window that ends on or after
``HOLDOUT_START`` is refused, and so is a bar dated there in what comes back.

The ``dataset_versions`` table requires a price basis. A version holds both the price
as traded and the adjusted one, so the row carries ``raw`` as a stand-in and says so in
``metadata_json``, as the timeline's row does.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.daily_history import (
    DAILY_HISTORY_LIFECYCLE,
    DAILY_HISTORY_SOURCE,
    DailyHistoryBuildResult,
    DailyHistoryReport,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.history import FAILURES
from autonomous_trading_platform.research.signal_screen.history_report import (
    daily_history_report,
)
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import DAILY_HISTORY_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.schemas import DAILY_HISTORY_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from autonomous_trading_platform.universe.services.index_constituents_service import (
    IndexConstituents,
    MembershipSpell,
    load_sp500_constituents,
)

logger = get_logger(__name__)

# The provider's names for the two restatements asked for.
AS_TRADED = "raw"
ADJUSTED = "all"
# Tickers per request: six years of one is about 1,500 bars, and a response is held in
# memory whole.
BATCH_SIZE = 50
# The feeds a build may be asked for by name (module docstring, "One feed").
FEEDS = ("iex", "sip")
# Columns of ``dataset_versions`` that mean nothing for this dataset (module docstring).
REGISTRY_STAND_INS = ["price_basis"]
_NEW_YORK = ZoneInfo("America/New_York")

Spells = dict[str, list[tuple[date, date | None]]]


class DailyBarSource(Protocol):
    def fetch_bars(
        self,
        symbols: list[str],
        *,
        start: datetime,
        end: datetime,
        adjustment: Any | None = None,
        asof: str | None = None,
    ) -> dict[str, list[tuple[datetime, Any, Any, Any]]]: ...


class DailyHistoryService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        source: DailyBarSource | None = None,
        feed: str | None = None,
        constituents: IndexConstituents | None = None,
        trading_days: Callable[[date, date], Iterable[date]] | None = None,
    ) -> None:
        """``feed``: the provider feed the bars are asked from and the version is
        labelled with. Not given, it is the feed the platform trades on. A ``source``
        handed in (a test's) is asked as it is, and ``feed`` only says what it serves."""
        if feed is not None and feed not in FEEDS:
            raise ValueError(f"a feed is one of {', '.join(FEEDS)}, got {feed!r}")
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._source = source
        self._feed = feed
        self._constituents = constituents
        self._trading_days = trading_days

    # ------------------------------------------------------------------ public

    def build(
        self, *, start: date, end: date, now_utc: datetime, plan_only: bool = False
    ) -> DailyHistoryBuildResult:
        if start > end:
            raise ValueError("start must be on or before end")
        constituents = self._names()
        found: dict[str, Any] = {
            "start": start,
            "end": end,
            "feed": self._feed_name(),
            "index_name": constituents.index_name,
        }
        if end >= HOLDOUT_START:
            return DailyHistoryBuildResult(
                status="refused",
                errors=[
                    f"the window ends on {end}; nothing from {HOLDOUT_START} on (the "
                    "holdout) is pulled"
                ],
                **found,
            )
        spells = constituents.spells_between(start, end)
        if not spells:
            return DailyHistoryBuildResult(
                status="refused",
                errors=[f"no {constituents.index_name} member between {start} and {end}"],
                **found,
            )
        lookups = lookup_days(spells, end)
        found.update(tickers=len(spells), lookup_days=len(set(lookups.values())))
        if plan_only:
            return DailyHistoryBuildResult(status="planned", **found)

        frame, in_one_only = self._fetch(lookups, start=start, end=end)
        if frame.empty:
            return DailyHistoryBuildResult(
                status="refused", errors=["the provider returned no bars"], **found
            )
        outside = frame[(frame["session"] < start) | (frame["session"] > end)]
        if len(outside):
            first = outside.iloc[0]
            return DailyHistoryBuildResult(
                status="refused",
                errors=[
                    f"{len(outside)} bars outside {start} to {end} came back (the first: "
                    f"{first['symbol']} on {first['session']}); nothing is written"
                ],
                **found,
            )

        sessions = self._sessions(start, end)
        report = DailyHistoryReport.model_validate(
            daily_history_report(
                frame,
                spells=_spell_days(spells),
                sessions=sessions,
                failures=FAILURES,
                days_in_one_fetch_only=in_one_only,
            )
        )
        table = history_table(frame)
        content_hash = daily_history_content_hash(table)
        found.update(content_hash=content_hash, report=report)

        existing = self.latest_build()
        if existing is not None and existing[1] == content_hash:
            return DailyHistoryBuildResult(
                status="up_to_date", dataset_version_id=existing[0], **found
            )

        version_id = self._write_and_register(
            table,
            content_hash=content_hash,
            now_utc=now_utc,
            symbols=sorted(spells),
            report=report,
            found=found,
        )
        logger.info(
            "daily_history.created",
            extra={
                "dataset_version_id": version_id,
                "tickers": len(spells),
                "rows": table.num_rows,
                "content_hash": content_hash,
            },
        )
        return DailyHistoryBuildResult(status="created", dataset_version_id=version_id, **found)

    def latest_build(self) -> tuple[str, str | None] | None:
        """The newest registered version of these names' history, with its content hash,
        if any. A history of other names (a fixed list beside an index's members) is a
        build of its own: neither is the other's last build."""
        names = self._names().index_name
        for row in DatasetVersionsRepository(self._session).list_validated_by_source(
            dataset_name=DAILY_HISTORY_DATASET.dataset_key,
            price_basis=PriceBasis.RAW,
            # A bench is a daily history too (``bench_service.py``): not this build's.
            source=DAILY_HISTORY_SOURCE,
        ):
            metadata = row.metadata_json or {}
            if metadata.get("index") == names:
                found = metadata.get("content_hash")
                return row.dataset_version_id, str(found) if found is not None else None
        return None

    # ----------------------------------------------------------------- private

    def _names(self) -> IndexConstituents:
        """Whose history this is: the membership handed in, or the S&P 500's."""
        return self._constituents or load_sp500_constituents()

    def _feed_name(self) -> str:
        if self._feed is not None:
            return self._feed
        from autonomous_trading_platform.ingestion.market_data.clients.alpaca_market_data_client import (
            get_data_feed,
        )

        feed = get_data_feed()
        return str(getattr(feed, "value", feed))

    def _sessions(self, start: date, end: date) -> list[date]:
        if self._trading_days is not None:
            return list(self._trading_days(start, end))
        from autonomous_trading_platform.runtime.clock import RealMarketCalendar

        return list(RealMarketCalendar().trading_days(start, end))

    def _default_source(self) -> DailyBarSource:
        from autonomous_trading_platform.universe.providers.alpaca_daily_bar_source import (
            AlpacaDailyBarSource,
        )

        if self._feed is None:
            # The feed the platform trades on, which the source reads from the settings.
            return AlpacaDailyBarSource(batch_size=BATCH_SIZE)
        from alpaca.data.enums import DataFeed

        # A named feed is the feed asked, so the label stored with the version is true.
        return AlpacaDailyBarSource(batch_size=BATCH_SIZE, feed=DataFeed(self._feed))

    def _fetch(
        self, lookups: dict[str, date], *, start: date, end: date
    ) -> tuple[pd.DataFrame, int]:
        """Every ticker's bars, as traded and adjusted, joined on the day. The second
        value counts the days one of the two fetches has and the other lacks."""
        source = self._source or self._default_source()
        first = datetime.combine(start, time.min, tzinfo=UTC)
        # A daily bar is stamped at midnight in New York: the end of ``end`` in UTC
        # takes its bar in and leaves the next day's out.
        last = datetime.combine(end, time.max, tzinfo=UTC)

        by_day: dict[date, list[str]] = {}
        for symbol, day in lookups.items():
            by_day.setdefault(day, []).append(symbol)

        frames: list[pd.DataFrame] = []
        in_one_only = 0
        for day in sorted(by_day):
            symbols = sorted(by_day[day])
            pair = {
                kind: _rows(
                    source.fetch_bars(
                        symbols, start=first, end=last, adjustment=kind, asof=day.isoformat()
                    )
                )
                for kind in (AS_TRADED, ADJUSTED)
            }
            traded, adjusted = pair[AS_TRADED], pair[ADJUSTED]
            joined = traded.merge(
                adjusted[["symbol", "session", "close", "volume"]].rename(
                    columns={"close": "adjusted_close", "volume": "adjusted_volume"}
                ),
                on=["symbol", "session"],
                how="inner",
            )
            in_one_only += len(traded) + len(adjusted) - 2 * len(joined)
            joined["asof"] = day
            frames.append(joined)
        frame = pd.concat(frames, ignore_index=True) if frames else _rows({})
        if frame.empty:
            return frame, in_one_only
        return frame.sort_values(["symbol", "session"], ignore_index=True), in_one_only

    def _write_and_register(
        self,
        table: pa.Table,
        *,
        content_hash: str,
        now_utc: datetime,
        symbols: list[str],
        report: DailyHistoryReport,
        found: dict[str, Any],
    ) -> str:
        version_id = generate_dataset_version(DAILY_HISTORY_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, DAILY_HISTORY_DATASET, version_id)
        write_table(table, DAILY_HISTORY_DATASET, self._base_path, version_id)
        try:
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=DAILY_HISTORY_DATASET.dataset_key,
                    created_at=now_utc,
                    source=DAILY_HISTORY_SOURCE,
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=DAILY_HISTORY_DATASET.schema_version,
                    symbol_coverage=report.tickers_with_bars,
                    date_coverage_start=found["start"],
                    date_coverage_end=found["end"],
                    validation_status="validated",
                    checksum=_aggregate_checksum(files),
                    source_manifest={
                        "pipeline": DAILY_HISTORY_SOURCE,
                        "symbols": symbols,
                        "feed": found["feed"],
                        "index": found["index_name"],
                    },
                    metadata_json={
                        "dataset_lifecycle": DAILY_HISTORY_LIFECYCLE,
                        "content_hash": content_hash,
                        "feed": found["feed"],
                        "index": found["index_name"],
                        "adjusted": "splits, dividends and spin-offs, by the provider",
                        "looked_up": "each ticker on its last day as a member in the window",
                        "rows": table.num_rows,
                        "report": report.model_dump(mode="json"),
                        "registry_stand_ins": REGISTRY_STAND_INS,
                    },
                )
            )
            with SorUnitOfWork(self._session) as uow:
                for path, value in files:
                    uow.checksums.upsert(
                        uow.checksums.build_row(
                            dataset_version=version_id,
                            object_type="parquet_file",
                            object_path=str(path),
                            checksum_algorithm="sha256",
                            checksum_value=value,
                        )
                    )
            self._session.flush()
        except Exception:
            # Never leave an unregistered version on disk.
            shutil.rmtree(root, ignore_errors=True)
            raise
        return version_id


def lookup_days(spells: dict[str, list[MembershipSpell]], end: date) -> dict[str, date]:
    """For each ticker, the day it is looked up on: its last day as a member in a window
    that ends on ``end``. A spell's end is the day the ticker left, so its last member
    day is the day before."""
    days: dict[str, date] = {}
    for symbol, found in spells.items():
        left = found[-1].end
        last_member_day = end if left is None else left - timedelta(days=1)
        days[symbol] = min(last_member_day, end)
    return days


def history_table(frame: pd.DataFrame) -> pa.Table:
    """The frame as the dataset stores it: one row per ticker per day, in ticker then
    day order."""
    ordered = frame.sort_values(["symbol", "session"], ignore_index=True)
    return pa.table(
        {
            "symbol": ordered["symbol"].astype(str).tolist(),
            "session": ordered["session"].tolist(),
            "close": ordered["close"].astype(float).to_numpy(),
            "volume": ordered["volume"].astype(float).to_numpy(),
            "trade_count": [None if pd.isna(v) else int(v) for v in ordered["trade_count"]],
            "adjusted_close": ordered["adjusted_close"].astype(float).to_numpy(),
            "adjusted_volume": ordered["adjusted_volume"].astype(float).to_numpy(),
            "asof": ordered["asof"].tolist(),
        },
        schema=DAILY_HISTORY_SCHEMA,
    )


def daily_history_content_hash(table: pa.Table) -> str:
    """sha256 over every row in ticker then day order. Two builds that hold the same
    bars give the same value whatever their version ids."""
    ordered = table.sort_by([("symbol", "ascending"), ("session", "ascending")])
    digest = hashlib.sha256()
    digest.update("\n".join(ordered["symbol"].to_pylist()).encode("utf-8"))
    for name in ("session", "asof"):
        digest.update(ordered[name].cast(pa.int32()).to_numpy(zero_copy_only=False).tobytes())
    for name in ("close", "volume", "adjusted_close", "adjusted_volume"):
        digest.update(
            np.asarray(ordered[name].to_numpy(zero_copy_only=False), dtype="<f8").tobytes()
        )
    counts = ordered["trade_count"].fill_null(-1).to_numpy(zero_copy_only=False)
    digest.update(np.asarray(counts, dtype="<i8").tobytes())
    return digest.hexdigest()


def _rows(fetched: dict[str, list[tuple[datetime, Any, Any, Any]]]) -> pd.DataFrame:
    """What a source returned as one frame; a bar's day is its stamp's day in New York."""
    symbols: list[str] = []
    days: list[date] = []
    closes: list[float] = []
    volumes: list[float] = []
    counts: list[float] = []
    for symbol, bars in fetched.items():
        for stamp, close, volume, trade_count in bars:
            aware = stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=UTC)
            symbols.append(symbol)
            days.append(aware.astimezone(_NEW_YORK).date())
            closes.append(float(close))
            volumes.append(float(volume))
            counts.append(np.nan if trade_count is None else float(trade_count))
    frame = pd.DataFrame(
        {
            "symbol": symbols,
            "session": days,
            "close": closes,
            "volume": volumes,
            "trade_count": counts,
        }
    )
    # Of two bars of one day the later one given is kept.
    return frame.drop_duplicates(["symbol", "session"], keep="last", ignore_index=True)


def _spell_days(spells: dict[str, list[MembershipSpell]]) -> Spells:
    return {symbol: [(s.start, s.end) for s in found] for symbol, found in spells.items()}


def _aggregate_checksum(files: Sequence[tuple[Path, str]]) -> str:
    aggregate = hashlib.sha256()
    for path, value in files:
        aggregate.update(f"{path.name}|{value}\n".encode())
    return aggregate.hexdigest()
