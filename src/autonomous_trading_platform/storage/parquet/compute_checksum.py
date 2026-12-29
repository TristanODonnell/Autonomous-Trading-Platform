"""Checksums of Parquet data: of a file's bytes, and of a table's rows.

**File checksum** (``compute_file_checksum``): sha256 of the bytes on disk. It is what
the ``checksums`` table and a version's aggregate checksum hold, and it has not changed.

**Table checksum** (``compute_table_checksum``): sha256 of the rows, stored in every
file's footer metadata and in ``_metadata.json`` by ``write_table``. There are two
algorithms, and what is stored says which one (``checksum_algorithm``):

* ``sha256-arrow-ipc-canonical-v2`` (current). A function of the rows alone: the same
  rows in any chunk layout, any row order, read back from any number of files, hash the
  same. So a stored value can be recomputed from the dataset on disk.
* ``sha256-arrow-ipc-v1`` (legacy; what a footer or ``_metadata.json`` without a
  ``checksum_algorithm`` key holds). The sha256 of the table's Arrow IPC stream as it
  was laid out in memory when it was written (backlog [6.5 #5]). It depends on the chunk
  layout and the row order, so it can be recomputed only from a table held the same way
  (in practice: a single-file part read back in one piece). ``compute_table_checksum_v1``
  keeps it byte for byte so those values stay checkable where they ever were; a legacy
  value that does not match is not evidence of corruption. The check that holds for
  every dataset, old or new, is the file checksum.

Canonical form (v2), in order:

1. Schema and field metadata are dropped; every field is taken as nullable; a
   dictionary-encoded column is decoded. Column names, order and types are part of
   the hash.
2. Rows are sorted ascending (nulls last) by every column of a sortable type, in schema
   order. The sort is stable: rows equal on all of those columns (they can then differ
   only in a list/struct column) keep their incoming order.
3. The sorted rows are hashed in slices of a fixed number of rows, each slice gathered
   into one record batch and serialised in the Arrow IPC format. Gathering rewrites
   every buffer, so bytes hidden under a null and the incoming chunk boundaries do
   not reach the hash.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc

TABLE_CHECKSUM_V1 = "sha256-arrow-ipc-v1"
TABLE_CHECKSUM_V2 = "sha256-arrow-ipc-canonical-v2"
# What compute_table_checksum returns and what the writers store beside the value.
TABLE_CHECKSUM_ALGORITHM = TABLE_CHECKSUM_V2

# Rows per hashed slice. Part of the algorithm: changing it changes every v2 value.
_ROWS_PER_SLICE = 65_536


def _is_sortable(data_type: pa.DataType) -> bool:
    types = pa.types
    return bool(
        types.is_integer(data_type)
        or types.is_floating(data_type)
        or types.is_boolean(data_type)
        or types.is_string(data_type)
        or types.is_large_string(data_type)
        or types.is_binary(data_type)
        or types.is_large_binary(data_type)
        or types.is_fixed_size_binary(data_type)
        or types.is_temporal(data_type)
        or types.is_decimal(data_type)
    )


def _canonical_schema(schema: pa.Schema) -> pa.Schema:
    return pa.schema(
        [
            pa.field(
                field.name,
                field.type.value_type if pa.types.is_dictionary(field.type) else field.type,
                nullable=True,
            )
            for field in schema
        ]
    )


def compute_table_checksum(table: pa.Table, *, sort_rows: bool = True) -> str:
    """The table checksum (``TABLE_CHECKSUM_V2``): the same for the same rows however
    they are chunked, ordered or split over files.

    ``sort_rows=False`` hashes the rows in the order given (still independent of the
    chunk layout): for comparing two outputs whose row order is itself part of the
    result. Values stored by the writers are always computed with ``sort_rows=True``.
    """
    schema = _canonical_schema(table.schema)
    normalized = table.cast(schema)

    hasher = hashlib.sha256()
    hasher.update(schema.serialize().to_pybytes())

    row_count = normalized.num_rows
    if sort_rows:
        sort_keys = [(field.name, "ascending") for field in schema if _is_sortable(field.type)]
        order = (
            pc.sort_indices(normalized, sort_keys=sort_keys, null_placement="at_end")
            if sort_keys and row_count > 1
            else pa.array(range(row_count), type=pa.uint64())
        )
    else:
        order = pa.array(range(row_count), type=pa.uint64())

    for offset in range(0, row_count, _ROWS_PER_SLICE):
        # take() gathers the slice into fresh buffers; combine_chunks() makes it one batch.
        piece = normalized.take(order.slice(offset, _ROWS_PER_SLICE)).combine_chunks()
        for batch in piece.to_batches():
            hasher.update(batch.serialize().to_pybytes())

    return hasher.hexdigest()


def compute_table_checksum_v1(table: pa.Table) -> str:
    """The legacy table checksum (``TABLE_CHECKSUM_V1``), unchanged: it depends on the
    chunk layout and row order of ``table``. Only for checking values stored before v2."""
    schema_without_metadata = table.schema.remove_metadata()
    normalized_table = table.cast(schema_without_metadata)

    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, normalized_table.schema) as writer:
        writer.write_table(normalized_table)

    return hashlib.sha256(sink.getvalue().to_pybytes()).hexdigest()


def table_checksum_matches(table: pa.Table, expected: str, *, algorithm: str | None) -> bool:
    """Whether ``expected`` is the checksum of ``table`` under ``algorithm`` (the stored
    ``checksum_algorithm``; ``None`` for a value stored without one, which is v1).

    For v1 a False answer is not proof the rows changed: the value also depends on how
    the table was held in memory when it was written. Both the table as given and as
    one chunk are tried.
    """
    if algorithm == TABLE_CHECKSUM_V2:
        return compute_table_checksum(table) == expected
    if algorithm is None or algorithm == TABLE_CHECKSUM_V1:
        return expected in (
            compute_table_checksum_v1(table),
            compute_table_checksum_v1(table.combine_chunks()),
        )
    raise ValueError(f"Unknown table checksum algorithm: {algorithm!r}")


def compute_file_checksum(path: str | Path) -> str:
    file_path = Path(path)
    hasher = hashlib.sha256()

    with file_path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            hasher.update(chunk)

    return hasher.hexdigest()
