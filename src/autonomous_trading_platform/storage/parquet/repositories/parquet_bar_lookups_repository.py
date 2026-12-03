"""Read one bar lookups version back from Parquet, a part at a time.

A version is many files, one a request (``staged.py``), and tens of millions of rows:
nothing here reads it whole. What reads it walks the parts in the plan's order.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import BAR_LOOKUPS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in BAR_LOOKUPS_DATASET.schema]


class ParquetBarLookupsRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(self._base_path, BAR_LOOKUPS_DATASET, dataset_version)

    def part_names(self, dataset_version: str) -> list[str]:
        return staged.part_names(BAR_LOOKUPS_DATASET, self._base_path, dataset_version)

    def part_path(self, dataset_version: str, name: str) -> Path:
        return staged.part_path(BAR_LOOKUPS_DATASET, self._base_path, dataset_version, name)

    def read_plan(self, dataset_version: str) -> str:
        """The plan's text. Raises FileNotFoundError when the version has none."""
        text = staged.read_plan(BAR_LOOKUPS_DATASET, self._base_path, dataset_version)
        if text is None:
            raise FileNotFoundError(
                f"bar lookups version {dataset_version} has no plan under "
                f"{self.version_root(dataset_version)}"
            )
        return text

    def read_part(self, dataset_version: str, name: str) -> pa.Table:
        """One part's rows, with the dataset's columns in its order.

        Raises FileNotFoundError when the part is not on disk, and ValueError when the
        file is not shaped as bar lookups.
        """
        path = self.part_path(dataset_version, name)
        if not path.is_file():
            raise FileNotFoundError(
                f"bar lookups version {dataset_version} has no part {name} under {path.parent}"
            )
        # The file alone: ``pq.read_table`` reads a path as a dataset and adds a
        # ``dataset_version`` column it takes from the folder's name.
        with pq.ParquetFile(path) as file:
            table = file.read()
        missing = [column for column in _COLUMNS if column not in table.column_names]
        if missing:
            raise ValueError(
                f"bar lookups version {dataset_version}, part {name}, lacks column(s) {missing}"
            )
        return table.select(_COLUMNS)
