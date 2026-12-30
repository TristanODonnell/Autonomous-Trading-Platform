# Domain: Storage

## Overview

The storage system provides the persistence layer for all platform data, enabling reproducibility, auditability, and deterministic replay of trading runs.

It consists of:

- Postgres (system of record for operational data)
- Parquet datasets (immutable historical data storage)
- Versioning systems for datasets and universe membership
- Audit logging for event traceability

The intended design ensures that any run can be fully reconstructed from stored data and metadata.

---

## Storage Architecture

The platform uses a hybrid storage model:

- **Postgres (SoR)** → transactional state, run metadata, orders, snapshots
- **Parquet (local disk, published to S3)** → versioned datasets (market bars, features, corporate actions, reference data)

Postgres stores references (metadata + pointers), while Parquet stores bulk historical data.

---

## Postgres System of Record

Postgres stores all operational and transactional data required for execution and replay:

- RunManifest (reproducibility anchor)
- Orders, broker events, and fills
- Position, cash, and risk snapshots
- Universe snapshots
- Dataset version references
- Audit log events

Current behavior:

- ORM models exist for core entities (orders, snapshots, audit logs, etc.)
- Repositories provide insert and upsert operations
- Most entities are linked via run_id

Limitations:

- Many tables allow updates via upsert (not append-only)
- RunManifest immutability is not enforced
- Some schema fields differ from documented contracts

## Parquet Datasets

