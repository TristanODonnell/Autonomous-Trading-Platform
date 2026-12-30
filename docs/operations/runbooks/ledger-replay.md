# Ledger replay: prove the books against the broker, tick by tick

Status: NEW (built on generated data only; not yet run on the paper account's own history)

## What it is

`atp ledger replay` reads two things:

1. the platform's system-of-record database (a restored copy of Box A's Postgres dump, or
   the live database read-only), and
2. a file of the broker's account activity (every fill, dividend, fee and journal the
   broker booked),

and reports **every recorded tick after which the books did not equal the broker**: account
cash, account positions, and the strategy sleeves summed per symbol. Every dollar and share
of difference gets a cause. The causes fall in three verdicts:

| Verdict | Meaning |
|---|---|
| `explained` | a fill the broker made that no tick had applied yet (the next tick applies it) |
| `hand repair` | the books were rewritten by a recorded resync, or the operator traded at the broker and declared the order |
| `UNEXPLAINED` | anything else. **Zero unexplained is the pass mark.** |

It writes nothing to the database and makes no network call. The only command here that
calls the broker is `atp ledger export-activity`, and it only reads.

What it goes beyond: `validate-broker-consistency` and the end-of-day `broker_reconciliation`
step compare the books with the broker once, now. A hand resync then erases the evidence.
The replay checks every tick that was ever recorded, and reads through the resyncs.

## The hold-back rule

Sessions after **Fri 2026-12-04** are held back for a final check by a fresh session.
Every working run must:

```bash
export ATP_LEDGER_REPLAY_MAX_CUTOFF=2026-12-04
```

With that set, a `--cutoff` (or an export `--until`) after that date is refused before
the database is opened. `--cutoff` itself is mandatory: every query is bounded by it in
SQL and every activity line after it is dropped unread (the output says how many). The
dump may contain later sessions; they are not read.

## Working run on a restored dump

### 1. Restore the dump into a scratch database

Never into `ratp`. On a machine with the repo's Postgres container running
(`docker compose up -d postgres`):

```bash
aws s3 cp s3://<bucket>/postgres/2026/12/ratp_<stamp>.dump /var/tmp/replay.dump
docker exec ratp_postgres psql -U ratp -d postgres -c "CREATE DATABASE ratp_ledger_proof"
docker exec -i ratp_postgres pg_restore -U ratp -d ratp_ledger_proof --no-owner --exit-on-error \
  < /var/tmp/replay.dump
export PROOF_DB=postgresql+psycopg://ratp:<password>@localhost:5433/ratp_ledger_proof
```

If the dump is older than the code (the replay needs `cash_snapshots.recorded_at`), bring
the scratch copy to the current schema: `DATABASE_URL=$PROOF_DB alembic -c infra/db/alembic.ini upgrade head`.

### 2. Export the broker's account activity

Where the paper key is (Box A, or a checkout with `TRADING_ENVIRONMENT=paper` and the
paper key in the environment):

```bash
atp ledger export-activity --out data/ledger_replay/activity.jsonl \
  --after <a week before the first session to replay> --until 2026-12-04
```

It prints the count per activity type and the first and last time. The file is one JSON
object per line, exactly as the broker returned it; nothing after `--until` is written.
Start a week early: the broker's book is fixed on the last broker balance the platform
recorded before the first replayed session, and the activity must reach back past it.

**If it prints `the broker answered 404`:** the account-activities path in
`execution/clients/alpaca_broker_client.py` (`/v2/account/activities`) is wrong for the
Trading API. It could not be checked against Alpaca's documentation when this was built.
Nothing is written; send the line back. The replay does not depend on the exporter: any
file in the same format works (fields below).

### 3. List the trades made by hand at the broker

Any order placed on the Alpaca dashboard ("Close All Positions", a manual buy) is unknown
to the platform. Put each broker order id on its own line in a file (`#` starts a comment).
Without the list they show as `unknown_broker_order` (unexplained), and the output prints
the ids so the list can be written from the first run.

