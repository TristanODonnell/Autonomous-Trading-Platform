"""Load a dividend dates table by its dataset version id.

A test names the table it read by version id; there is no "newest table" here on
purpose. The registration row and the file are read together and must agree: the content
hash stored at build is computed again from the file, as a daily history's is
(``daily_history_loader.py``). The table also says which daily history its dates were
read from, and that history's content hash then: a test reads prices and dates of one
history, and checks it by these.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.dividend_dates_service import (
    dividend_dates_content_hash,
)
from autonomous_trading_platform.contracts.runtime.dividend_dates import DIVIDEND_DATES_LIFECYCLE
from autonomous_trading_platform.storage.parquet.datasets import DIVIDEND_DATES_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_dividend_dates_repository import (
    ParquetDividendDatesRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class DividendDatesLoadError(RuntimeError):
    """The version is not a usable dividend dates table; nothing is returned."""


@dataclass(frozen=True)
class DividendDates:
    dataset_version_id: str
    content_hash: str
    # The daily history the dates were read from, and its content hash at the build.
    daily_history: str
    daily_history_content_hash: str
    # One row a date: symbol, session, verdict and what the table holds beside them.
    frame: pd.DataFrame


def load_dividend_dates(
    session: Session, dataset_version_id: str, *, base_path: str | Path | None = None
) -> DividendDates:
    """The table registered as ``dataset_version_id``, checked against its file.

    Raises DividendDatesLoadError when the version is not registered, is not a validated
    dividend dates table, does not say which daily history it was read from, has no file
    under the data root, or its file does not match what was registered.
    """
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(dataset_version_id)
    if row is None:
        raise DividendDatesLoadError(
            f"dataset version {dataset_version_id} is not registered in this database"
        )
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    if (
        row.dataset_name != DIVIDEND_DATES_DATASET.dataset_key
        or metadata.get("dataset_lifecycle") != DIVIDEND_DATES_LIFECYCLE
    ):
        raise DividendDatesLoadError(
            f"dataset version {dataset_version_id} is a {row.dataset_name} version, not a "
            "dividend dates table"
        )
    if row.validation_status != "validated":
        raise DividendDatesLoadError(
            f"dividend dates {dataset_version_id} is registered as "
            f"{row.validation_status!r}, not validated"
        )
    registered_hash = metadata.get("content_hash")
    history = metadata.get("daily_history")
    history_hash = metadata.get("daily_history_content_hash")
    if not all(isinstance(value, str) for value in (registered_hash, history, history_hash)):
        raise DividendDatesLoadError(
            f"dividend dates {dataset_version_id} is registered without its content hash "
            "or the daily history it was read from"
        )

    try:
        table = ParquetDividendDatesRepository(base_path=base_path).read_table(dataset_version_id)
    except (FileNotFoundError, ValueError) as exc:
        raise DividendDatesLoadError(str(exc)) from exc
    found_hash = dividend_dates_content_hash(table)
    if found_hash != registered_hash:
        raise DividendDatesLoadError(
            f"dividend dates {dataset_version_id}: the file does not match its registration "
            f"(content hash {found_hash[:12]} on disk, {str(registered_hash)[:12]} registered)"
        )
    return DividendDates(
        dataset_version_id=dataset_version_id,
        content_hash=str(registered_hash),
        daily_history=str(history),
        daily_history_content_hash=str(history_hash),
        frame=table.to_pandas(),
    )