Checked against the code on 2026-12-29 (backlog [6.5 #9]). All of it lives in
`src/autonomous_trading_platform/storage/parquet/`; nothing outside that package writes
a dataset file.

### Layout on disk

```
<DATA_ROOT>/<dataset root>/dataset_version=<id>/<partition folders>/<files>.parquet
<DATA_ROOT>/<dataset root>/dataset_version=<id>/_metadata.json
```

- `<dataset root>` and the partition columns come from the dataset's definition in
  `datasets.py` (`ParquetDataset`): raw bars are `bars/raw`, partitioned
  `symbol=/year=/month=`. `paths.py` builds every path; the `dataset_version=<id>`
  folder is enforced there, not a convention.
- A version id is `<dataset>_<UTC timestamp>_<8 hex>` (`versioning.py`).
- A version is written once. `writer.write_table` refuses a version folder that already
  exists (`FileExistsError`). The one exception is the day's live raw-bars version,
  which ingestion appends to through the day (`allow_existing=True`), see below.
- Multi-part builds (`staged.py`) write parts, then seal the version by writing
  `_metadata.json` last; a sealed version refuses further parts.

### Two kinds of file in a bars partition

| File | Written by | Meaning |
|---|---|---|
| `data.parquet` | the backfill chunk writer, compaction | the partition's compacted rows |
| `part-<write time>-<uuid>-<n>.parquet` | `write_table` | one write (for the live version: one 5-minute cycle) |

A partition can hold both. `reader.py` reads both and returns one row per `bar_id`, a
fragment winning over the compacted file (a fragment is always the later write).
Among fragments the newest write wins, in the reader (both engines) and in compaction:
the name carries the UTC write time (`part-20261229T130502123456Z-…`) and
`fragments.sort_fragments` orders by it. Fragments written before 2026-12-29 have no
time in their name (`part-<uuid>-<n>.parquet`): each of them counts as older than any
timed fragment, and among themselves they keep the old name order, because nothing in
those files says when they were written (the file's modification time is not used: it
changes when a version is copied to another box). A bar that was corrected and
re-ingested before that date can therefore still resolve to the older value until the
partition is compacted and the bar is ingested once more.

### Partition date

A bar's `date` column and its `year=`/`month=` folders are derived from its **exchange
date** (`paths.exchange_date`, America/New_York), not its UTC date. Ingestion keeps
regular-session bars only, and for those the two are the same day, so versions written
under the older UTC rule have the same layout. The reader selects by bar timestamp in
UTC days and also opens the month before the window's first day, so a bar is found
under either rule.

### Writes are atomic

`atomic.py`: a file is written under `_writing-<uuid>.tmp` in the same folder and then
moved over the target with `os.replace`. A process killed mid-write leaves the old file
whole and a temp file that no reader, glob or publish picks up. Used for
`data.parquet`, `_metadata.json` and compaction output.

### Compaction

`compaction.py::compact_bar_partition` merges a partition's fragments into
`data.parquet` (dedupe by `bar_id`, sort by timestamp). It writes the new file, reads
it back, compares it with what it read, replaces the old file, and only then deletes
the fragments it read. A fragment or data file it cannot read is left on disk and
reported. Two callers:

- the platform replay, after each simulated tick;
- the end-of-day `rolling_raw_bars` step on Box A, for the day's live version
  (`RawBarsMaintenanceService.compact_daily_version`). `RAW_BARS_EOD_COMPACTION=off`
  turns it off. Only a version registered as `active_daily_incremental` is compacted.

### Checksums

There are two, and they answer different questions.

**File checksum**: sha256 of a file's bytes (`compute_file_checksum`).
- One row per file in the Postgres `checksums` table (`dataset_version`, `object_path`,
  `checksum_value`), written when a version is finalized: backfill, rolling bench
  window, the reference datasets, and the day's live version once it is compacted at
  end of day. A live version has no rows before that; a research-window version
  (built on the worker) has none.
- `dataset_versions.checksum` is an aggregate over the version's file checksums.
- The S3 publish manifest carries each file's sha256; `atp datasets pull` checks them.
- Verified on Box A once a day: the end-of-day `rolling_raw_bars` step checks every
  registered file of the versions the bench window is built from, and of the rolling
  version in use, before building (`RawBarsMaintenanceService.verify_file_checksums`).
  A file that does not match, or is gone while its siblings verify, fails the step with
  `DatasetCorruptionError`. The step output has the counts (`checksum_verification`).
- Compaction keeps the rows true: rows of files it may touch are removed first, new
  `data.parquet` files are registered after.

**Table checksum**: a hash of the rows, stored in each file's Parquet footer
(`checksum`) and in `_metadata.json`, next to `checksum_algorithm`.
- `sha256-arrow-ipc-canonical-v2` (current): rows sorted, schema metadata dropped, so
  the same rows give the same value however they are split into files or chunks.
  `verification.verify_table_checksum` recomputes it from disk.
- `sha256-arrow-ipc-v1` (no `checksum_algorithm` key): written before 2026-12. It
  depended on the chunk layout and cannot be recomputed for a multi-file version.
  Reported as `legacy_unverifiable`, never as a mismatch. Such versions are verified
  through their file checksums.
- `sha256-chain-of-append-checksums-v1`: a version appended to more than once (the
  day's live version before compaction). `_metadata.json` then holds running totals:
  `row_count` (every appended row), `append_count`, first and last append. After the
  end-of-day compaction it is rewritten with the row count on disk and a v2 checksum.

### The registry and lineage

- `dataset_versions` (Postgres) has one row per bars or reference dataset version:
  name, source, price basis, interval, schema version, symbol and date coverage,
  validation status, aggregate checksum, `source_dataset_version`, `source_manifest`,
  `metadata_json` (`dataset_lifecycle`: `active_daily_incremental`,
  `historical_backfill`, `rolling_bench_window`, `research_window`).
- `feature_dataset_versions` has one row per feature dataset version, with the
  `source_dataset_version` it was computed from, the computation parameters and the
  code version.
- Lineage is those `source_dataset_version` / `source_manifest` links: a rolling
  version lists the versions it was built from; a research-window version records its
  pipeline, symbols and window; a feature version names its bars version.
- Publish (`atp datasets publish`, end of day on Box A) uploads each version once and
  writes a manifest last; pull (`atp datasets pull`, the worker) downloads, checks the
  sha256s and registers the version locally.

### Limitations

- A `dataset_versions` row can be updated; immutability of the row is by convention.
- Fragment-versus-fragment duplicates are resolved by file name, not write time.
- A live version is appended to all day and has no file checksums until the end-of-day
  compaction; a version from a day when that step did not run stays that way.
- Table checksums written before v2 cannot be verified (file checksums can).
- Coverage in `dataset_versions`, the daily version resolver and the backfill's
  chunking still use UTC dates. Same day as the exchange date for regular-session bars.
- There is no command to verify an arbitrary version on demand; verification runs in
  the end-of-day step only.

## Versioning (Datasets & Universe)

Dataset versions: see "The registry and lineage" above. `RunManifest` stores the
dataset version id of the run.

Universe versioning is described in `docs/backend/storage-lineage/universe.md`; this
section was not re-checked on 2026-12-29.

## Audit Logging

The system includes an audit logging mechanism to track system behavior:

- Events are recorded with:
  - event_id
  - run_id
  - event_type
  - timestamp
  - message / metadata

Current behavior:

- AuditLogEvent model exists
- Events are stored in Postgres
- Used for debugging and tracing execution

Limitations:

- Not append-only (can be modified or overwritten)
- Missing required fields:
  - severity
  - sequence ordering
  - entity references
  - correlation IDs
- No hash chaining or tamper-evidence
- No strict event schema enforcement

## Current Behavior

- Core entities are stored in Postgres.
- Parquet datasets are versioned, registered in `dataset_versions` /
  `feature_dataset_versions`, checksummed per file and verified daily on Box A (see
  "Parquet Datasets").
- Audit logs capture key events.

The Postgres and audit-logging sections above were not re-checked on 2026-12-29; treat
their "Limitations" lists as possibly out of date.

## Limitations

- Postgres: repositories allow updates instead of append-only writes; RunManifest
  immutability not enforced (not re-checked).
- Audit log: no full event envelope or tamper-evidence (not re-checked).
- Parquet: the list under "Parquet Datasets → Limitations".
