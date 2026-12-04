"""Make securities of a provider's answers (``atp datasets build-securities``).

The wider bench reads them (direction board, P5, piece 2, step 2b). The bar lookups
(step 2a) hold what the provider returned for each ticker on each day it was looked up,
as it came. This build judges them, by three rules whose arithmetic is in
``universe/services/securities.py``:

1. **The cut.** An answer is cut where ``cut_run`` bars running have no volume, and
   where ``hole_days`` calendar days running hold no bar; what lies between two cuts is
   a piece.
2. **The keeping.** A piece is kept when ``inside`` of its traded bars lie between
   ``lead_days`` before the first report and ``slack_days`` after the last report a
   company filed under the ticker looked up (a company the SEC's list of today names
   for the ticker: all its reports). For a ticker of the index file, each stay in the
   index stands in for the reports.
3. **The making one.** Kept pieces that hold the same bar on ``agreement`` of the days
   both have are one security. Where two securities share only a block of days, the
   days stay with one, are taken out of the other, and the pair is listed. Which one,
   asked in this order: the one a **line** gives the days to (a piece that traded on
   the day its ticker was looked up, so the answer is one security's life and not a
   ticker's tape), when only one has such a line; the one whose company was filing
   reports on more of the days; the one that holds more bars; the one numbered lower.
   A security left with too few bars for any owner is not made.

It asks nothing of anyone. It reads every answer once, holding of each kept piece only
its days and one number a bar (13 bytes a bar), then reads again the answers it writes
from, some hundreds at a time: memory stays far under what the bars as rows would take.

What is written: Parquet parts of whole securities in id order, each row with the
lookup it came from, and beside them a manifest of every security. It is written whole
or not at all: a build that fails removes its own folder.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.bar_lookups_loader import (
    BarLookups,
    BarLookupsLoadError,
    load_bar_lookups,
)
from autonomous_trading_platform.application.services.bar_lookups_service import (
    Digests,
    bar_lookups_content_hash,
    part_digests,
)
from autonomous_trading_platform.application.services.daily_history_service import AS_TRADED
from autonomous_trading_platform.application.services.listed_companies_loader import (
    ListedCompaniesLoadError,
    load_listed_companies,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    FROM_THE_INDEX,
    FROM_TODAY,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.securities import (
    SECURITIES_LIFECYCLE,
    SECURITIES_SOURCE,
    BlockSettledBy,
    SecuritiesBuildResult,
    SecuritiesManifest,
    SecuritiesReport,
    SecuritiesSettings,
    Security,
    SecurityOwner,
    SecurityPiece,
    SharedBlock,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import SECURITIES_DATASET
from autonomous_trading_platform.storage.parquet.paths import get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import SECURITIES_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from autonomous_trading_platform.universe.services.index_constituents_service import (
    IndexConstituents,
    load_sp500_constituents,
)
from autonomous_trading_platform.universe.services.securities import (
    agreement,
    cut_stretches,
    fingerprints,
    group_pieces,
    month_anchors,
    traded_inside,
)

logger = get_logger(__name__)

# Rows a part of the output, at most: whole securities, so a part can be read alone.
PART_ROWS = 400_000
# A security with this many traded bars outside every owner's window is counted as worth
# a look (a wrong match, or two companies joined with no gap between them).
OUTSIDE_WORTH_A_LOOK = 20
_EPOCH = date(1970, 1, 1)
# What stands for "no count of trades" while rows are held as numbers.
_NO_COUNT = -1

# The first and the last day of a company's reports, or of a stay in the index, as days
# since 1970-01-01.
Window = tuple[int, int]
# A company and the window of its reports that keeps a piece: number, first day, last.
Claim = tuple[int, int, int]
Progress = Callable[[str], None]


def _number(value: Any) -> int:
    day = value.date() if isinstance(value, datetime) else value
    return int((day - _EPOCH).days)


def _day(number: int) -> date:
    return _EPOCH + timedelta(days=int(number))


@dataclass
class _Piece:
    """A kept piece of one answer: where it is, what it holds as numbers, who owns it."""

    symbol: str
    asof: date
    # The bar lookups part its answer is in, and its rows of the answer in day order.
    part: str
    first: int
    past: int
    days: np.ndarray
    prints: np.ndarray
    traded: np.ndarray
    anchors: np.ndarray
    # The companies it was kept for, each with the first and the last day of the reports
    # that keep it, and the stays in the index that keep it. No margin on either.
    claims: tuple[Claim, ...]
    stays: tuple[Window, ...]
    # It traded on the day its ticker was looked up: the ticker was in use that day, so
    # the provider's answer is one security's life and not a ticker's tape.
    line: bool
    # Its lookup is of one of the SEC's tickers of today.
    today: bool

    @property
    def ciks(self) -> tuple[int, ...]:
        return tuple(cik for cik, _, _ in self.claims)

    @property
    def in_index(self) -> bool:
        return bool(self.stays)

    @property
    def owned(self) -> tuple[Window, ...]:
        return (*((first, last) for _, first, last in self.claims), *self.stays)


# A security for the writing: its id, the pieces that give it bars (each with which of
# its bars it gives, the one that gives most first), and how many bars that is.
_Built = tuple[int, list[tuple[_Piece, np.ndarray]], int]


class SecuritiesRefused(Exception):
    """The securities cannot be made of what was asked for. ``found`` holds what was
    learned before the refusal (the list and the index the lookups name, the counts)."""

    def __init__(self, message: str, found: dict[str, Any]) -> None:
        super().__init__(message)
        self.found = dict(found)


@dataclass
class WorkedOut:
    """The securities of a bar lookups version, worked out and not written."""

    lookups: BarLookups
    manifest: SecuritiesManifest
    # For the writing: each security's id, the pieces that give it bars, its bars.
    built: list[_Built]
    report: SecuritiesReport


class _Answers:
    """One bar lookups part as arrays, and each ticker's rows in day order."""

    def __init__(self, table: pa.Table) -> None:
        encoded = table["symbol"].combine_chunks().dictionary_encode()
        codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
        self.sessions = np.asarray(
            table["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype="<i4"
        )
        self.closes = np.asarray(table["close"].to_numpy(zero_copy_only=False), dtype="<f8")
        self.volumes = np.asarray(table["volume"].to_numpy(zero_copy_only=False), dtype="<f8")
        self.counts = np.asarray(
            table["trade_count"].fill_null(_NO_COUNT).to_numpy(zero_copy_only=False), dtype="<i8"
        )
        self.rows: dict[str, np.ndarray] = {}
        if len(codes):
            held = encoded.dictionary.to_pylist()
            order = np.lexsort((self.sessions, codes))
            ordered = codes[order]
            edges = np.flatnonzero(ordered[1:] != ordered[:-1]) + 1
            firsts = np.concatenate(([0], edges)).tolist()
            pasts = np.concatenate((edges, [len(order)])).tolist()
            for first, past in zip(firsts, pasts, strict=True):
                self.rows[held[int(ordered[first])]] = order[first:past]


class SecuritiesService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        settings: SecuritiesSettings | None = None,
        constituents: IndexConstituents | None = None,
        part_rows: int = PART_ROWS,
    ) -> None:
        if part_rows < 1:
            raise ValueError("part_rows must be at least 1")
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._settings = settings or SecuritiesSettings()
        self._constituents = constituents
        self._part_rows = part_rows
        self._answers = ParquetBarLookupsRepository(base_path=self._base_path)
        self._repository = ParquetSecuritiesRepository(base_path=self._base_path)

    # ------------------------------------------------------------------ public

    def build(
        self,
        *,
        bar_lookups: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Progress | None = None,
    ) -> SecuritiesBuildResult:
        """Make the securities of ``bar_lookups`` and, unless ``plan_only``, write and
        register them. ``progress`` is told how far the build is, a line at a time."""
        say = progress or (lambda message: None)
        found: dict[str, Any] = {"bar_lookups": bar_lookups, "settings": self._settings}
        try:
            made = self.work_out(bar_lookups=bar_lookups, progress=say)
        except SecuritiesRefused as exc:
            return SecuritiesBuildResult(status="refused", errors=[str(exc)], **found, **exc.found)
        lookups, manifest, report = made.lookups, made.manifest, made.report
        found.update(
            listed_companies=manifest.listed_companies,
            index_name=manifest.index_name,
            report=report,
        )
        if plan_only:
            return SecuritiesBuildResult(status="planned", **found)

        version_id = generate_dataset_version(SECURITIES_DATASET.dataset_key)
        found["dataset_version_id"] = version_id
        try:
            manifest_text = manifest.model_dump_json()
            staged.write_plan(SECURITIES_DATASET, self._base_path, version_id, manifest_text)
            names = self._write(version_id, lookups.dataset_version_id, made.built, say)
            content_hash = self._read_back(version_id, names, manifest)
            found.update(parts=len(names), content_hash=content_hash)
            self._seal_and_register(
                version_id,
                names,
                manifest,
                manifest_text,
                content_hash=content_hash,
                now_utc=now_utc,
                report=report,
            )
        except Exception:
            # Written whole or not at all. Nothing was asked of anyone to make it, so
            # nothing is lost: the same command makes it again.
            shutil.rmtree(self._repository.version_root(version_id), ignore_errors=True)
            raise
        logger.info(
            "securities.created",
            extra={
                "dataset_version_id": version_id,
                "securities": report.securities,
                "bars": report.bars,
                "content_hash": content_hash,
            },
        )
        return SecuritiesBuildResult(status="created", **found)

    def work_out(self, *, bar_lookups: str, progress: Progress | None = None) -> WorkedOut:
        """The securities of ``bar_lookups``, worked out in memory: nothing is written
        and nothing registered. Raises SecuritiesRefused when they cannot be made."""
        say = progress or (lambda message: None)
        found: dict[str, Any] = {}
        try:
            lookups = load_bar_lookups(self._session, bar_lookups, base_path=self._base_path)
        except BarLookupsLoadError as exc:
            raise SecuritiesRefused(str(exc), found) from exc
        plan = lookups.plan
        found.update(listed_companies=plan.listed_companies, index_name=plan.index_name)
        if plan.adjustment != AS_TRADED:
            # Two lookups of one security hold the same close and volume only as traded:
            # restated, they differ with every action the provider knows of.
            raise SecuritiesRefused(
                f"bar lookups {bar_lookups} hold restated prices ({plan.adjustment!r}); "
                "securities are made of bars as traded",
                found,
            )
        try:
            listed = load_listed_companies(
                self._session, plan.listed_companies, base_path=self._base_path
            )
        except ListedCompaniesLoadError as exc:
            raise SecuritiesRefused(str(exc), found) from exc
        if listed.content_hash != plan.listed_companies_content_hash:
            raise SecuritiesRefused(
                f"listed companies {plan.listed_companies} is not the list the bar lookups were "
                "planned from (another content hash)",
                found,
            )
        constituents = self._constituents or load_sp500_constituents()
        if constituents.index_name != plan.index_name:
            raise SecuritiesRefused(
                f"the bar lookups were planned with the index {plan.index_name!r}, and the "
                f"index here is {constituents.index_name!r}",
                found,
            )
        reports = company_reports(listed.frame)
        under = ticker_reports(listed.frame)
        members = {
            symbol: [
                (_number(spell.start), _number(spell.end if spell.end is not None else plan.end))
                for spell in spells
            ]
            for symbol, spells in constituents.spells_between(plan.start, plan.end).items()
        }

        report = SecuritiesReport(lookups=len(plan.lookups))
        try:
            pieces = self._read(lookups, reports, under, members, report, say)
        except (FileNotFoundError, ValueError) as exc:
            raise SecuritiesRefused(str(exc), found) from exc
        say(f"{report.pieces_kept} of {report.pieces} pieces kept; making securities of them")
        manifest, built = self._make(lookups, pieces, report)
        found["report"] = report
        if not manifest.securities:
            raise SecuritiesRefused(
                "no piece of any answer is a company's: there is no security", found
            )
        return WorkedOut(lookups=lookups, manifest=manifest, built=built, report=report)

    # ---------------------------------------------------- the cut and the keeping

    def _read(
        self,
        lookups: BarLookups,
        reports: dict[int, Window],
        under: dict[tuple[str, int], Window],
        members: dict[str, list[Window]],
        report: SecuritiesReport,
        say: Progress,
    ) -> list[_Piece]:
        """Every answer read once: cut, and the pieces that are a company's kept, in
        ticker, then lookup day, then position order. Raises ValueError when the files
        are not the ones registered."""
        plan = lookups.plan
        settings = self._settings
        by_key = {(lookup.symbol, lookup.asof): lookup for lookup in plan.lookups}
        digests: Digests = {}
        pieces: list[_Piece] = []
        index_asked: set[str] = set()
        index_kept: set[str] = set()
        for number, part in enumerate(plan.parts, start=1):
            asked_on = _number(part.asof)
            table = self._answers.read_part(lookups.dataset_version_id, part.name)
            digests.update(part_digests(table, part).digests)
            held = _Answers(table)
            report.bars_read += table.num_rows
            for symbol in part.symbols:
                lookup = by_key.get((symbol, part.asof))
                if lookup is None:
                    raise ValueError(
                        f"part {part.name} holds {symbol}, which the plan does not look up on "
                        f"{part.asof}"
                    )
                of_index = FROM_THE_INDEX in lookup.sources
                of_today = FROM_TODAY in lookup.sources
                if of_index:
                    index_asked.add(symbol)
                rows = held.rows.get(symbol)
                if rows is None:
                    continue
                report.lookups_with_bars += 1
                days, closes, volumes = held.sessions[rows], held.closes[rows], held.volumes[rows]
                kept = 0
                for first, past in cut_stretches(
                    days, volumes, settings.cut_run, settings.hole_days
                ):
                    report.pieces += 1
                    piece_days, piece_volumes = days[first:past], volumes[first:past]
                    claims: list[Claim] = []
                    for cik in lookup.ciks:
                        # The reports the company filed under this ticker. A ticker of
                        # the SEC's list of today is the company's on the SEC's word,
                        # whatever its files are named by: all its reports.
                        window = (
                            reports.get(cik)
                            if of_today
                            else under.get((symbol, cik), reports.get(cik))
                        )
                        if window is not None and self._keeps(piece_days, piece_volumes, window):
                            claims.append((cik, *window))
                    stays = [
                        window
                        for window in (members.get(symbol, ()) if of_index else ())
                        if self._keeps(piece_days, piece_volumes, window)
                    ]
                    if not claims and not stays:
                        continue
                    kept += 1
                    if stays:
                        index_kept.add(symbol)
                    prints = fingerprints(piece_days, closes[first:past], piece_volumes)
                    traded = piece_volumes > 0
                    pieces.append(
                        _Piece(
                            symbol=symbol,
                            asof=part.asof,
                            part=part.name,
                            first=first,
                            past=past,
                            # A copy: a view would keep the whole answer in memory.
                            days=piece_days.copy(),
                            prints=prints,
                            traded=traded,
                            anchors=month_anchors(piece_days, piece_volumes, prints),
                            claims=tuple(claims),
                            stays=tuple(stays),
                            line=_traded_on(piece_days, traded, asked_on),
                            today=of_today,
                        )
                    )
                report.pieces_kept += kept
                report.lookups_left_out += 1 if kept == 0 else 0
            if number % 500 == 0 or number == len(plan.parts):
                say(f"read {number} of {len(plan.parts)} parts; {len(pieces)} pieces kept")
        if bar_lookups_content_hash(digests) != lookups.content_hash:
            raise ValueError(
                f"bar lookups {lookups.dataset_version_id}: the files do not match their "
                "registration (another content hash)"
            )
        report.pieces_left_out = report.pieces - report.pieces_kept
        report.index_tickers = len(index_asked)
        report.index_tickers_kept = len(index_kept)
        pieces.sort(key=lambda piece: (piece.symbol, piece.asof, piece.first))
        return pieces

    def _keeps(self, days: np.ndarray, volumes: np.ndarray, window: Window) -> bool:
        settings = self._settings
        inside = traded_inside(
            days, volumes, window[0] - settings.lead_days, window[1] + settings.slack_days
        )
        return inside >= settings.inside

    # ------------------------------------------------------------ the making one

    def _make(
        self, lookups: BarLookups, pieces: list[_Piece], report: SecuritiesReport
    ) -> tuple[SecuritiesManifest, list[_Built]]:
        """The securities of the kept pieces: the manifest, and for the writing each
        security's id, the pieces that give it bars (each with which of its bars) and how
        many bars that is."""
        settings = self._settings
        made_one = 0

        def same(a: int, b: int) -> bool:
            nonlocal made_one
            shared, agree = agreement(
                pieces[a].days, pieces[a].prints, pieces[b].days, pieces[b].prints
            )
            verdict = shared > 0 and agree >= settings.agreement * shared
            made_one += 1 if verdict else 0
            return verdict

        groups, apart = group_pieces([piece.anchors for piece in pieces], same)
        report.pairs_made_one = made_one
        of_group: dict[int, list[_Piece]] = {}
        for number, group in enumerate(groups):
            of_group.setdefault(group, []).append(pieces[number])
        # Numbered in the order of each one's first piece: ticker, then lookup day.
        ids = {group: number for number, group in enumerate(sorted(of_group), start=1)}

        # Where two securities share only a block: whose the days are.
        dropped: dict[int, np.ndarray] = {}
        blocks: list[SharedBlock] = []
        contested = sorted({group for pair in apart for group in pair})
        whole = {group: _assemble(of_group[group]) for group in contested}
        lined = {group: _line_prints(of_group[group]) for group in contested}
        for low, high in apart:
            days_low, prints_low = whole[low][0], whole[low][1]
            block = np.intersect1d(prints_low, whole[high][1], assume_unique=True)
            if len(block) == 0:
                continue
            block_days = days_low[np.isin(prints_low, block)]
            sides = (low, high)
            by_line = [
                len(lined[side]) > 0
                and float(np.isin(block, lined[side]).mean()) >= settings.agreement
                for side in sides
            ]
            inside = [_inside(block_days, _owned(of_group[side])) for side in sides]
            held = [len(whole[side][0]) for side in sides]
            settled: BlockSettledBy
            if by_line[0] != by_line[1]:
                settled, keeps = "line", 0 if by_line[0] else 1
            elif inside[0] != inside[1]:
                settled, keeps = "reports", 0 if inside[0] > inside[1] else 1
            elif held[0] != held[1]:
                settled, keeps = "bars", 0 if held[0] > held[1] else 1
            else:
                settled, keeps = "number", 0
            keeper, loser = sides[keeps], sides[1 - keeps]
            dropped[loser] = np.union1d(dropped.get(loser, block_days[:0]), block_days)
            report.shared_blocks_by_line += 1 if settled == "line" else 0
            report.shared_blocks_by_reports += 1 if settled == "reports" else 0
            report.shared_blocks_by_bars += 1 if settled == "bars" else 0
            report.shared_blocks_tied += 1 if settled == "number" else 0
            blocks.append(
                SharedBlock(
                    kept_by=ids[keeper],
                    taken_from=ids[loser],
                    days=len(block_days),
                    first_day=_day(block_days[0]),
                    last_day=_day(block_days[-1]),
                    settled_by=settled,
                    kept_by_inside=inside[keeps],
                    taken_from_inside=inside[1 - keeps],
                )
            )
        del lined

        securities: list[Security] = []
        left_out: list[int] = []
        built: list[_Built] = []
        last_week = _number(lookups.plan.end) - 7
        for group in sorted(of_group):
            members = of_group[group]
            lost = dropped.get(group)
            days, _, traded, giving = _assemble(members, lost)
            claims = sorted({claim for piece in members for claim in piece.claims})
            stays = sorted({stay for piece in members for stay in piece.stays})
            if lost is not None:
                report.bars_taken_out += len(whole[group][0]) - len(days)
                # What is left has to be some owner's still, by the keeping's own rule.
                claims = [claim for claim in claims if self._keeps(days, traded, claim[1:])]
                stays = [stay for stay in stays if self._keeps(days, traded, stay)]
            if not giving or not (claims or stays):
                left_out.append(ids[group])
                report.bars_left_out += len(days)
                continue
            wide = [
                (first - settings.lead_days, last + settings.slack_days)
                for first, last in [*(claim[1:] for claim in claims), *stays]
            ]
            outside = int(np.count_nonzero(traded & ~_within(days, wide)))
            reported: dict[int, Window] = {}
            for cik, first, last in claims:
                known = reported.get(cik, (first, last))
                reported[cik] = (min(known[0], first), max(known[1], last))
            ciks = sorted(reported)
            in_index = bool(stays)
            lines = sum(1 for piece in members if piece.line)
            # The SEC's list of today names a company for a ticker it still trades under.
            named = sorted(
                {
                    cik
                    for piece in members
                    if piece.today and int(piece.days[-1]) >= last_week
                    for cik in piece.ciks
                }
                & set(ciks)
            )
            given: list[SecurityPiece] = []
            for piece, take in giving:
                taken = piece.days[take]
                given.append(
                    SecurityPiece(
                        symbol=piece.symbol,
                        asof=piece.asof,
                        first_session=_day(taken[0]),
                        last_session=_day(taken[-1]),
                        bars=len(taken),
                    )
                )
            securities.append(
                Security(
                    security_id=ids[group],
                    pieces=given,
                    ciks=ciks,
                    owners=[
                        SecurityOwner(cik=cik, first_filed=_day(first), last_filed=_day(last))
                        for cik, (first, last) in sorted(reported.items())
                    ],
                    named_today=named,
                    lines=lines,
                    in_index=in_index,
                    first_session=_day(days[0]),
                    last_session=_day(days[-1]),
                    bars=len(days),
                    traded_bars=int(np.count_nonzero(traded)),
                    traded_outside=outside,
                )
            )
            built.append((ids[group], giving, len(days)))
            report.securities_of_several_lookups += (
                1 if len({(piece.symbol, piece.asof) for piece in members}) > 1 else 0
            )
            report.securities_of_several_companies += 1 if len(ciks) > 1 else 0
            report.securities_of_the_index_alone += 1 if in_index and not ciks else 0
            report.securities_with_a_line += 1 if lines else 0
            report.securities_at_the_end += 1 if int(days[-1]) >= last_week else 0
            report.securities_named_today += 1 if named else 0
            if outside >= OUTSIDE_WORTH_A_LOOK:
                report.securities_with_bars_outside += 1
                report.traded_bars_outside += outside
        del whole

        report.shared_blocks = len(blocks)
        report.securities_left_out = len(left_out)
        report.securities = len(securities)
        report.bars = sum(security.bars for security in securities)
        report.traded_bars = sum(security.traded_bars for security in securities)
        if securities:
            report.first_session = min(security.first_session for security in securities)
            report.last_session = max(security.last_session for security in securities)
        plan = lookups.plan
        manifest = SecuritiesManifest(
            bar_lookups=lookups.dataset_version_id,
            bar_lookups_content_hash=lookups.content_hash,
            listed_companies=plan.listed_companies,
            index_name=plan.index_name,
            start=plan.start,
            end=plan.end,
            settings=settings,
            securities=securities,
            shared_blocks=blocks,
            left_out=left_out,
        )
        return manifest, built

    # ----------------------------------------------------------------- the writing

    def _write(
        self,
        version_id: str,
        answers_version: str,
        built: list[_Built],
        say: Progress,
    ) -> list[str]:
        """The securities written in id order, whole securities a part. Returns the
        parts' names."""
        chunks: list[list[_Built]] = [[]]
        rows = 0
        for security in built:
            if chunks[-1] and rows + security[2] > self._part_rows:
                chunks.append([])
                rows = 0
            chunks[-1].append(security)
            rows += security[2]
        names: list[str] = []
        for number, chunk in enumerate(chunks, start=1):
            name = f"securities-{number:05d}"
            staged.write_part(
                self._chunk_table(answers_version, chunk),
                SECURITIES_DATASET,
                self._base_path,
                version_id,
                name,
            )
            names.append(name)
            say(f"wrote part {number} of {len(chunks)}: {len(chunk)} securities")
        return names

    def _chunk_table(self, answers_version: str, chunk: list[_Built]) -> pa.Table:
        """One part's rows. Each answer the chunk takes from is read once; of it only
        the rows taken are held."""
        needed: dict[str, list[tuple[_Piece, np.ndarray]]] = {}
        for _, giving, _ in chunk:
            for piece, take in giving:
                needed.setdefault(piece.part, []).append((piece, take))
        got: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        for part_name in sorted(needed):
            held = _Answers(self._answers.read_part(answers_version, part_name))
            for piece, take in needed[part_name]:
                rows = held.rows.get(piece.symbol)
                taken = (
                    None
                    if rows is None or len(rows) < piece.past
                    else rows[piece.first : piece.past][take]
                )
                if taken is None or not np.array_equal(held.sessions[taken], piece.days[take]):
                    raise ValueError(
                        f"bar lookups {answers_version}, part {part_name}: {piece.symbol} "
                        "changed while the securities were being made"
                    )
                got[id(piece)] = (
                    held.sessions[taken],
                    held.closes[taken],
                    held.volumes[taken],
                    held.counts[taken],
                )

        ids: list[np.ndarray] = []
        symbols: list[str] = []
        asofs: list[np.ndarray] = []
        columns: tuple[list[np.ndarray], ...] = ([], [], [], [])
        for security_id, giving, _ in chunk:
            parts = [got[id(piece)] for piece, _ in giving]
            source = np.concatenate(
                [np.full(len(held[0]), number, dtype=np.int64) for number, held in enumerate(parts)]
            )
            order = np.argsort(np.concatenate([held[0] for held in parts]), kind="stable")
            for column, store in enumerate(columns):
                store.append(np.concatenate([held[column] for held in parts])[order])
            source = source[order]
            ids.append(np.full(len(order), security_id, dtype=np.int32))
            symbols.extend(giving[number][0].symbol for number in source.tolist())
            asofs.append(
                np.array([_number(piece.asof) for piece, _ in giving], dtype=np.int32)[source]
            )
        counts = np.concatenate(columns[3])
        return pa.Table.from_arrays(
            [
                pa.array(np.concatenate(ids), type=pa.int32()),
                pa.array(symbols, type=pa.string()),
                pa.array(np.concatenate(asofs), type=pa.int32()).cast(pa.date32()),
                pa.array(np.concatenate(columns[0]), type=pa.int32()).cast(pa.date32()),
                pa.array(np.concatenate(columns[1]), type=pa.float64()),
                pa.array(np.concatenate(columns[2]), type=pa.float64()),
                pa.array(counts, type=pa.int64(), mask=counts == _NO_COUNT),
            ],
            schema=SECURITIES_SCHEMA,
        )

    def _read_back(self, version_id: str, names: list[str], manifest: SecuritiesManifest) -> str:
        """Every part read from disk as it was written: the content hash of the whole.
        Raises ValueError when the parts do not hold what the manifest says."""
        digests: dict[int, str] = {}
        rows = 0
        for name in names:
            table = self._repository.read_part(version_id, name)
            found = security_digests(table)
            again = sorted(set(found) & set(digests))
            if again:
                raise ValueError(f"securities {version_id}: security {again[0]} is in two parts")
            digests.update(found)
            rows += table.num_rows
        expected = {security.security_id: security.bars for security in manifest.securities}
        if set(digests) != set(expected) or rows != sum(expected.values()):
            raise ValueError(
                f"securities {version_id}: the parts hold {len(digests)} securities and {rows} "
                f"rows, the manifest {len(expected)} and {sum(expected.values())}; nothing is "
                "registered"
            )
        return securities_content_hash(digests)

    def _seal_and_register(
        self,
        version_id: str,
        names: list[str],
        manifest: SecuritiesManifest,
        manifest_text: str,
        *,
        content_hash: str,
        now_utc: datetime,
        report: SecuritiesReport,
    ) -> None:
        files = [
            (path, compute_file_checksum(path))
            for path in (self._repository.part_path(version_id, name) for name in names)
        ]
        staged.seal(
            SECURITIES_DATASET,
            self._base_path,
            version_id,
            row_count=report.bars,
            checksum=content_hash,
        )
        # The version row before any checksum row: ``checksums`` references it.
        DatasetRegistrationService(session=self._session).register(
            DatasetVersion(
                dataset_version_id=version_id,
                dataset_name=SECURITIES_DATASET.dataset_key,
                created_at=now_utc,
                source=SECURITIES_SOURCE,
                # Both true of these rows: prices as traded, one bar a day.
                price_basis=PriceBasis.RAW,
                interval=BarInterval.ONE_DAY,
                schema_version=SECURITIES_DATASET.schema_version,
                symbol_coverage=report.securities,
                date_coverage_start=manifest.start,
                date_coverage_end=manifest.end,
                validation_status="validated",
                checksum=staged.aggregate_checksum(files),
                source_manifest={
                    "pipeline": SECURITIES_SOURCE,
                    "bar_lookups": manifest.bar_lookups,
                    "listed_companies": manifest.listed_companies,
                },
                metadata_json={
                    "dataset_lifecycle": SECURITIES_LIFECYCLE,
                    "content_hash": content_hash,
                    "bar_lookups": manifest.bar_lookups,
                    "bar_lookups_content_hash": manifest.bar_lookups_content_hash,
                    "listed_companies": manifest.listed_companies,
                    "index": manifest.index_name,
                    "settings": manifest.settings.model_dump(mode="json"),
                    "manifest_sha256": hashlib.sha256(manifest_text.encode("utf-8")).hexdigest(),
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


# ------------------------------------------------------------------ arithmetic


def company_reports(frame: Any) -> dict[int, Window]:
    """Each company's first and last report day, from a company list's rows."""
    grouped = frame.groupby("cik")
    first = grouped["company_first_filed"].min()
    last = grouped["company_last_filed"].max()
    return {int(cik): (_number(first[cik]), _number(last[cik])) for cik in first.index}


def ticker_reports(frame: Any) -> dict[tuple[str, int], Window]:
    """The first and the last day a company filed a report under a ticker, from a
    company list's rows."""
    found: dict[tuple[str, int], Window] = {}
    for symbol, cik, first, last in zip(
        frame["symbol"], frame["cik"], frame["first_filed"], frame["last_filed"], strict=True
    ):
        key, window = (str(symbol), int(cik)), (_number(first), _number(last))
        known = found.get(key, window)
        found[key] = (min(known[0], window[0]), max(known[1], window[1]))
    return found


def _traded_on(days: np.ndarray, traded: np.ndarray, day: int) -> bool:
    """Whether a piece holds a traded bar on ``day``."""
    at = int(np.searchsorted(days, day))
    return at < len(days) and int(days[at]) == day and bool(traded[at])


def _line_prints(members: Sequence[_Piece]) -> np.ndarray:
    """Every bar a line among ``members`` holds, as numbers."""
    lines = [piece.prints for piece in members if piece.line]
    return np.unique(np.concatenate(lines)) if lines else np.empty(0, dtype=np.uint64)


def _owned(members: Sequence[_Piece]) -> list[Window]:
    return sorted({window for piece in members for window in piece.owned})


def _within(days: np.ndarray, windows: Sequence[Window]) -> np.ndarray:
    """Which of ``days`` lie in any of ``windows``, both ends included."""
    inside = np.zeros(len(days), dtype=bool)
    for first, last in windows:
        inside |= (days >= first) & (days <= last)
    return inside


def _inside(days: np.ndarray, windows: Sequence[Window]) -> int:
    return int(np.count_nonzero(_within(days, windows)))


def _assemble(
    members: Sequence[_Piece], dropped: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[_Piece, np.ndarray]]]:
    """A security's bars from its pieces: its days, each bar's number and whether it
    traded, in day order, and the pieces that give a bar, the one that gives most first.

    The piece with most bars gives all of its own; each next one gives the days no
    piece before it gave (of two lookups that returned one day, the larger answer's bar
    stands). ``dropped``: days the security does not keep. Each giving piece comes with
    which of its bars are taken; nothing is changed on the pieces.
    """
    ordered = sorted(
        members,
        key=lambda piece: (-len(piece.days), -piece.asof.toordinal(), piece.symbol, piece.first),
    )
    blocked = np.empty(0, dtype="<i4") if dropped is None else np.asarray(dropped, dtype="<i4")
    giving: list[tuple[_Piece, np.ndarray]] = []
    for piece in ordered:
        take = ~np.isin(piece.days, blocked)
        if take.any():
            giving.append((piece, take))
            blocked = np.union1d(blocked, piece.days[take])
    if not giving:
        return (
            np.empty(0, dtype="<i4"),
            np.empty(0, dtype=np.uint64),
            np.empty(0, dtype=bool),
            [],
        )
    days = np.concatenate([piece.days[take] for piece, take in giving])
    order = np.argsort(days, kind="stable")
    prints = np.concatenate([piece.prints[take] for piece, take in giving])[order]
    traded = np.concatenate([piece.traded[take] for piece, take in giving])[order]
    return days[order], prints, traded, giving


def security_digests(table: pa.Table) -> dict[int, str]:
    """sha256 of each security in a part: its bars in day order and the lookup each came
    from. Raises ValueError when a security's rows are not together or not in day
    order."""
    ids = np.asarray(table["security_id"].to_numpy(zero_copy_only=False), dtype="<i4")
    if len(ids) == 0:
        return {}
    encoded = table["symbol"].combine_chunks().dictionary_encode()
    held = encoded.dictionary.to_pylist()
    codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
    asofs = np.asarray(table["asof"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype="<i4")
    sessions = np.asarray(
        table["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype="<i4"
    )
    closes = np.asarray(table["close"].to_numpy(zero_copy_only=False), dtype="<f8")
    volumes = np.asarray(table["volume"].to_numpy(zero_copy_only=False), dtype="<f8")
    counts = np.asarray(
        table["trade_count"].fill_null(_NO_COUNT).to_numpy(zero_copy_only=False), dtype="<i8"
    )
    new_security = ids[1:] != ids[:-1]
    if bool(np.any(~new_security & (sessions[1:] <= sessions[:-1]))):
        raise ValueError("a security's rows are not in day order")
    # A run: rows running of one security that came from one lookup.
    new_run = new_security | (codes[1:] != codes[:-1]) | (asofs[1:] != asofs[:-1])
    runs = np.concatenate(([0], np.flatnonzero(new_run) + 1, [len(ids)]))
    firsts = np.concatenate(([0], np.flatnonzero(new_security) + 1)).tolist()
    pasts = [*firsts[1:], len(ids)]
    found: dict[int, str] = {}
    for first, past in zip(firsts, pasts, strict=True):
        security_id = int(ids[first])
        if security_id in found:
            raise ValueError(f"the rows of security {security_id} are not together")
        digest = hashlib.sha256()
        digest.update(f"{security_id}|{past - first}\n".encode())
        inside = runs[np.searchsorted(runs, first) : np.searchsorted(runs, past) + 1].tolist()
        for at, until in zip(inside[:-1], inside[1:], strict=True):
            digest.update(f"{held[int(codes[at])]}|{_day(asofs[at])}|{until - at}\n".encode())
        digest.update(sessions[first:past].tobytes())
        digest.update(closes[first:past].tobytes())
        digest.update(volumes[first:past].tobytes())
        digest.update(counts[first:past].tobytes())
        found[security_id] = digest.hexdigest()
    return found


def securities_content_hash(digests: dict[int, str]) -> str:
    """sha256 over every security's digest in id order. Two builds that hold the same
    securities give the same value whatever their version ids and however the
    securities were shared out between parts."""
    whole = hashlib.sha256()
    for security_id in sorted(digests):
        whole.update(f"{security_id}|{digests[security_id]}\n".encode())
    return whole.hexdigest()
