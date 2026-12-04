"""Ask the daily bars of every listed ticker, each as of a day, and keep the answers whole.

The wider bench (direction board, P5, piece 2, step 2a). A wider daily history is made
of the bars of every company that was listed, the dead ones among them. The company
list names them; this build asks the data provider for their bars and writes down what
it answers, and judges nothing. Three looks of 2026-12-03 found why the judging is a
step of its own (step 2b): where the provider does not know a dead ticker's history it
returns every bar ever recorded under those letters, fills the days between two
unrelated companies with bars of no volume, and a data file's letters are often not the
company's ticker at all.

- **What is asked** is in ``universe/services/bar_lookups.py``: each row of the company
  list on two days, the SEC's tickers of today for the companies the list holds, the
  index's members.
- **Prices as traded**, of every candidate (``build``). **Adjusted prices** are asked
  later and of fewer lookups (``build_adjusted``, step 2c): the ones that give a
  securities version its bars, over the securities' own window and from the feed their
  bars as traded came from. It is the same asking with another list of lookups and
  another restating, so it is written, gone on from and registered the same way. The
  plan says which of the two a version is, and neither goes on from the other's parts.
- **One feed, named**: the feed the platform trades on unless the caller names another,
  as a daily history is built (``daily_history_service.py``, "One feed"). The feed asked
  is the feed stored with the version.
- **One file a request**, written as it comes (``storage/parquet/staged.py``). Memory
  stays flat whatever the size, and a build that stops goes on where it stopped: it
  finds its plan on disk and asks for the parts that are missing. The SEC's list of
  today is in the plan, so it is not asked again and the lookups do not change between
  two runs of one build.
- **A request that fails** is asked again one ticker at a time. If a ticker fails alone
  its part is left missing, the version is not registered, and the result says
  ``incomplete``: the same command asks again for the missing parts only. A version is
  registered when every part is there, never with a hole. Five parts in a row that
  fail stop the asking: a provider that is down is not asked for the rest.

**Nothing from the holdout is asked for.** A window that ends on or after
``HOLDOUT_START`` is refused, and a bar dated outside the window in an answer stops the
build before that answer is written.
"""

from __future__ import annotations

