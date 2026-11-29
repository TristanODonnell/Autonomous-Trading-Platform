"""Load a daily history by its dataset version id.

A screen names the bars it ran on by version id; there is no "newest history" here on
purpose. The registration row and the file are read together and must agree: the content
hash stored at build is computed again from the file. A file that was replaced, cut
short or copied under another version id is refused, not trusted.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.daily_history_service import (
    daily_history_content_hash,
)
from autonomous_trading_platform.contracts.runtime.daily_history import DAILY_HISTORY_LIFECYCLE
from autonomous_trading_platform.storage.parquet.datasets import DAILY_HISTORY_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_daily_history_repository import (
    ParquetDailyHistoryRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class DailyHistoryLoadError(RuntimeError):
    """The version is not a usable daily history; nothing is returned."""


@dataclass(frozen=True)
class DailyHistory:
    dataset_version_id: str
    # The window the bars were asked for, both days included.
    first_day: date
    last_day: date
    feed: str | None
    index_name: str | None
    content_hash: str
    # One row per ticker per day: symbol, session, close, volume, trade_count,
    # adjusted_close, adjusted_volume, asof.
    frame: pd.DataFrame

    @property
    def symbols(self) -> list[str]:
        return sorted(self.frame["symbol"].unique().tolist())


def load_daily_history(
    session: Session, dataset_version_id: str, *, base_path: str | Path | None = None
) -> DailyHistory:
    """The history registered as ``dataset_version_id``, checked against its file.

    Raises DailyHistoryLoadError when the version is not registered, is not a validated
    daily history, has no file under the data root, or its file does not match what was
    registered.
    """
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(dataset_version_id)
    if row is None:
        raise DailyHistoryLoadError(
            f"dataset version {dataset_version_id} is not registered in this database"
        )
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    if (
        row.dataset_name != DAILY_HISTORY_DATASET.dataset_key
        or metadata.get("dataset_lifecycle") != DAILY_HISTORY_LIFECYCLE
    ):
        raise DailyHistoryLoadError(
            f"dataset version {dataset_version_id} is a {row.dataset_name} version, not a "
            "daily history"
        )
    if row.validation_status != "validated":
        raise DailyHistoryLoadError(
            f"daily history {dataset_version_id} is registered as "
            f"{row.validation_status!r}, not validated"
        )
    registered_hash = metadata.get("content_hash")
    if (
        not isinstance(registered_hash, str)
        or row.date_coverage_start is None
        or row.date_coverage_end is None
    ):
        raise DailyHistoryLoadError(
            f"daily history {dataset_version_id} is registered without its window or its "
            "content hash"
        )

    try:
        table = ParquetDailyHistoryRepository(base_path=base_path).read_table(dataset_version_id)
    except (FileNotFoundError, ValueError) as exc:
        raise DailyHistoryLoadError(str(exc)) from exc
    found_hash = daily_history_content_hash(table)
    if found_hash != registered_hash:
        raise DailyHistoryLoadError(
            f"daily history {dataset_version_id}: the file does not match its registration "
            f"(content hash {found_hash[:12]} on disk, {registered_hash[:12]} registered)"
        )

    feed = metadata.get("feed")
    index_name = metadata.get("index")
    return DailyHistory(
        dataset_version_id=dataset_version_id,
        first_day=row.date_coverage_start,
        last_day=row.date_coverage_end,
        feed=str(feed) if feed is not None else None,
        index_name=str(index_name) if index_name is not None else None,
        content_hash=registered_hash,
        frame=table.to_pandas(),
    )