### 4. Run it

```bash
atp ledger replay --database-url "$PROOF_DB" \
  --activity-file data/ledger_replay/activity.jsonl \
  --from 2026-10-19 --cutoff 2026-12-04 \
  --operator-orders @data/ledger_replay/operator_orders.txt \
  --table-out data/ledger_replay/table.csv --json-out data/ledger_replay/report.json
echo "exit $?"
```

Exit code: `0` no unexplained difference; `2` unexplained differences; `3` the inputs could
not be used (file missing, a line that is not an activity, no ticks, cut-off refused).

Run it where any other `atp` command runs (the app container, or a checkout with the
project's `.env` loaded: importing the CLI needs `JWT_SECRET` set, to any value). The
replay opens the database in a read-only transaction and never contacts the broker.

`--from` is optional (default: the first recorded event). `--all-ticks` prints every tick;
the CSV always has every tick.

## Reading the output

**PER SESSION** — one line per session: ticks, how many had books equal to the broker, how
many were explained, hand repair, unexplained; fills applied; rewrites; and the code version
(git commit) the ticks ran on.

**PER TICK** — one line per event, in time order. A tick is listed when its books differ
from the broker; rewrites of the books (resyncs) are always listed. Columns: ledger cash,
broker cash, the difference (books minus broker), the symbols whose share count differs in
the account book and in the sleeves, the verdict, the causes. Under an unexplained row
every item is spelled out with its broker order id.

The broker's book on a tick's row is the broker **as of the next event**, so a fill the
broker made after the tick's poll shows on that row as `pending_fill`. That is why most
trading ticks on Alpaca data will be `explained`: the fill is applied one tick later.

**BROKER BOOK CHECK** — every broker balance stored in the database (each
`sync-broker-state`, each end-of-day `broker_reconciliation`) must be reproduced by the
activity file. A `GAP` line means the file is incomplete or the account moved in a way that
is not an activity. Fix this first: with a gap the per-tick differences cannot be trusted.

**SUMMARY / RESULT** — counts, unexplained events by cause, the first unexplained tick.

### Causes

| Cause | Verdict | What happened |
|---|---|---|
| `pending_fill` | explained | The broker executed; no reconciling tick has run since. |
| `books_rewritten` | hand repair | A resync (or the nightly sleeve resync, or an adoption) moved the books with no fill. Shown on the rewrite's own row; the amount is after minus before. A resync that moved money means the books were wrong before it: look for red rows above. |
| `operator_trade` | hand repair | A declared dashboard order the books do not have (until the next resync). |
| `missed_fill` | UNEXPLAINED | The broker executed, a tick that reconciled afterwards did not apply it (Finding 21). Red from that tick until a resync. |
| `over_applied_fill` | UNEXPLAINED | More booked on an order than the broker had executed: a partial fill booked as full, a fill booked twice (Finding 23). |
| `fill_not_booked` | UNEXPLAINED | The fill row exists; the ledger code refuses to book it (a sell through zero: the second sell of Finding 23). |
| `resync_double_count` | UNEXPLAINED | A resync copied the broker's book while a fill was unapplied, and a later tick applied that fill on top (Finding 25). Red from the applying tick. |
| `resync_residual` | UNEXPLAINED | A resync left the books on something other than the broker's book net of unapplied fills. |
| `ledger_drops_fill` | UNEXPLAINED | Re-booking the tick's fills with today's ledger code does not add up to the fills: a defect in the ledger code as it is today (see "Found while building" for the one found and fixed). |
| `ledger_not_reproduced` | UNEXPLAINED | The recorded books moved differently from what today's ledger code makes of the recorded fills: older code, a hand edit in SQL, a change with no fill. Check the session's code version. |
| `sleeve_fill_not_applied` | UNEXPLAINED | Booked to the account, never reached a sleeve. |
| `sleeve_not_reproduced` | UNEXPLAINED | Today's sleeve code refuses a recorded sleeve entry (listed under the summary); the sleeves were moved by something else. |
| `unknown_broker_order` | UNEXPLAINED | A broker execution on an order the platform has no record of and nobody declared. |
| `cash_activity_not_booked` | UNEXPLAINED | Broker cash moved without a trade (dividend, fee, interest). The paper/live account book has no entry for these today, so every dividend shows here until the next resync. |
| `position_activity_not_modelled` | UNEXPLAINED | The broker changed a share count without a trade (split, transfer). Check by hand. |
| `fill_price_mismatch` | UNEXPLAINED | Shares agree, booked dollars do not (over a cent). |
| `opening_difference` | UNEXPLAINED | The books already differed from the broker at `--from`. |
| `broker_activity_gap` | UNEXPLAINED | See BROKER BOOK CHECK. |
| `unattributed` | UNEXPLAINED | No recorded fill, rewrite or activity accounts for it. Treat as a defect in the books or in the replay. |

## What it reads, and what it cannot see

Reads (all bounded by the cut-off): `runtime_job_runs` (the ticks) and `run_manifests`
(code version); `audit_logs` (which ticks reconciled, the resync commands); `fills` (each
carries the tick that applied it in `metadata.received_at`); `cash_snapshots`,
`position_snapshots` and items (the books after every fill, and the `BROKER_RECONCILED`
rows every resync wrote); `strategy_sleeve_ledger`; `broker_orders` / `tracked_orders`
(identity only); `broker_account_snapshots` and `reconciliation_snapshots` (what the broker
itself reported, used to fix and check the broker's book).

Cannot see:

- **The broker's balances directly.** They are rebuilt from the activity file and fixed on
  balances the platform stored. Before the first stored balance there is nothing to fix on.
- **The order in which one tick applied its fills.** It re-books them in broker-time order
  and retries a refused one after the others.
- **Old code.** Fills are re-booked with the ledger code of this checkout. A session that
  ran older code can show `ledger_not_reproduced` where the old code behaved differently;
  that is a true statement about the recorded books, not necessarily about today's code.
- **Sleeve state between entries.** The sleeve position table is current-state only; the
  sleeves are rebuilt from the append-only sleeve ledger.
- **Time of day of non-trade activity.** The broker gives a date; it is placed at 00:00 New York.
- **Share-changing corporate actions** (splits, transfers): flagged, not modelled.
- **Anything after the cut-off.**

## Activity file format

One JSON object per line; unknown keys are ignored. A trade:

```json
{"id": "20261103205652123::9f1c", "activity_type": "FILL", "transaction_time": "2026-11-03T20:56:52.123Z", "type": "fill", "price": "331.52", "qty": "3", "side": "buy", "symbol": "AAPL", "leaves_qty": "0", "order_id": "<broker order id>", "cum_qty": "3", "order_status": "filled"}
```

Anything else (dividend, fee, interest, journal):

```json
{"id": "20261103000000000::5b2e", "activity_type": "DIV", "date": "2026-11-03", "net_amount": "12.40", "symbol": "DIA", "qty": "48", "per_share_amount": "0.2583"}
```

Required for a `FILL`: `id`, `transaction_time`, `order_id`, `symbol`, `side`, `qty`, `price`.
Required otherwise: `id`, `activity_type`, `date`; `net_amount` when cash moved.

## The same check every night (not enabled)

`infra/ops/ledger_replay_nightly.sh` runs on the Box A host: it exports the activity from a
week before `LEDGER_REPLAY_FROM` to today, replays `LEDGER_REPLAY_FROM` .. today against the
live database (read-only transaction), and leaves `replay_<day>.txt`, `table_<day>.csv`,
`report_<day>.json` and `latest.txt` under `data/ledger_replay/`. Exit code as above, so a
red night marks the systemd unit failed.

It is **not** installed by `infra/ops/install_timers.sh`, and nothing in the platform reads
its result. To turn it on, after one working run on the real history has been read and the
exporter has worked once on Box A:

```ini
# /etc/systemd/system/ratp-ledger-replay.service
[Unit]
Description=RATP nightly ledger replay (books against the broker, every tick)
[Service]
Type=oneshot
User=ubuntu
WorkingDirectory=/home/ubuntu/Autonomous-Trading-Platform
Environment=LEDGER_REPLAY_FROM=<session after the last full resync you trust>
ExecStart=/home/ubuntu/Autonomous-Trading-Platform/infra/ops/ledger_replay_nightly.sh

# /etc/systemd/system/ratp-ledger-replay.timer
[Timer]
OnCalendar=Mon..Fri *-*-* 19:30:00 America/New_York
Persistent=true
[Install]
WantedBy=timers.target
```

19:30 ET is after the end-of-day chain (done by ~18:30) and before the 23:30 backup.
Check it with `systemctl list-timers ratp-ledger-replay.timer`,
`journalctl -u ratp-ledger-replay.service -n 40`, and `cat data/ledger_replay/latest.txt`.
A failed unit is the alert; nothing pages yet.

While the hold-back rule is in force do not enable it: the nightly run reads today's session.

## How the replay itself was checked

No real dump was available when this was built. The replay was checked on databases the
platform generates: the real trading cycle driven against the simulated broker for several
sessions, with the nightly broker reconciliation and a hand resync, then each known bug
re-created in a copy of the recorded data.

```bash
python -m pytest tests/application/ledger_replay tests/execution/test_alpaca_account_activities.py

# Postgres, four full sessions; needs an empty migrated database of its own
DATABASE_URL=postgresql+psycopg://ratp:<password>@localhost:5433/ratp_replay \
  PYTHONPATH=src:. python -m tests.utilities.ledger_replay_proof --work-dir /var/tmp/ledger-proof
```

The second command generates 312 ticks, copies the database once per scenario
(`ratp_replay_0` .. `_7`, dropped afterwards), and prints one line per scenario:

| Scenario | Must give |
|---|---|
| `clean` | exit 0, no difference on any tick |
| `late_fill` (broker fills after the poll, next tick applies it) | exit 0, `pending_fill` |
| `resync_holds_back_pending_fill` (the fixed resync) | exit 0 |
| `missed_fill` (Finding 21) | exit 2, `missed_fill`, red from the first reconciling tick after the fill |
| `partial_fill_applied_as_full` (Finding 23) | exit 2, `over_applied_fill`, red at that tick |
| `fill_the_ledger_refused` (Finding 23, the second sell) | exit 2, `fill_not_booked`, red at that tick |
| `resync_counts_pending_fill_twice` (Finding 25) | exit 2, `resync_double_count`, red at the next session's first tick |
| `two_runs_one_tick` (one tick books fills of two submitting runs) | exit 0, `pending_fill` |

Generated data is for finding bugs in the replay. It is never a score for the paper account.

## Found while building

When one tick applied a fill of one submitting run and then two fills of another run, the
cash book kept only the first run's fill: `CashSnapshotRepository.upsert` cleared
`recorded_at` on the second run's row and `get_latest()` returned the other row. Interleaved
runs lost a fill from positions too. It needs fills from two different ticks to be applied
by one tick, which is what the first tick after an unreconciled tick or after a night does.

Fixed afterwards: both snapshot repositories now stamp `recorded_at` on every write, so
the row written last is the one `get_latest()` returns. The replay runs the ledger code as
it is, so on today's code the `two_runs_one_tick` scenario is clean; `ledger_drops_fill`
stays as the class the replay names if the ledger code ever drops a fill again (a test puts
the bug back to prove it). Books recorded by the old code keep their gap; there the replay
can show `ledger_not_reproduced` at the tick where the fills fell out.