import hashlib
import time as clock
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import numpy as np
import pyarrow as pa
from pydantic import ValidationError
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.bar_lookups_loader import (
    BarLookupsLoadError,
    load_bar_lookups,
)
from autonomous_trading_platform.application.services.daily_history_service import (
    ADJUSTED,
    AS_TRADED,
    FEEDS,
    DailyBarSource,
    lookup_days,
)
from autonomous_trading_platform.application.services.listed_companies_loader import (
    ListedCompanies,
    ListedCompaniesLoadError,
    load_listed_companies,
)
from autonomous_trading_platform.application.services.securities_loader import (
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    BAR_LOOKUPS_LIFECYCLE,
    BAR_LOOKUPS_SOURCE,
    BarLookupsBuildResult,
    BarLookupsPart,
    BarLookupsPlan,
    BarLookupsReport,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import BAR_LOOKUPS_DATASET
from autonomous_trading_platform.storage.parquet.paths import get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import BAR_LOOKUPS_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from autonomous_trading_platform.universe.services.bar_lookups import (
    by_source,
    candidate_lookups,
    plan_parts,
    securities_lookups,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    IndexConstituents,
    load_sp500_constituents,
)

logger = get_logger(__name__)

# Tickers a request: ten years of one is about 2,600 bars, and an answer is held in
# memory whole before it is written.
BATCH_SIZE = 25
# Seconds between two requests. Measured on 2026-12-03: a request takes 0.13 seconds
# and none of 1,300 failed with a pause of 0.35; this keeps a long pull unhurried.
PAUSE_SECONDS = 0.1
# Parts in a row that may fail before the asking stops: a provider that is down, or
# that refuses the key, is not asked thousands of times more. What is on disk stays,
# and the same command goes on from it.
STOP_AFTER_FAILED_PARTS = 5
_NEW_YORK = ZoneInfo("America/New_York")
# What stands for "no count of trades" in a lookup's digest.
_NO_COUNT = -1

BarRow = tuple[datetime, Any, Any, Any]
Digests = dict[tuple[str, date], str]


class TickersSource(Protocol):
    """Where the build reads the SEC's tickers of today from."""

    def companies(self) -> dict[str, int]: ...


def _edgar() -> TickersSource:
    from autonomous_trading_platform.ingestion.filings.clients.edgar_client import EdgarClient

    return EdgarClient()


class BarLookupsService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        source: DailyBarSource | None = None,
        feed: str | None = None,
        tickers: TickersSource | None = None,
        constituents: IndexConstituents | None = None,
        batch_size: int = BATCH_SIZE,
        pause_seconds: float = PAUSE_SECONDS,
        sleep: Callable[[float], None] = clock.sleep,
    ) -> None:
        """``feed``: the provider feed the bars are asked from and the version is
        labelled with. Not given, it is the feed the platform trades on. A ``source``
        handed in (a test's) is asked as it is, and ``feed`` only says what it serves."""
        if feed is not None and feed not in FEEDS:
            raise ValueError(f"a feed is one of {', '.join(FEEDS)}, got {feed!r}")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._source = source
        self._feed = feed
        self._tickers = tickers
        self._constituents = constituents
        self._batch_size = batch_size
        self._pause = pause_seconds
        self._sleep = sleep
        self._repository = ParquetBarLookupsRepository(base_path=self._base_path)

    # ------------------------------------------------------------------ public

    def build(
        self,
        *,
        listed_companies: str,
        start: date,
        end: date,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Callable[[str], None] | None = None,
    ) -> BarLookupsBuildResult:
        """The bars as traded of every lookup made from the company list
        ``listed_companies`` (a dataset version id), between ``start`` and ``end``, both
        included."""
        if start > end:
            raise ValueError("start must be on or before end")
        constituents = self._constituents or load_sp500_constituents()
        found: dict[str, Any] = {
            "listed_companies": listed_companies,
            "start": start,
            "end": end,
            "feed": self._feed_name(),
            "index_name": constituents.index_name,
            "adjustment": AS_TRADED,
        }
        if end >= HOLDOUT_START:
            return BarLookupsBuildResult(status="refused", errors=[_in_the_holdout(end)], **found)
        try:
            listed = load_listed_companies(
                self._session, listed_companies, base_path=self._base_path
            )
        except ListedCompaniesLoadError as exc:
            return BarLookupsBuildResult(status="refused", errors=[str(exc)], **found)

        def mine(plan: BarLookupsPlan) -> bool:
            return (
                plan.securities is None
                and plan.adjustment == AS_TRADED
                and plan.listed_companies == listed.dataset_version_id
                and plan.listed_companies_content_hash == listed.content_hash
                and (plan.start, plan.end) == (start, end)
                and plan.feed == found["feed"]
                and plan.index_name == found["index_name"]
                and plan.batch_size == self._batch_size
            )

        version_id, plan = self._unfinished(mine)
        resumed = plan is not None
        if plan is None:
            # A plan that is only shown asks nothing: it counts without the SEC's list.
            tickers_today: dict[str, int] = {}
            if not plan_only:
                try:
                    tickers_today = self._tickers_today()
                except RuntimeError as exc:
                    # The SEC's client's own errors: no contact set, or the SEC refused.
                    return BarLookupsBuildResult(status="refused", errors=[str(exc)], **found)
            plan = self._new_plan(listed, constituents, found, tickers_today)
        return self._carry_out(
            version_id,
            plan,
            found,
            resumed=resumed,
            now_utc=now_utc,
            plan_only=plan_only,
            progress=progress,
            nothing="the company list and the index name no ticker",
        )

    def build_adjusted(
        self,
        *,
        securities: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Callable[[str], None] | None = None,
    ) -> BarLookupsBuildResult:
        """The adjusted bars of every lookup that gives the securities ``securities`` (a
        dataset version id) their bars: over the securities' own window, and from the
        feed their bars as traded came from. It asks nothing of the SEC."""
        found: dict[str, Any] = {
            "securities": securities,
            "feed": self._feed_name(),
            "adjustment": ADJUSTED,
        }
        try:
            held = load_securities(self._session, securities, base_path=self._base_path)
            traded = load_bar_lookups(
                self._session, held.manifest.bar_lookups, base_path=self._base_path
            )
        except (SecuritiesLoadError, BarLookupsLoadError) as exc:
            return BarLookupsBuildResult(status="refused", errors=[str(exc)], **found)
        manifest = held.manifest
        found.update(
            listed_companies=manifest.listed_companies,
            start=manifest.start,
            end=manifest.end,
            index_name=manifest.index_name,
        )
        if manifest.end >= HOLDOUT_START:
            return BarLookupsBuildResult(
                status="refused", errors=[_in_the_holdout(manifest.end)], **found
            )
        if traded.plan.feed != found["feed"]:
            # A close differs between feeds: an adjusted close of one feed laid beside a
            # close as traded of another would show steps no split or dividend made.
            return BarLookupsBuildResult(
                status="refused",
                errors=[
                    f"the securities {securities} are made of bars of feed "
                    f"{traded.plan.feed}, and this build asks feed {found['feed']}; the "
                    "adjusted bars are asked from the feed the bars as traded came from"
                ],
                **found,
            )

        def mine(plan: BarLookupsPlan) -> bool:
            return (
                plan.securities == held.dataset_version_id
                and plan.securities_content_hash == held.content_hash
                and plan.adjustment == ADJUSTED
                and plan.feed == found["feed"]
                and plan.batch_size == self._batch_size
            )

        version_id, plan = self._unfinished(mine)
        resumed = plan is not None
        if plan is None:
            lookups = securities_lookups(
                (piece.symbol, piece.asof)
                for security in manifest.securities
                for piece in security.pieces
            )
            plan = BarLookupsPlan(
                listed_companies=manifest.listed_companies,
                listed_companies_content_hash=traded.plan.listed_companies_content_hash,
                start=manifest.start,
                end=manifest.end,
                feed=found["feed"],
                index_name=manifest.index_name,
                batch_size=self._batch_size,
                adjustment=ADJUSTED,
                securities=held.dataset_version_id,
                securities_content_hash=held.content_hash,
                lookups=lookups,
                parts=plan_parts(lookups, self._batch_size),
            )
        return self._carry_out(
            version_id,
            plan,
            found,
            resumed=resumed,
            now_utc=now_utc,
            plan_only=plan_only,
            progress=progress,
            nothing="the securities name no lookup",
        )

    def _carry_out(
        self,
        version_id: str | None,
        plan: BarLookupsPlan,
        found: dict[str, Any],
        *,
        resumed: bool,
        now_utc: datetime,
        plan_only: bool,
        progress: Callable[[str], None] | None,
        nothing: str,
    ) -> BarLookupsBuildResult:
        """From a plan to a registered version: what is not on disk is asked for and
        written, the whole is read back, sealed and registered. ``version_id``: the
        unfinished version the plan was found in, if it was. ``nothing``: what to say of
        a plan that holds no lookup."""
        names = [part.name for part in plan.parts]
        on_disk = set(self._repository.part_names(version_id)) if version_id else set()
        found.update(
            resumed=resumed,
            lookups=len(plan.lookups),
            lookup_days=len({lookup.asof for lookup in plan.lookups}),
            parts=len(names),
            parts_on_disk=sum(1 for name in names if name in on_disk),
        )
        if not plan.lookups:
            return BarLookupsBuildResult(status="refused", errors=[nothing], **found)
        if plan_only:
            return BarLookupsBuildResult(status="planned", dataset_version_id=version_id, **found)

        if version_id is None:
            version_id = generate_dataset_version(BAR_LOOKUPS_DATASET.dataset_key)
            staged.write_plan(
                BAR_LOOKUPS_DATASET, self._base_path, version_id, plan.model_dump_json()
            )
        else:
            staged.clear_unfinished_writes(BAR_LOOKUPS_DATASET, self._base_path, version_id)
        found["dataset_version_id"] = version_id

        refusal, gave_up = self._ask_for_the_missing(version_id, plan, on_disk, found, progress)
        if refusal is not None:
            return BarLookupsBuildResult(status="refused", errors=[refusal], **found)
        missing = [part for part in plan.parts if part.name not in on_disk]
        found["parts_missing"] = len(missing)
        if missing:
            first = missing[0]
            where = f"the first: {first.name}, {len(first.symbols)} ticker(s) as of {first.asof}"
            said = (
                f"the asking stopped after {STOP_AFTER_FAILED_PARTS} requests in a row failed, "
                f"with {len(missing)} part(s) still missing ({where})"
                if gave_up
                else f"{len(missing)} request(s) failed and their parts are missing ({where})"
            )
            return BarLookupsBuildResult(
                status="incomplete",
                errors=[
                    f"{said}; the version is not registered, and the same command asks for "
                    "them again"
                ],
                **found,
            )

        try:
            content_hash, report = self._read_back(version_id, plan)
        except (FileNotFoundError, ValueError) as exc:
            return BarLookupsBuildResult(status="refused", errors=[str(exc)], **found)
        found.update(content_hash=content_hash, report=report)
        self._seal_and_register(
            version_id, plan, content_hash=content_hash, now_utc=now_utc, report=report
        )
        logger.info(
            "bar_lookups.created",
            extra={
                "dataset_version_id": version_id,
                "lookups": report.lookups,
                "bars": report.bars,
                "content_hash": content_hash,
            },
        )
        return BarLookupsBuildResult(status="created", **found)

    # ----------------------------------------------------------------- the plan

    def _feed_name(self) -> str:
        if self._feed is not None:
            return self._feed
        from autonomous_trading_platform.ingestion.market_data.clients.alpaca_market_data_client import (
            get_data_feed,
        )

        feed = get_data_feed()
        return str(getattr(feed, "value", feed))

    def _unfinished(
        self, mine: Callable[[BarLookupsPlan], bool]
    ) -> tuple[str | None, BarLookupsPlan | None]:
        """The newest unfinished version on disk whose plan ``mine`` says is this
        build's (the same settings, the same kind of prices), and its plan. Another
        build's is left as it is."""
        for version_id in reversed(
            staged.unfinished_versions(BAR_LOOKUPS_DATASET, self._base_path)
        ):
            try:
                plan = BarLookupsPlan.model_validate_json(self._repository.read_plan(version_id))
            except (FileNotFoundError, ValidationError):
                continue
            if mine(plan):
                return version_id, plan
        return None, None

    def _new_plan(
        self,
        listed: ListedCompanies,
        constituents: IndexConstituents,
        found: dict[str, Any],
        tickers_today: dict[str, int],
    ) -> BarLookupsPlan:
        start, end = found["start"], found["end"]
        lookups = candidate_lookups(
            listed.frame,
            tickers_today,
            lookup_days(constituents.spells_between(start, end), end),
            end=end,
        )
        return BarLookupsPlan(
            listed_companies=listed.dataset_version_id,
            listed_companies_content_hash=listed.content_hash,
            start=start,
            end=end,
            feed=found["feed"],
            index_name=constituents.index_name,
            batch_size=self._batch_size,
            tickers_of_today=len(tickers_today),
            lookups=lookups,
            parts=plan_parts(lookups, self._batch_size),
        )

    def _tickers_today(self) -> dict[str, int]:
        source = self._tickers
        try:
            if source is None:
                source = _edgar()
            return dict(source.companies())
        finally:
            close = getattr(source, "close", None) if self._tickers is None else None
            if close is not None:
                close()

    # --------------------------------------------------------------- the asking

    def _default_source(self) -> DailyBarSource:
        from autonomous_trading_platform.universe.providers.alpaca_daily_bar_source import (
            AlpacaDailyBarSource,
        )

        if self._feed is None:
            # The feed the platform trades on, which the source reads from the settings.
            return AlpacaDailyBarSource(batch_size=self._batch_size)
        from alpaca.data.enums import DataFeed

        # A named feed is the feed asked, so the label stored with the version is true.
        return AlpacaDailyBarSource(batch_size=self._batch_size, feed=DataFeed(self._feed))

    def _ask_for_the_missing(
        self,
        version_id: str,
        plan: BarLookupsPlan,
        on_disk: set[str],
        found: dict[str, Any],
        progress: Callable[[str], None] | None,
    ) -> tuple[str | None, bool]:
        """Asks for every part not on disk and writes each answer. ``on_disk`` gains
        the parts written. Returns why the build is refused, if it is, and whether the
        asking gave up because too many requests in a row failed."""
        source = self._source or self._default_source()
        first = datetime.combine(plan.start, time.min, tzinfo=UTC)
        # A daily bar is stamped at midnight in New York: the end of ``end`` in UTC
        # takes its bar in and leaves the next day's out.
        last = datetime.combine(plan.end, time.max, tzinfo=UTC)
        found.update(requests=0, asked_one_at_a_time=0)
        failed_in_a_row = 0
        for at, part in enumerate(plan.parts):
            if part.name in on_disk:
                continue
            if progress is not None:
                progress(
                    f"part {at + 1} of {len(plan.parts)}: {len(part.symbols)} ticker(s) as of "
                    f"{part.asof}"
                )
            fetched = self._ask(source, part, first, last, found, plan.adjustment)
            if fetched is None:
                failed_in_a_row += 1
                if failed_in_a_row >= STOP_AFTER_FAILED_PARTS:
                    return None, True
                continue
            failed_in_a_row = 0
            try:
                table = part_table(fetched, part, start=plan.start, end=plan.end)
            except ValueError as exc:
                return str(exc), False
            staged.write_part(table, BAR_LOOKUPS_DATASET, self._base_path, version_id, part.name)
            on_disk.add(part.name)
        return None, False

    def _ask(
        self,
        source: DailyBarSource,
        part: BarLookupsPart,
        first: datetime,
        last: datetime,
        found: dict[str, Any],
        adjustment: str,
    ) -> dict[str, list[BarRow]] | None:
        """One part's answer, or None when it could not be had: the request failed, and
        asked again one ticker at a time a ticker failed alone."""

        def ask(symbols: list[str]) -> dict[str, list[BarRow]] | None:
            self._sleep(self._pause)
            found["requests"] += 1
            try:
                return source.fetch_bars(
                    symbols,
                    start=first,
                    end=last,
                    adjustment=adjustment,
                    asof=part.asof.isoformat(),
                )
            except Exception as exc:
                # The provider's client raises kinds of its own; any of them is a
                # request that was not answered. The kind is kept and not the message,
                # which is the provider's own text.
                found["last_failure"] = type(exc).__name__
                logger.warning(
                    "bar_lookups.request_failed",
                    extra={"part": part.name, "tickers": len(symbols), "error": type(exc).__name__},
                )
                return None

        whole = ask(part.symbols)
        if whole is not None or len(part.symbols) == 1:
            return whole
        found["asked_one_at_a_time"] += 1
        answered: dict[str, list[BarRow]] = {}
        for symbol in part.symbols:
            one = ask([symbol])
            if one is None:
                return None
            answered.update(one)
        return answered

    # ------------------------------------------------------- the sealing

    def _read_back(self, version_id: str, plan: BarLookupsPlan) -> tuple[str, BarLookupsReport]:
        """Every part read from disk as it was written: the content hash of the whole
        and what the bars hold. Raises ValueError when a part does not hold what the
        plan says it does."""
        digests: Digests = {}
        with_bars: set[tuple[str, date]] = set()
        bars = without_volume = 0
        first: date | None = None
        last: date | None = None
        for part in plan.parts:
            table = self._repository.read_part(version_id, part.name)
            found = part_digests(table, part)
            digests.update(found.digests)
            with_bars.update(found.with_bars)
            bars += table.num_rows
            without_volume += found.without_volume
            if found.first is not None and found.last is not None:
                first = found.first if first is None else min(first, found.first)
                last = found.last if last is None else max(last, found.last)
        planned = {(lookup.symbol, lookup.asof) for lookup in plan.lookups}
        if set(digests) != planned:
            raise ValueError(
                f"bar lookups {version_id}: the parts hold {len(digests)} lookups and the plan "
                f"{len(planned)}; nothing is registered"
            )
        report = BarLookupsReport(
            lookups=len(plan.lookups),
            by_source=by_source(plan.lookups),
            tickers=len({lookup.symbol for lookup in plan.lookups}),
            lookup_days=len({lookup.asof for lookup in plan.lookups}),
            parts=len(plan.parts),
            lookups_with_bars=len(with_bars),
            tickers_with_bars=len({symbol for symbol, _ in with_bars}),
            bars=bars,
            bars_without_volume=without_volume,
            first_session=first,
            last_session=last,
        )
        return bar_lookups_content_hash(digests), report

    def _seal_and_register(
        self,
        version_id: str,
        plan: BarLookupsPlan,
        *,
        content_hash: str,
        now_utc: datetime,
        report: BarLookupsReport,
    ) -> None:
        files = [
            (path, compute_file_checksum(path))
            for path in (self._repository.part_path(version_id, part.name) for part in plan.parts)
        ]
        plan_text = self._repository.read_plan(version_id)
        staged.seal(
            BAR_LOOKUPS_DATASET,
            self._base_path,
            version_id,
            row_count=report.bars,
            checksum=content_hash,
        )
        try:
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=BAR_LOOKUPS_DATASET.dataset_key,
                    created_at=now_utc,
                    source=BAR_LOOKUPS_SOURCE,
                    # One bar a day: prices as traded, or adjusted when the plan says so.
                    price_basis=(
                        PriceBasis.RAW if plan.adjustment == AS_TRADED else PriceBasis.ADJUSTED
                    ),
                    interval=BarInterval.ONE_DAY,
                    schema_version=BAR_LOOKUPS_DATASET.schema_version,
                    symbol_coverage=report.tickers,
                    date_coverage_start=plan.start,
                    date_coverage_end=plan.end,
                    validation_status="validated",
                    checksum=staged.aggregate_checksum(files),
                    source_manifest={
                        "pipeline": BAR_LOOKUPS_SOURCE,
                        "provider": "alpaca",
                        "feed": plan.feed,
                        "timeframe": "1Day",
                        "adjustment": plan.adjustment,
                        "listed_companies": plan.listed_companies,
                        **_of_securities(plan, with_hash=False),
                    },
                    metadata_json={
                        "dataset_lifecycle": BAR_LOOKUPS_LIFECYCLE,
                        "content_hash": content_hash,
                        "feed": plan.feed,
                        "adjustment": plan.adjustment,
                        "index": plan.index_name,
                        "listed_companies": plan.listed_companies,
                        "listed_companies_content_hash": plan.listed_companies_content_hash,
                        "holdout_start": HOLDOUT_START.isoformat(),
                        "batch_size": plan.batch_size,
                        "tickers_of_today": plan.tickers_of_today,
                        **_of_securities(plan, with_hash=True),
                        "plan_sha256": hashlib.sha256(plan_text.encode("utf-8")).hexdigest(),
                        "rows": report.bars,
                        "report": report.model_dump(mode="json"),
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
            # The parts stay: an hour of asking is not thrown away. Without its seal
            # the version is unfinished again, and the next build registers it.
            staged.unseal(BAR_LOOKUPS_DATASET, self._base_path, version_id)
            raise


def _in_the_holdout(end: date) -> str:
    return f"the window ends on {end}; nothing from {HOLDOUT_START} on (the holdout) is pulled"


def _of_securities(plan: BarLookupsPlan, *, with_hash: bool) -> dict[str, str]:
    """What a registration says of the securities a pull of adjusted bars is of; nothing
    for a pull of bars as traded."""
    if plan.securities is None:
        return {}
    said = {"securities": plan.securities}
    if with_hash and plan.securities_content_hash is not None:
        said["securities_content_hash"] = plan.securities_content_hash
    return said


# ---------------------------------------------------------------- a part's rows


def part_table(
    fetched: dict[str, list[BarRow]], part: BarLookupsPart, *, start: date, end: date
) -> pa.Table:
    """An answer as its part stores it: one row per ticker per day, in ticker then day
    order. A bar's day is its stamp's day in New York; of two bars of one day the later
    one given is kept; a ticker not asked for is left out.

    Raises ValueError when a bar is dated outside ``start`` to ``end``: an answer that
    holds one is not written.
    """
    symbols: list[str] = []
    sessions: list[date] = []
    closes: list[float] = []
    volumes: list[float] = []
    counts: list[int | None] = []
    outside: list[tuple[str, date]] = []
    for symbol in sorted(part.symbols):
        by_day: dict[date, tuple[float, float, int | None]] = {}
        for stamp, close, volume, trade_count in fetched.get(symbol, ()):
            aware = stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=UTC)
            day = aware.astimezone(_NEW_YORK).date()
            if day < start or day > end:
                outside.append((symbol, day))
                continue
            by_day[day] = (
                float(close),
                float(volume),
                None if trade_count is None else int(trade_count),
            )
        for day in sorted(by_day):
            close, volume, trade_count = by_day[day]
            symbols.append(symbol)
            sessions.append(day)
            closes.append(close)
            volumes.append(volume)
            counts.append(trade_count)
    if outside:
        symbol, day = outside[0]
        raise ValueError(
            f"{len(outside)} bar(s) outside {start} to {end} came back for {part.name} (the "
            f"first: {symbol} on {day}); the answer is not written"
        )
    return pa.table(
        {
            "symbol": symbols,
            "asof": [part.asof] * len(symbols),
            "session": sessions,
            "close": closes,
            "volume": volumes,
            "trade_count": counts,
        },
        schema=BAR_LOOKUPS_SCHEMA,
    )


