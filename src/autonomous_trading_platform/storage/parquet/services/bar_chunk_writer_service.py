from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow.parquet as pq

from autonomous_trading_platform.contracts.market.market_bar import MarketBar
from autonomous_trading_platform.storage.parquet.atomic import (
    write_parquet_atomically,
    write_text_atomically,
)
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.mappers import bars_to_arrow
from autonomous_trading_platform.storage.parquet.paths import (
    dataset_version_root,
    exchange_date,
    partition_file_path,
)


class BarChunkWriterService:
    def __init__(self, base_path: str = "data") -> None:
        self.base_path = Path(base_path)

    def write_backfill_chunk(
        self,
        *,
        bars: list[MarketBar],
        dataset_version: str,
        symbol: str,
        bar_date: date,
    ) -> None:
        root = dataset_version_root(
            self.base_path,
            RAW_BARS_DATASET,
            dataset_version,
        )

        root.mkdir(parents=True, exist_ok=True)

        metadata_path = root / "_metadata.json"

        metadata = {
            "dataset_version": dataset_version,
            "dataset": "raw_bars",
            "last_updated_at": datetime.now(UTC).isoformat(),
        }

        write_text_atomically(metadata_path, json.dumps(metadata, indent=2))

        if not bars:
            return

        # A bar is filed under its own exchange month (backlog [6.5 #8]). The backfill
        # groups by UTC date, and ``bar_date`` is that date: the same month for every
        # regular-session bar, the month after for an evening bar on a month's last day.
        by_month: dict[tuple[int, int], list[MarketBar]] = {}
        for bar in bars:
            day = exchange_date(bar.timestamp)
            by_month.setdefault((day.year, day.month), []).append(bar)
        for (year, month), month_bars in sorted(by_month.items()):
            self._merge_into_month_file(
                bars=month_bars,
                dataset_version=dataset_version,
                symbol=symbol,
                year=year,
                month=month,
            )

    def _merge_into_month_file(
        self,
        *,
        bars: list[MarketBar],
        dataset_version: str,
        symbol: str,
        year: int,
        month: int,
    ) -> None:
        table = bars_to_arrow(bars)

        output_path = partition_file_path(
            base_path=self.base_path,
            dataset=RAW_BARS_DATASET,
            dataset_version=dataset_version,
            partitions={
                "symbol": symbol,
                "year": f"{year:04d}",
                "month": f"{month:02d}",
            },
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_path.exists():
            # Merge incoming bars with existing partition data, deduplicating by bar_id.
            # Required for incremental daily ingestion: each day's bars share a month
            # partition file, so we accumulate rather than overwrite.
            import pyarrow as pa

            existing = pq.ParquetFile(output_path).read()
            combined = pa.concat_tables([existing, table])
            # Deduplicate: keep last occurrence per bar_id (new data wins on re-ingest)
            bar_ids = combined.column("bar_id").to_pylist()
            seen: dict[str, int] = {}
            for i, bid in enumerate(bar_ids):
                seen[bid] = i
            keep_indices = sorted(seen.values())
            table = combined.take(keep_indices)

        # Never in place (backlog [6.5 #4]): the month's earlier days are in this file,
        # and a write that dies part-way would leave a truncated file under its name.
        write_parquet_atomically(table, output_path)
