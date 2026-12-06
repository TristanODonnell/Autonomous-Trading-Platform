"""The adjusted bars of a bar-lookups version, held whole and met by lookup and day.

A security's bar meets its adjusted bar by its own lookup: the same ticker, the same
day asked, the same session. Two builds read the adjusted bars so (the security
dividends and the security adjusted bars), and both read them here, so a bar meets the
same adjusted bar in both.

Every part is read once and held against the version's registration: the content hash
of the whole is worked out again from what was read.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pyarrow as pa

from autonomous_trading_platform.application.services.bar_lookups_loader import BarLookups
from autonomous_trading_platform.application.services.bar_lookups_service import (
    Digests,
    bar_lookups_content_hash,
    part_digests,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)

Progress = Callable[[str], None]

_S32, _S16 = np.uint64(32), np.uint64(16)
# The number of a ticker the adjusted bars do not hold: no key is made of it.
_NO_TICKER = np.uint64(2**31 - 1)
# A lookup's number: its ticker's number, then the day it was asked for.
LOOKUP_DAY_BITS = 16


@dataclass(frozen=True, eq=False)
class AdjustedByLookup:
    """Every adjusted bar of a version: its key (ticker, day asked, session, as one
    number) in rising order, and its close; its volume too when asked for."""

    keys: np.ndarray
    closes: np.ndarray
    volumes: np.ndarray | None
    symbol_ids: dict[str, int]

    def lookups(self, table: pa.Table) -> np.ndarray:
        """A number for the lookup each row of ``table`` (``symbol``, ``asof``) came
        from: the same number for the same ticker and day asked."""
        encoded = table["symbol"].combine_chunks().dictionary_encode()
        codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
        ids = np.array(
            [
                np.uint64(self.symbol_ids[symbol]) if symbol in self.symbol_ids else _NO_TICKER
                for symbol in encoded.dictionary.to_pylist()
            ],
            dtype=np.uint64,
        )
        symbol = ids[codes] if len(codes) else np.empty(0, dtype=np.uint64)
        asof = np.asarray(
            table["asof"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.uint64
        )
        numbers: np.ndarray = (symbol.astype(np.int64) << LOOKUP_DAY_BITS) | asof.astype(np.int64)
        return numbers

    def meet(self, lookups: np.ndarray, sessions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Where each bar's adjusted bar is, and whether it has one."""
        key = (lookups.astype(np.uint64) << _S16) | sessions.astype(np.uint64)
        at = np.minimum(np.searchsorted(self.keys, key), max(len(self.keys) - 1, 0))
        met = self.keys[at] == key if len(self.keys) else np.zeros(len(key), dtype=bool)
        return at, met

    def closes_of(self, lookups: np.ndarray, sessions: np.ndarray) -> np.ndarray:
        """Each bar's adjusted close; not a number where its lookup gave none that day."""
        at, met = self.meet(lookups, sessions)
        found: np.ndarray = np.where(met, self.closes[at] if len(self.keys) else np.nan, np.nan)
        return found

    def volumes_of(self, lookups: np.ndarray, sessions: np.ndarray) -> np.ndarray:
        if self.volumes is None:
            raise ValueError("the adjusted volumes were not read")
        at, met = self.meet(lookups, sessions)
        found: np.ndarray = np.where(met, self.volumes[at] if len(self.keys) else np.nan, np.nan)
        return found

    def close_of(self, lookup: int, day: int) -> float:
        """The adjusted close one lookup gave for one day; not a number where none."""
        found = self.closes_of(np.array([lookup], dtype=np.int64), np.array([day], dtype=np.int64))
        return float(found[0])


def read_adjusted_by_lookup(
    repository: ParquetBarLookupsRepository,
    held: BarLookups,
    say: Progress,
    *,
    volumes: bool = False,
) -> AdjustedByLookup:
    """Every part of the adjusted bars ``held``, read once.

    Raises ValueError when the files do not hold what the version was registered with.
    """
    version, plan = held.dataset_version_id, held.plan
    symbol_ids: dict[str, int] = {}
    keys_held: list[np.ndarray] = []
    closes_held: list[np.ndarray] = []
    volumes_held: list[np.ndarray] = []
    digests: Digests = {}
    for count, part in enumerate(plan.parts, start=1):
        read = repository.read_part(version, part.name)
        digests.update(part_digests(read, part).digests)
        if read.num_rows:
            encoded = read["symbol"].combine_chunks().dictionary_encode()
            codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
            ids = np.array(
                [
                    symbol_ids.setdefault(symbol, len(symbol_ids))
                    for symbol in encoded.dictionary.to_pylist()
                ],
                dtype=np.uint64,
            )
            asof = np.asarray(
                read["asof"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.uint64
            )
            sessions = np.asarray(
                read["session"].cast(pa.int32()).to_numpy(zero_copy_only=False),
                dtype=np.uint64,
            )
            keys_held.append((ids[codes] << _S32) | (asof << _S16) | sessions)
            closes_held.append(
                np.asarray(read["close"].to_numpy(zero_copy_only=False), dtype=np.float64)
            )
            if volumes:
                volumes_held.append(
                    np.asarray(read["volume"].to_numpy(zero_copy_only=False), dtype=np.float64)
                )
        if count % 500 == 0 or count == len(plan.parts):
            say(f"read {count} of {len(plan.parts)} parts of adjusted bars")
    if bar_lookups_content_hash(digests) != held.content_hash:
        raise ValueError(
            f"bar lookups {version}: the files do not match their registration "
            "(another content hash)"
        )
    keys = np.concatenate(keys_held) if keys_held else np.empty(0, dtype=np.uint64)
    order = np.argsort(keys, kind="stable")
    closes = (np.concatenate(closes_held) if closes_held else np.empty(0))[order]
    del closes_held
    shares: np.ndarray | None = None
    if volumes:
        shares = (np.concatenate(volumes_held) if volumes_held else np.empty(0))[order]
        del volumes_held
    return AdjustedByLookup(keys=keys[order], closes=closes, volumes=shares, symbol_ids=symbol_ids)
