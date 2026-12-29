from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
from sqlalchemy.orm import Session

from autonomous_trading_platform.storage.errors.errors import DatasetCorruptionError
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

from .compaction import DATA_FILE_NAME
from .datasets import ParquetDataset
from .fragments import list_fragments
from .metadata import extract_metadata, validate_required_metadata
from .paths import dataset_version_root
from .verification import FileChecksumReport, check_files_against_checksums, list_data_files
from .writer import bar_partition_dates


def read_dataset(
    dataset: ParquetDataset,
    base_path: str | Path,
    dataset_version: str,
) -> pa.Table:
    """
    Read an entire Parquet dataset and validate metadata.
    """

    root = dataset_version_root(base_path, dataset, dataset_version)

    dataset_obj = ds.dataset(str(root), format="parquet")
    table = dataset_obj.to_table()

    metadata = extract_metadata(table.schema)
    validate_required_metadata(metadata)

    if metadata.get("schema_version") != dataset.schema_version:
        raise ValueError(
            f"Schema version mismatch: expected {dataset.schema_version}, "
            f"found {metadata.get('schema_version')}"
        )

    if metadata.get("dataset_name") != dataset.dataset_key:
        raise ValueError(
            f"Dataset mismatch: expected {dataset.dataset_key}, "
            f"found {metadata.get('dataset_name')}"
        )

    return table


def _month_partitions_between(start_date: date, end_date: date) -> list[tuple[str, str]]:
    """
    Return unique (year, month) partition values between two dates, inclusive.
    Month is zero-padded, e.g. '02'.
    """
    if end_date < start_date:
        raise ValueError("end_date must be greater than or equal to start_date")

    partitions: list[tuple[str, str]] = []

    year = start_date.year
    month = start_date.month

    while (year, month) <= (end_date.year, end_date.month):
        partitions.append((f"{year:04d}", f"{month:02d}"))

        if month == 12:
            year += 1
            month = 1
        else:
            month += 1

    return partitions


def list_partition_files(
    dataset: ParquetDataset,
    base_path: str | Path,
    dataset_version: str,
    symbol: str,
    start_date: date,
    end_date: date,
) -> list[Path]:
    """
    Return parquet files for a dataset version, symbol, and date range.

    Note:
    This resolves month partitions only. Date filtering within a month should
    happen after reading the parquet data.

    Per partition: the compacted ``data.parquet`` when there is one, then every
    ``part-*.parquet`` fragment, oldest write first (``fragments.sort_fragments``).
    Compaction merges in the same order.
    """
    root = dataset_version_root(base_path, dataset, dataset_version)

    files: list[Path] = []
    # One day earlier than asked: a bar's folder follows its exchange date, which can be
    # the day before its UTC date (an evening bar, never a regular-session one), while
    # the read window is in UTC days. Versions written under the older UTC-date rule
    # have such a bar in the UTC month, which is in the range anyway. Readers filter by
    # timestamp, so the extra folder adds no rows.
    month_partitions = _month_partitions_between(start_date - timedelta(days=1), end_date)

    for year_value, month_value in month_partitions:
        partition_dir = (
            root / f"symbol={symbol.upper()}" / f"year={year_value}" / f"month={month_value}"
        )

        if partition_dir.exists():
            # Both kinds, the compacted file first: bars appended after a compaction sit
            # in fragments beside data.parquet until the next one (backlog [6.5 #1]).
            # The two kinds do not share a physical schema, so a reader must not hand
            # the mixed list to one ds.dataset(); see _split_by_kind.
            data_file = partition_dir / DATA_FILE_NAME
            if data_file.exists():
                files.append(data_file)
            files.extend(list_fragments(partition_dir))

    return files


def _with_partition_columns(table: pa.Table, symbol: str) -> pa.Table:
    """Add the hive partition columns (symbol, year, month) a fragment file does not store.

    Compacted ``data.parquet`` files carry them physically; ``part-*.parquet``
    fragments only have them in their path. Readers must return the same columns
    either way (DuckDB's parquet_scan adds them from the path).
    """
    n = table.num_rows
    if "symbol" not in table.column_names:
        table = table.append_column("symbol", pa.array([symbol] * n, type=pa.string()))
    if "date" in table.column_names:
        day = table.column("date")
        if "year" not in table.column_names:
            table = table.append_column("year", pc.cast(pc.year(day), pa.string()))
        if "month" not in table.column_names:
            month = pc.utf8_lpad(pc.cast(pc.month(day), pa.string()), width=2, padding="0")
            table = table.append_column("month", month)
    return table


def _split_by_kind(files: list[Path]) -> tuple[list[Path], list[Path]]:
    """(compacted data files, fragments), each in the order given."""
    data_files = [path for path in files if path.name == DATA_FILE_NAME]
    fragments = [path for path in files if path.name != DATA_FILE_NAME]
    return data_files, fragments


def _with_date_column(table: pa.Table) -> pa.Table:
    """Add the ``date`` column the writer derives from the bar timestamp, when the file
    does not store it (the backfill chunk writer's ``data.parquet`` does not)."""
    if "date" in table.column_names or "timestamp" not in table.column_names:
        return table
    days = bar_partition_dates(table.column("timestamp").to_pylist())
    return table.append_column("date", pa.array(days, type=pa.date32()))