class PartDigests:
    """What one part holds: each of its lookups' digests (a lookup with no bars has one
    too), the lookups with bars, bars with no volume, and the first and last day."""

    def __init__(self) -> None:
        self.digests: Digests = {}
        self.with_bars: set[tuple[str, date]] = set()
        self.without_volume = 0
        self.first: date | None = None
        self.last: date | None = None


def part_digests(table: pa.Table, part: BarLookupsPart) -> PartDigests:
    """Reads a part as the plan says it is. Raises ValueError when it holds a ticker the
    part was not asked for, or a row looked up on another day."""
    found = PartDigests()
    # The tickers as numbers: a row is matched to its ticker by comparing integers, not
    # strings (some tens of thousands of rows a part, and each ticker is looked for).
    encoded = table["symbol"].combine_chunks().dictionary_encode()
    held = encoded.dictionary.to_pylist()
    codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
    asof = table["asof"].cast(pa.int32()).to_numpy(zero_copy_only=False)
    sessions = np.asarray(
        table["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype="<i4"
    )
    closes = np.asarray(table["close"].to_numpy(zero_copy_only=False), dtype="<f8")
    volumes = np.asarray(table["volume"].to_numpy(zero_copy_only=False), dtype="<f8")
    counts = np.asarray(
        table["trade_count"].fill_null(_NO_COUNT).to_numpy(zero_copy_only=False), dtype="<i8"
    )
    day_number = (part.asof - date(1970, 1, 1)).days
    if len(asof) and not bool((asof == day_number).all()):
        raise ValueError(f"part {part.name} holds a row not looked up on {part.asof}")
    strangers = sorted(set(held) - set(part.symbols))
    if strangers:
        raise ValueError(f"part {part.name} holds {strangers[0]}, which it was not asked for")
    code_of = {symbol: code for code, symbol in enumerate(held)}
    for symbol in part.symbols:
        # A ticker with no row has no code, and no row is numbered -1.
        rows = np.flatnonzero(codes == code_of.get(symbol, -1))
        found.digests[symbol, part.asof] = lookup_digest(
            symbol, part.asof, sessions[rows], closes[rows], volumes[rows], counts[rows]
        )
        if len(rows):
            found.with_bars.add((symbol, part.asof))
    found.without_volume = int((volumes == 0).sum())
    if len(sessions):
        found.first = date.fromordinal(date(1970, 1, 1).toordinal() + int(sessions.min()))
        found.last = date.fromordinal(date(1970, 1, 1).toordinal() + int(sessions.max()))
    return found


def lookup_digest(
    symbol: str,
    asof: date,
    sessions: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray,
    counts: np.ndarray,
) -> str:
    """sha256 of one lookup's bars in day order. A lookup with no bars has a digest
    too: that nothing came back is part of what a version holds."""
    order = np.argsort(sessions, kind="stable")
    digest = hashlib.sha256()
    digest.update(f"{symbol}|{asof.isoformat()}|{len(sessions)}\n".encode())
    digest.update(np.asarray(sessions, dtype="<i4")[order].tobytes())
    digest.update(np.asarray(closes, dtype="<f8")[order].tobytes())
    digest.update(np.asarray(volumes, dtype="<f8")[order].tobytes())
    digest.update(np.asarray(counts, dtype="<i8")[order].tobytes())
    return digest.hexdigest()


def bar_lookups_content_hash(digests: Digests) -> str:
    """sha256 over every lookup's digest in ticker then day order. Two builds that hold
    the same answers give the same value whatever their version ids and however the
    lookups were shared out between requests."""
    whole = hashlib.sha256()
    for symbol, asof in sorted(digests):
        whole.update(f"{symbol}|{asof.isoformat()}|{digests[symbol, asof]}\n".encode())
    return whole.hexdigest()
