"""Read one earnings dates version back from Parquet.

A version is one file read whole, as a dividend dates table is
(``parquet_dividend_dates_repository.py``).
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds

from autonomous_trading_platform.storage.parquet.datasets import EARNINGS_DATES_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in EARNINGS_DATES_DATASET.schema]


class ParquetEarningsDatesRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(self._base_path, EARNINGS_DATES_DATASET, dataset_version)

    def read_table(self, dataset_version: str) -> pa.Table:
        """The version's rows, with the dataset's columns in its order.

        Raises FileNotFoundError when the version has no file under the data root, and
        ValueError when the file is not shaped as an earnings dates table.
        """
        root = self.version_root(dataset_version)
        if not root.is_dir() or not any(root.rglob("*.parquet")):
            raise FileNotFoundError(
                f"earnings dates version {dataset_version} has no file under {root}"
            )
        table = ds.dataset(str(root), format="parquet").to_table()
        missing = [name for name in _COLUMNS if name not in table.column_names]
        if missing:
            raise ValueError(f"earnings dates version {dataset_version} lacks column(s) {missing}")
        return table.select(_COLUMNS)