def _has_repeated_bar_ids(table: pa.Table) -> bool:
    if "bar_id" not in table.column_names or table.num_rows < 2:
        return False
    distinct = int(pc.count_distinct(table.column("bar_id")).as_py())
    return distinct < int(table.num_rows)


def _keep_last_per_bar_id(table: pa.Table) -> pa.Table:
    """One row per bar_id: the last one in the table's order (the newest write, when the
    table was put together oldest write first)."""
    if not _has_repeated_bar_ids(table):
        return table
    seen: dict[str, int] = {}
    for index, bar_id in enumerate(table.column("bar_id").to_pylist()):
        seen[bar_id] = index
    return table.take(pa.array(sorted(seen.values()), type=pa.int64()))


def _read_fragments(fragments: list[Path], filter_expr: ds.Expression) -> pa.Table:
    """The rows of a list of fragments (given oldest write first), one row per bar_id.

    Read in one scan. Only when that shows a bar_id more than once (a bar ingested
    again, e.g. after a provider correction) are the files read one at a time in the
    order given, so that "the last occurrence" is the newest write by construction
    and does not rest on the order a multi-file scan returns its rows in.
    """
    table = ds.dataset([str(f) for f in fragments], format="parquet").to_table(filter=filter_expr)
    if not _has_repeated_bar_ids(table):
        return table
    in_write_order = pa.concat_tables(
        [
            ds.dataset(str(fragment), format="parquet").to_table(filter=filter_expr)
            for fragment in fragments
        ],
        promote_options="default",
    )
    return _keep_last_per_bar_id(in_write_order)


def _merge_data_files_and_fragments(data: pa.Table, fragments: pa.Table, symbol: str) -> pa.Table:
    """One table from a partition's compacted rows and the fragments beside them.

    A bar_id in both is the same bar written twice (a re-ingested bar, or a fragment a
    compaction merged and did not get to delete): the fragment's row is kept, which is
    what the next compaction will keep.
    """
    if "date" in data.column_names or "date" in fragments.column_names:
        data = _with_partition_columns(_with_date_column(data), symbol)
        fragments = _with_partition_columns(_with_date_column(fragments), symbol)
    combined = pa.concat_tables([data, fragments], promote_options="default")
    return _keep_last_per_bar_id(combined)


