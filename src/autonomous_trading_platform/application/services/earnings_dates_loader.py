"""Load an earnings dates table by its dataset version id.

As a dividend dates table is loaded (``dividend_dates_loader.py``): a test names the
table it read by version id, the registration row and the file must agree (the content
hash stored at build is computed again from the file), and the table says which daily
history its dates are laid on and that history's content hash then.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.earnings_dates_service import (
    earnings_dates_content_hash,
)
from autonomous_trading_platform.contracts.runtime.earnings_dates import EARNINGS_DATES_LIFECYCLE
from autonomous_trading_platform.storage.parquet.datasets import EARNINGS_DATES_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_earnings_dates_repository import (
    ParquetEarningsDatesRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class EarningsDatesLoadError(RuntimeError):
    """The version is not a usable earnings dates table; nothing is returned."""


@dataclass(frozen=True)
class EarningsDates:
    dataset_version_id: str
    content_hash: str
    # The daily history the dates are laid on, and its content hash at the build.
    daily_history: str
    daily_history_content_hash: str
    # One row an announcement: symbol, session and what the table holds beside them.
    frame: pd.DataFrame


def load_earnings_dates(
    session: Session, dataset_version_id: str, *, base_path: str | Path | None = None
) -> EarningsDates:
    """The table registered as ``dataset_version_id``, checked against its file.

    Raises EarningsDatesLoadError when the version is not registered, is not a validated
    earnings dates table, does not say which daily history it is laid on, has no file
    under the data root, or its file does not match what was registered.
    """
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(dataset_version_id)
    if row is None:
        raise EarningsDatesLoadError(
            f"dataset version {dataset_version_id} is not registered in this database"
        )
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    if (
        row.dataset_name != EARNINGS_DATES_DATASET.dataset_key
        or metadata.get("dataset_lifecycle") != EARNINGS_DATES_LIFECYCLE
    ):
        raise EarningsDatesLoadError(
            f"dataset version {dataset_version_id} is a {row.dataset_name} version, not an "
            "earnings dates table"
        )
    if row.validation_status != "validated":
        raise EarningsDatesLoadError(
            f"earnings dates {dataset_version_id} is registered as "
            f"{row.validation_status!r}, not validated"
        )
    registered_hash = metadata.get("content_hash")
    history = metadata.get("daily_history")
    history_hash = metadata.get("daily_history_content_hash")
    if not all(isinstance(value, str) for value in (registered_hash, history, history_hash)):
        raise EarningsDatesLoadError(
            f"earnings dates {dataset_version_id} is registered without its content hash "
            "or the daily history it is laid on"
        )

    try:
        table = ParquetEarningsDatesRepository(base_path=base_path).read_table(dataset_version_id)
    except (FileNotFoundError, ValueError) as exc:
        raise EarningsDatesLoadError(str(exc)) from exc
    found_hash = earnings_dates_content_hash(table)
    if found_hash != registered_hash:
        raise EarningsDatesLoadError(
            f"earnings dates {dataset_version_id}: the file does not match its registration "
            f"(content hash {found_hash[:12]} on disk, {str(registered_hash)[:12]} registered)"
        )
    return EarningsDates(
        dataset_version_id=dataset_version_id,
        content_hash=str(registered_hash),
        daily_history=str(history),
        daily_history_content_hash=str(history_hash),
        frame=table.to_pandas(),
    )
