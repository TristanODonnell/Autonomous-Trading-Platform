"""Read one daily history version back from Parquet.

The bar reader walks ``symbol=/year=/month=`` folders. A daily history has none: a
version is one file read whole, so it has its own read here, as the universe timeline
does.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds

from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import DAILY_HISTORY_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in DAILY_HISTORY_DATASET.schema]


class ParquetDailyHistoryRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(self._base_path, DAILY_HISTORY_DATASET, dataset_version)

    def read_manifest(self, dataset_version: str) -> str:
        """The text of the manifest written beside a bench's bars. Raises
        FileNotFoundError when the version has none (the 500's history has none)."""
        text = staged.read_plan(DAILY_HISTORY_DATASET, self._base_path, dataset_version)
        if text is None:
            raise FileNotFoundError(
                f"daily history version {dataset_version} has no manifest under "
                f"{self.version_root(dataset_version)}"
            )
        return text

    def read_table(self, dataset_version: str) -> pa.Table:
        """The version's rows, with the dataset's columns in its order.

        Raises FileNotFoundError when the version has no file under the data root, and
        ValueError when the file is not shaped as a daily history.
        """
        root = self.version_root(dataset_version)
        if not root.is_dir() or not any(root.rglob("*.parquet")):
            raise FileNotFoundError(
                f"daily history version {dataset_version} has no file under {root}"
            )
        table = ds.dataset(str(root), format="parquet").to_table()
        missing = [name for name in _COLUMNS if name not in table.column_names]
        if missing:
            raise ValueError(f"daily history version {dataset_version} lacks column(s) {missing}")
        return table.select(_COLUMNS)