class HistoricalBarDatasetReader:
    def __init__(self, session: Session, *, base_path: str | Path = "data") -> None:
        self.session = session
        self.base_path = Path(base_path)

    def read_with_pyarrow(
        self,
        *,
        dataset: ParquetDataset,
        dataset_version: str,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pa.Table:
        symbol = symbol.upper()
        files = list_partition_files(
            dataset=dataset,
            base_path=self.base_path,
            dataset_version=dataset_version,
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
        )

        if not files:
            return dataset.schema.empty_table()

        start_ts, end_ts = self._date_range_to_timestamps(start_date, end_date)

        # Symbol is not a stored column — it's inferred from the partition path
        # (symbol=X/year=Y/month=M). list_partition_files already navigates to the
        # correct path, so filtering by timestamp alone is sufficient and correct.
        filter_expr = (ds.field("timestamp") >= pa.scalar(start_ts)) & (
            ds.field("timestamp") < pa.scalar(end_ts)
        )

        # Compacted files and fragments are read as two datasets: fragments lack the
        # partition columns a data.parquet may store, and one ds.dataset() over both
        # raises ArrowTypeError. Each read is normalised, then they are joined.
        # A bar written more than once comes back once, as its newest write: fragments
        # are listed oldest write first, and a fragment's row beats the compacted one.
        data_files, fragments = _split_by_kind(files)
        tables = []
        if data_files:
            tables.append(
                ds.dataset([str(f) for f in data_files], format="parquet").to_table(
                    filter=filter_expr
                )
            )
        if fragments:
            tables.append(_read_fragments(fragments, filter_expr))
        tables = [_with_partition_columns(table, symbol) for table in tables]
        table = (
            tables[0]
            if len(tables) == 1
            else _merge_data_files_and_fragments(tables[0], tables[1], symbol)
        )

        return table.sort_by([("timestamp", "ascending")]) if table.num_rows > 0 else table

    def read_with_duckdb(
        self,
        *,
        dataset: ParquetDataset,
        dataset_version: str,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pa.Table:
        symbol = symbol.upper()
        files = list_partition_files(
            dataset=dataset,
            base_path=self.base_path,
            dataset_version=dataset_version,
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
        )

        if not files:
            return dataset.schema.empty_table()

        data_files, fragments = _split_by_kind(files)
        if data_files and fragments:
            # A compacted file with fragments beside it: the two kinds have different
            # physical columns and may hold the same bar twice. The pyarrow read
            # normalises and deduplicates them; one parquet_scan over both does not.
            return self.read_with_pyarrow(
                dataset=dataset,
                dataset_version=dataset_version,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
            )

        start_ts, end_ts = self._date_range_to_timestamps(start_date, end_date)

        con = duckdb.connect(database=":memory:")

        try:
            con.execute("SET threads=1")
            con.execute("SET preserve_insertion_order=false")
            file_list = [str(f) for f in files]

            result = con.execute(
                f"""
                SELECT *
                FROM parquet_scan({file_list})
                WHERE symbol = ?
                  AND timestamp >= ?
                  AND timestamp < ?
                ORDER BY timestamp ASC
                """,
                [symbol, start_ts, end_ts],
            )

            table = result.arrow().read_all()
            if _has_repeated_bar_ids(table):
                # The same bar in more than one fragment: the pyarrow read resolves it
                # (newest write wins); a parquet_scan returns every copy.
                return self.read_with_pyarrow(
                    dataset=dataset,
                    dataset_version=dataset_version,
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                )
            return table
        except OSError as exc:
            if "Out of Memory" not in str(exc):
                raise
            return self.read_with_pyarrow(
                dataset=dataset,
                dataset_version=dataset_version,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
            )
        finally:
            con.close()

    def read(
        self,
        *,
        dataset: ParquetDataset,
        dataset_version: str,
        symbol: str,
        start_date: date,
        end_date: date,
        engine: str = "pyarrow",
    ) -> pa.Table:
        symbol = symbol.upper()
        if engine == "duckdb":
            return self.read_with_duckdb(
                dataset=dataset,
                dataset_version=dataset_version,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
            )

        if engine == "pyarrow":
            return self.read_with_pyarrow(
                dataset=dataset,
                dataset_version=dataset_version,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
            )

        raise ValueError(f"Unsupported engine: {engine}")

    @staticmethod
    def _date_range_to_timestamps(start_date: date, end_date: date) -> tuple[datetime, datetime]:
        start_ts = datetime.combine(start_date, time.min, tzinfo=UTC)
        end_ts = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=UTC)
        return start_ts, end_ts

    def check_file_checksums(
        self, *, dataset_version: str, files: list[Path]
    ) -> FileChecksumReport:
        """``files`` against the sha256 registered for them in ``checksums``. Reports;
        raises nothing. A file with no row is ``unregistered``; a row whose file is
        not on disk is ``missing``."""
        with SorUnitOfWork(self.session) as uow:
            registered = {
                row.object_path: row.checksum_value
                for row in uow.checksums.list_by_dataset_version(dataset_version)
            }
        return check_files_against_checksums(
            dataset_version=dataset_version, files=files, registered=registered
        )

    def _verify_file_checksums(self, *, dataset_version: str, files: list[Path]) -> None:
        """Strict: every file must have a registered checksum and match it."""
        report = self.check_file_checksums(dataset_version=dataset_version, files=files)
        if report.unregistered:
            raise DatasetCorruptionError(
                f"Missing checksum record for dataset_version={dataset_version}, "
                f"file={report.unregistered[0]}"
            )
        if report.mismatched:
            path, expected, actual = report.mismatched[0]
            raise DatasetCorruptionError(
                f"Checksum mismatch for {path}: expected {expected}, got {actual}"
            )

    def verify_version_file_checksums(
        self, *, dataset: ParquetDataset, dataset_version: str
    ) -> FileChecksumReport:
        """Every data file of the version on disk against its registered checksum
        (backlog [6.5 #6]).

        Raises DatasetCorruptionError when a registered file does not match, or when a
        registered file is gone while other files of the version are still verified
        (so the paths are known to be spelled the way they were registered). Files
        nobody registered, and a version whose rows match no file at all (registered
        under another DATA_ROOT, or not on this box), are in the report and do not raise.
        """
        files = list_data_files(dataset, self.base_path, dataset_version)
        report = self.check_file_checksums(dataset_version=dataset_version, files=files)
        problems = report.problems()
        if problems:
            raise DatasetCorruptionError(
                f"dataset_version={dataset_version}: " + "; ".join(problems)
            )
        return report


class MemoizingBarDatasetReader(HistoricalBarDatasetReader):
    """A reader for one trading cycle: the same (dataset, version, symbol, window) is
    read from Parquet once and served from memory afterwards.

    Within one cycle the datasets are static (ingestion ran before it), and every
    strategy's context build and the volatility scalar ask for the same symbol windows,
    so this removes the repeated reads. Never share one across cycles: the next
    ingestion appends bars under the same version and dates.
    """

    def __init__(self, session: Session, *, base_path: str | Path = "data") -> None:
        super().__init__(session, base_path=base_path)
        self._memo: dict[tuple[str, str, str, date, date, str], pa.Table] = {}
        self.hits = 0
        self.misses = 0

    def read(
        self,
        *,
        dataset: ParquetDataset,
        dataset_version: str,
        symbol: str,
        start_date: date,
        end_date: date,
        engine: str = "pyarrow",
    ) -> pa.Table:
        key = (dataset.dataset_key, dataset_version, symbol.upper(), start_date, end_date, engine)
        table = self._memo.get(key)
        if table is None:
            self.misses += 1
            table = super().read(
                dataset=dataset,
                dataset_version=dataset_version,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                engine=engine,
            )
            self._memo[key] = table
        else:
            self.hits += 1
        return table
