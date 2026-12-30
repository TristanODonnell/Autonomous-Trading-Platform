# Interview Study Revisit Backlog

**Date:** 2026-11-12
**Source:** the "🔁 Revisit: issues found" subsections of the Interview Study Notes (Parts 1 and 2, in `Claude outputs/`). Each bullet carries its study tag (`[domain.section #item]`) so it can be traced back to the note that explains it.
**Status:** as of 2026-12-29, 43 of 63 items are ticked (42 of them in the 2026-12-29 fix pass) and 20 boxes are open. Of the open ones, 16 are fixed on branch `claude/money-proof` and wait for a check only the owner can make (a look at live Grafana, a paper or Box A run, a migration at deploy, the 5c parity run), and 4 are partly fixed there. None is untouched. `claude/money-proof` is pushed but not merged to `main` and not deployed. Of the 42 new ticks, 8 are research items that pull requests #181, #197 and #201 had already fixed or closed on `main`; the other 34 rest on commits and tests that exist only on the branch (whole suite at `af67816f9`: 8,512 tests, 8,497 passed, 0 failed, 10 skipped, 5 expected-fail; GitHub CI run 52484005799 on that commit: every job passed), not on anything seen on Box A, and the rehearsal rule below still applies before any of it lands there. Each item's commit and evidence are in the Fix log. The fix pass also found 61 things that are not in this backlog, listed after the Fix log: 21 are fixed on the branch (19 of them still need a paper rehearsal) and 40 are open.

While studying the codebase for interviews I read every layer closely enough to find real defects, stale docs, and gaps. This file collects them in one place so they survive the study notes, which are not tracked in git. Paths are relative to `src/autonomous_trading_platform/` unless noted.

**How to use**

- Tick the box when the fix has merged and been verified (test, dashboard, or Box A check named in the bullet).
- Items marked **(confirmed)** were reproduced during the study (snippet, sandbox, or saved data). The rest were found by reading and should be reproduced before fixing.
- Follow the same rehearsal rule as `pre-launch-deployment-plan.md`: anything touching `safety/`, `execution/`, or the rebalance path gets a test first and is run on paper before it lands on Box A.
- **Scheduled elsewhere (2026-11-12):** the research-side items are folded into `research-generation-plan.md` Step 0 with their tags: all of section 7 (R1, R3, R7, R8, R9, the cache-hygiene follow-up), [6.5 #1, #2, #5, #8] as D2, [9.8 #5] under R4, and [1.8 #1, #4, #7] under the research-observability follow-up. Tick those in both files. Everything else here (observability buckets and Loki filters, CI, reliability, data layer, safety) stays on this list and follows the pre-launch plan's bug classes: idempotency and safety gaps are P1 for the deployment track.

**Domains:** 1 Observability · 2 Testing and CI/CD · 3 Reliability · 5 Architecture and data layer · 6 Parquet layer · 7 Determinism and research funnel · 8/9 Safety and governance

---

## Suggested order

Quick, low-risk, high-value first. Each line points at the tagged bullets below.

1. **Observability correctness** — histogram buckets [1.8 #7], Loki filters [1.8 #8, #9], the dashboard that never loads [1.8 #1]. Half a day; every latency panel is wrong until this lands.
2. **Data-layer footguns** — `upsert()` skipping JSONB [5.8 #1], missing model imports [5.8 #2], `get_session()` leak [5.8 #3]. Each one can silently corrupt a migration or a row.
3. **Idempotency and the rebalance lock** — [3.8 #1, #4, #5, #7]. These are the duplicate-order risks on the live path.
4. **Safety gaps** — empty allowlist [9.8 #1], kill switch skipped without account ID [9.8 #4], drawdown limit unwired on backtest [9.8 #5].
5. **CI hardening** — [2.4] items. Mechanical, no product risk.
6. **Parquet integrity** — [6.5] items, compaction data loss first.
7. **Research determinism** — [7.10] and [7.5] items. Biggest design work; MC and stage resume need tests before changes.

---

## 1. Observability

- [ ] **[1.8 #7]** Every histogram uses the OTel default buckets, which are sized in ms while durations are recorded in seconds, so p95 reads about 4.75s regardless of real latency. Add a View in `observability/telemetry.py` with second-scale boundaries (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10). *Fixed on claude/money-proof (d8a6cb663); still needs: the latency panels looked at on live Grafana, over a window that starts after the deploy (old and new buckets mix before it).*
- [ ] **[1.8 #8]** The Loki correlation filter on 6 dashboards matches nothing. Change to `{service_name=~".+"} | correlation_id="$correlation_id"` and drop `| json`. *Fixed on claude/money-proof (8e987d03a); still needs: the six log panels and one "Loki by correlation_id" link opened on live Grafana.*
- [ ] **[1.8 #9]** `loki_link()` in `observability/correlation_links.py` uses `correlation_id` as a stream selector. Same fix as above. *Fixed on claude/money-proof (63cd6cd90); still needs: one `loki_link` from the runtime API opened on live Grafana.*
- [ ] **[1.8 #1]** `research_pipeline.json` sits in `grafana/provisioning/dashboards/` and uses `${DS_PROMETHEUS}`, so it never loads. Move it to `grafana/dashboards/` and replace the import variable. *Fixed on claude/money-proof (9a7b5b4eb); still needs: "Research Pipeline" opened on live Grafana (it has never been seen loaded).*
- [x] **[1.8 #2]** `make_dashboards.py` hardcodes `C:\Users\Tristan\...`. Use a path relative to the repo.
- [x] **[1.8 #3]** Fix copy-paste metric descriptions (`ratp_position_scaling_absent_total`, `ratp_average_portfolio_correlation`, `ratp_diversification_ratio`, `ratp_mvo_turnover`) and fill in the empty ones (`correlation_cluster_count`, `portfolio_volatility_estimate`, `strategy_risk_contribution`, `risk_budget_utilization`). *Not a defect on claude/money-proof: each of the eight already had its own full description. A test now holds that (920ad7782).*
- [ ] **[1.8 #4, 7.10 #9]** State values are recorded as histograms (`ratp_portfolio_governance_paused`, `ratp_drawdown_governance_state`, `ratp_portfolio_peak_equity`, research stage survivor counts). Change them to observable gauges or counters. *Fixed on claude/money-proof (c431afc96); still needs: the two Research Pipeline panels (survivor funnel, pass rate) looked at on live Grafana, and any saved query that reads the old `_bucket` series moved to the gauge names.*
- [ ] **[8.8 #3]** Check whether the 18 alerts route anywhere (Alertmanager or a Grafana contact point). If not, add routing. *Fixed on claude/money-proof (b31f756d1) as an opt-in overlay, `docker-compose.alerting.yml`; still needs: `OWNER_ALERT_WEBHOOK_URL` set and the overlay started on Box A, and one alert seen to arrive. Until then the rules (19 now) notify nobody.*

## 2. Testing and CI/CD

- [x] **[2.1]** Replace the 6 runtime "scenario didn't happen" skips (settlement ×4, dividend, rebalance no-op) with fixtures that guarantee the scenario, and assert instead of skipping.
- [x] **[2.2]** Add a real Postgres test for `pg_try_advisory_xact_lock` with two connections, where the second must skip.
- [x] **[2.3]** `test_unmapped_contracts_or_models_are_documented` only checks the list is non-empty. Loop over `Base.metadata.tables` and assert each table is either paired or listed.
- [x] **[2.3]** The schema-drift fixture sets `os.environ["DATABASE_URL"]` directly. Use `monkeypatch`.
- [x] **[2.3]** Add `alembic check` to CI, plus a downgrade then upgrade round-trip test.
- [x] **[2.4]** Add a CI job running `pre-commit run --all-files` (ruff, mypy).
- [x] **[2.4]** Align versions: CI tests on Python 3.12 but prod runs 3.11, and CI installs from pyproject ranges while prod uses the pinned `requirements.txt`.
- [x] **[2.4]** Add a Docker build step to CI.
- [x] **[2.4]** Add a pip cache, a coverage report (`pytest-cov` is already installed), and `pytest-xdist`.
- [x] **[2.4]** Pin GitHub Actions to commit SHAs, especially `appleboy/ssh-action`.

## 3. Reliability

- [ ] **[3.8 #1]** The 15-minute idempotency window uses `StubOrderActivityReader`, which always returns `False`. Write a real reader that queries `order_intents` by key and time window, and wire it in at `trading_cycle_common.py:502`. The same stub feeds the throttle. *Fixed on claude/money-proof (99f0c7540); still needs: a paper rehearsal, and `MAX_ORDERS_PER_HOUR` on Box A (60) reviewed, because it now really counts earlier ticks.*
- [ ] **[3.8 #2]** Check the Alpaca client-order-ID lookup in `execution/clients/alpaca_broker_client.py` against the docs (`GET /v2/orders:by_client_order_id?client_order_id=...`), then test it on a paper account. *Partly fixed on claude/money-proof (a0ef3b549): the lookup uses the documented route, checked against the official SDK; still needs: the opt-in paper test run once with paper keys (`tests/external/alpaca/test_alpaca_paper_smoke.py::test_real_alpaca_order_lookup_by_client_order_id_smoke`).*
- [ ] **[3.8 #3]** Order IDs include `run_id`, so they only dedupe within one run. Check when the bar checkpoint commits relative to submission. Consider seeding IDs with strategy, bar, symbol and side instead. *Partly fixed on claude/money-proof (3952f0eb8): the idempotency key no longer includes the run id; `client_order_id` and `intent_id` are still seeded with it; still needs: the owner's decision on run-independent order IDs, with a paper test of how the broker treats a reused id.*
- [x] **[3.8 #5]** The rebalance checks the retry and interval guards before taking the advisory lock. Take the lock first, then run every check inside it.
- [x] **[3.8 #4]** The rebalance row guard is invisible to other sessions under READ COMMITTED. Either commit a lease row in its own transaction or remove the guard and update the comment.
- [x] **[3.8 #6]** Add `skipped_kill_switch` to `_TERMINAL_STATUSES`, and have production callers pass `rebalance_run_id`.
- [x] **[3.8 #7]** `SorUnitOfWork.__exit__` commits or rolls back even when it didn't open the transaction. Only do so when `_started_transaction` is true, or use `begin_nested()` for inner scopes.
- [ ] **[3.8 #8]** Treat 5xx responses like transport errors: look the order up before retrying. *Fixed on claude/money-proof (cc73e63ad, 80aad3c79); still needs: [3.8 #2] proven on paper, because that lookup is what decides "do not send again".*
- [x] **[3.8 #9]** Add a test or comment ensuring nothing commits between taking the rebalance lock and the final commit.
- [x] **[3.8 #10]** Add jitter to the order retry backoff.

## 5. Architecture and data layer

- [x] **[5.8 #1] (confirmed)** `upsert()` silently skips the `metadata` JSONB column. Iterate `sa.inspect(Model).column_attrs` and use `attr.key`. The same loop is in 23 repository files. Only `fills` and `order_intents` are affected, but fix the pattern everywhere.
- [x] **[5.8 #2]** `storage/sor/models/__init__.py` is missing 7 model imports (`drawdown_governance_ladder_state`, `drawdown_governance_ladder_transition`, `feature_dataset_versions`, `fill_quality_metrics`, `shadow_comparison_snapshots`, `shadow_divergences`, `shadow_runs`), so autogenerate would try to drop those tables. Add the imports plus a test that every model file is imported.
  - **(confirmed 2026-11-19)** Loaded the way `infra/db/alembic/env.py` loads them, the models declared 83 tables and these seven were not among them. Seen from a test first: `test_reset_clears_state_but_keeps_pulled_dataset_versions` failed when its file ran alone (`fill_quality_metrics` missing from the test database) and passed in the full suite, where another test file imports the model.
  - Fix written 2026-11-19 on `research/package-b-timeline-export` (the user: "Now, own commit"): the seven imports, `worker_result_submissions` added to `__all__` (imported, not listed), and `tests/storage/test_sor_models_package.py`, which reads the package's source, so it does not depend on which other tests ran, and asks a fresh interpreter for the tables known after `from ...models.base import Base`. The test failed before the imports and named the seven. Not checked: `alembic revision --autogenerate` against Postgres, which would also show whether any of the seven models differs from its migration. Tick after the merge, with that check.
  - **Merged and checked 2026-11-19** (PR #192, `7e02d071e`, on A and B). On A the running app and scheduler know 90 tables (83 plus the seven). On B, against Postgres at head `cc77dd88ee99`, Alembic's own comparison (`compare_metadata`, the read-only half of autogenerate, no file written) proposes **no table to drop**. Box ticked.
- [ ] **[found 2026-11-19, beside 5.8 #2]** The same comparison lists **127 differences** between the models and the migrated schema, none of them a table: 62 column types (`modify_type`, on `signals`, `cash_snapshots`, the snapshot and factor tables, among others), 50 indexes in the database the models do not declare (`remove_index`), 6 indexes the models declare that the database lacks (`add_index`, on `fill_quality_metrics` and `portfolio_construction_runs`), 5 foreign keys in the database the models do not declare (`remove_fk`, on `checksums`, `ingestion_runs`, `missing_bar_incidents`, `symbol_date_coverages`) and 4 constraints. They predate PR #192, which changed no column or index. Not triaged: which are real (a model and a migration that disagree) and which are how the comparison reads a type. Until it is, a generated migration has to be read line by line, because it would carry these. The existing schema-drift tests compare contracts with models, not models with the database. Saved output: `~/rehearsals/reset_check_20261119/autogenerate_compare.txt` on Box B. *Fixed on claude/money-proof (707075041, 76b872475): 127 differences to 0, 68 in the models and 59 by migration `ee21ff32aa43`; still needs: table sizes checked on Box A and Box B before the deploy (the migration rewrites ten tables under an exclusive lock), then `alembic check` clean on both after it.*
- [x] **[5.8 #3]** `get_session()` returns instead of yielding, so the session never closes. Change to `s = SessionLocal(); try: yield s; finally: s.close()`, and stop rebuilding the sessionmaker on every call. *Done another way (de09bae51): `get_session()` stays a plain factory with the sessionmaker built once, and routes take `Depends(get_request_session)`, which yields and closes.*
- [x] **[5.8 #4]** 13 write endpoints have no role check (the metadata writes and the operations/alerts actions). Add `require_*` dependencies plus a test that every non-GET route declares one.
- [x] **[5.8 #5]** Add import-linter contracts to CI for the layer rule. 51 services import ORM models directly, and `contracts/validators/dataset_version.py` imports `storage.parquet`.
- [ ] **[5.6, 5.8 #7]** Generate frontend TS types from `/openapi.json` with `openapi-typescript` instead of hand-copying them. *Partly fixed on claude/money-proof (fd38d6620): `scripts/generate_frontend_api_types.sh` and a CI job generate the types (the job passed in GitHub CI run 52484005799); the frontend still uses the hand-written ones and the job is not a gate; still needs: the frontend to import the generated file.*
- [ ] **[5.8 #8]** Change `market_bars.volume` to `BigInteger`. Consider `Numeric` for `adjustment_factor`. *Fixed on claude/money-proof (6983f56db) for `volume`; `adjustment_factor` was considered and left as double; still needs: the size of `market_bars` checked on Box A and Box B before the deploy (migration `dd10ee21ff32` rewrites the table under an exclusive lock).*

## 6. Parquet layer

- [x] **[6.5 #2]** Compaction in `platform_replay/ingestion_hooks.py` deletes fragments it failed to read. Delete only the fragments that were read successfully, and log or raise on read errors.
- [x] **[6.5 #1]** The reader ignores fragments once `data.parquet` exists. Read each file separately, normalize with `_with_partition_columns`, then concat.
- [x] **[6.5 #4]** `bar_chunk_writer_service.py` rewrites `data.parquet` in place. Write to a temp file, then `os.replace`.
- [x] **[6.5 #5] (confirmed)** The table checksum depends on chunk layout. In `compute_checksum.py`, `sort_by` the key columns and `combine_chunks()` before hashing.
- [x] **[6.5 #3]** Live appends overwrite `_metadata.json` with only the last cycle's checksum and row count. Accumulate them, or write them at end of day.
- [ ] **[6.5 #6]** Call `_verify_file_checksums` somewhere on Box A, and clean up `checksums` rows that point at deleted fragments after compaction. *Fixed on claude/money-proof (c15ff9543); still needs: the first end-of-day `rolling_raw_bars` step on Box A watched (`checksum_verification` in its output, with `files_verified` above zero).*
- [x] **[6.5 #8]** Partition dates use UTC dates. Use the exchange date (ET).
- [x] **[6.5 #9]** Update `docs/backend/storage-lineage/storage.md`, which says the dataset version model, checksums and lineage don't exist.
- [ ] **[6.4]** Small files: buffer the day's bars and write once at end of day, or compact the daily version as an EOD step. *Fixed on claude/money-proof (26851e5fd); still needs: one real end-of-day run on Box A (`daily_compaction` in the `rolling_raw_bars` output), with the [6.5 #1] reader fix on Box B before or with it.*

## 7. Determinism and research funnel

- [x] **[7.10 #1] (confirmed)** Monte Carlo runs are identical copies (seen in saved Parquet rows). Give MC something to vary: seeded partials, rejections and touch probability for MC only, or `shuffle_timestamp` or a block bootstrap, or per-run cost perturbation. Add a real-engine MC smoke test asserting `sharpe_dist.std > 0`.
- [x] **[7.10 #3]** Stage resume is wrong in both directions. Store the pass/fail verdict or the `cached_run_id` with the checkpoint, rehydrate and re-filter on resume, and add tests where a strategy that failed before the crash still fails and a partial resume keeps earlier passes. *Closed by another design (plan R3, PR #201): no verdict is stored; a completed run is read back whole and judged again.*
- [x] **[7.10 #2]** Wire `ResearchCheckpointService` and `SimulationResultCache` into `from_dict()` and `_build_replay_experiment_definition`. *Closed by decision (plan R3, PR #201): neither is wired; the switch is `SimulationRunner.reuse_completed_runs()`.*
- [x] **[7.10 #4]** Add the cache key's `key_id` to the checkpoint identity (it's missing seed, symbols, date range and cost model). *Closed by another design (plan R3, PR #201): the identity is the run id plus a fingerprint on the run's row; the cache's `key_id` is not used.*
- [x] **[7.10 #5]** Add the git SHA or an engine version string to the cache key. *Done on the path real runs take (PR #201): the code version is in the reuse fingerprint. The unwired `SimulationCacheKey` still has none.*
- [x] **[7.10 #6]** Use `derive_seed(... trial_id=run_index)` in the MC stage instead of `base_seed + run_index`.
- [ ] **[7.10 #8]** Rename `settlement_days` to `settlement_bars`, or convert days to bars with `BARS_PER_DAY`. *Fixed on claude/money-proof (b34876714) by the rename; still needs: the 5c parity check re-run (plan R8's verify), which needs the owner's boxes.*
- [ ] **[7.5 #1]** Fills draw from one RNG stream in intent order, so adding a symbol changes other symbols' fills. Derive a keyed RNG per decision from (run seed, `intent_id`, bar timestamp, decision kind). *Fixed on claude/money-proof (5ded21318) behind a setting that is off (`stochastic_draw_mode`, default `positional`), keyed on what the order says rather than on `intent_id`; still needs: the owner's decision on the mode, then the 5c parity check re-run (plan R8's verify).*
- [ ] **[7.5 #2]** Raise if any stochastic probability is set and no seeded RNG was passed. Also fix `reset_for_run(rng=None)`, which keeps the old RNG. *Fixed on claude/money-proof (bfe08b914); still needs: the 5c parity check re-run (plan R8's verify), which needs the owner's boxes.*
- [x] **[7.10 #7]** Add fitness selection to `evolutionary_generator.py` (keep the top k by Sharpe and breed from them), or rename it to mutation search.
- [x] **[7.10 #10]** Fix the stale "42-day lookback" comment in the replay hook. The lookback is 90 days.
- [x] **[7.4]** Add a cross-process replay test that compares artifact checksums.

## 8/9. Safety and governance

Read `docs/architecture/safety-doctrine.md` before touching any of these.

- [x] **[9.8 #1]** An empty account allowlist allows every account. Require a non-empty list when the environment is LIVE.
- [x] **[9.8 #2]** Add `drawdown_ladder_mode` to Settings so the mode is explicit (it currently falls back to observe).
- [ ] **[9.8 #5]** Confirm nothing reads the 12% `max_drawdown_limit` on the backtest trading path. Wire it in, then rerun the two-year backtest with `ACTIVATE_KILL_SWITCH` or enforce. *Partly fixed on claude/money-proof (6aef78c2a): the limit is read on the trading and rebalance paths and tested; still needs: the two-year replay (`fixtures/platform/replays/long/two_year_full.yaml`) rerun in observe and in enforce. Behaviour change to accept or revert: the breaker now fires at the tighter of the two limits, 10% under code defaults, not 15%.*
- [x] **[9.8 #3]** The runtime arm is in memory per process. Check how arming reaches the scheduler, and persist it if it doesn't.
- [x] **[9.8 #4]** On the live path with no account ID, `RuntimeTradingGuardService` skips the kill switch check. Add the check.
- [ ] **[8.8 #1]** Add a test for the kill switch auto-trip on a portfolio drawdown breach. *Fixed on claude/money-proof (833f9bdae), with the defect the test found (no caller handed the drawdown service a kill switch); still needs: a paper rehearsal of `activate_kill_switch`.*

---

## Fix log

Record fixes here as they land: date, tag, commit, how it was verified.

| Date | Tag | Commit | Verified by |
|------|-----|--------|-------------|
| 2026-12-29 | [1.8 #7] | d8a6cb663 | awaiting: latency panels looked at on live Grafana, over a window that starts after the deploy |
| 2026-12-29 | [1.8 #8] | 8e987d03a | awaiting: the six log panels and one "Loki by correlation_id" link opened on live Grafana |
| 2026-12-29 | [1.8 #9] | 63cd6cd90 | awaiting: one `loki_link` from the runtime API opened on live Grafana |
| 2026-12-29 | [1.8 #1] | 9a7b5b4eb | awaiting: "Research Pipeline" opened on live Grafana |
| 2026-12-29 | [1.8 #2] | 2785586fb | `tests/observability/test_make_dashboards.py::test_output_directory_is_relative_to_the_script` |
| 2026-12-29 | [1.8 #3] | 920ad7782 (test only: not a defect) | `tests/observability/test_metric_declarations.py::test_no_two_instruments_share_a_description`, `::test_every_instrument_has_a_description` |
| 2026-12-29 | [1.8 #4, 7.10 #9] | c431afc96 | awaiting: the two Research Pipeline panels looked at on live Grafana; saved queries on the old `_bucket` series moved |
| 2026-12-29 | [8.8 #3] | b31f756d1 | awaiting: `OWNER_ALERT_WEBHOOK_URL` set, the alerting overlay started on Box A, one alert seen to arrive |
| 2026-12-29 | [2.1] | ac58f63ef | `tests/research/simulation/test_settlement_simulation.py::TestSettlementMaturation`, `tests/research/simulation/test_dividend_simulation.py::TestDividendCashApplication::test_dividend_log_records_expected_fields`, `tests/application/services/test_rebalance_concurrency.py::test_rebalance_id_embedded_in_override_reason` |
| 2026-12-29 | [2.2] | 47ac9430c | `tests/integration/test_rebalance_advisory_lock_postgres.py::test_second_connection_is_refused_while_the_first_holds_the_lock` |
| 2026-12-29 | [2.3] documented tables | c2149f181, 3a0fb539a | `tests/storage/schema_drift/test_contract_model_schema_drift.py::test_unmapped_contracts_or_models_are_documented` |
| 2026-12-29 | [2.3] fixture and `DATABASE_URL` | 6757e78d7, 055a2ae85 | `tests/storage/schema_drift/test_contract_model_schema_drift.py::test_migrated_engine_fixture_leaves_database_url_alone` |
| 2026-12-29 | [2.3] `alembic check`, round trip | 055a2ae85, f98b18254, 7a40fa5b3 | `tests/storage/test_migrations_postgres.py::test_downgrade_then_upgrade_ends_on_the_same_schema`, `tests/ci/test_workflows.py::test_ci_runs_alembic_check_after_migrating`; GitHub CI run 52484005799, job `test` (the `alembic check` step) |
| 2026-12-29 | [2.4] pre-commit job | b130a73d8 | `tests/ci/test_workflows.py::test_ci_runs_pre_commit_on_all_files`; GitHub CI run 52484005799, job `lint` |
| 2026-12-29 | [2.4] versions | a86c2056c, 1125f36ea | `tests/ci/test_workflows.py::test_workflows_use_the_production_python_version`, `::test_ci_installs_the_pinned_requirements_not_open_ranges`; GitHub CI run 52484005799, job `test` |
| 2026-12-29 | [2.4] Docker build | dde2ce552 | `tests/ci/test_workflows.py::test_ci_builds_the_production_docker_image`; GitHub CI run 52484005799, job `docker-build` (the image built and its checks passed) |
| 2026-12-29 | [2.4] cache, coverage, xdist | 14df82928 | `tests/ci/test_workflows.py::test_ci_tests_run_in_parallel_with_coverage_and_a_pip_cache`; GitHub CI run 52484005799, job `test` (`-n auto`, coverage uploaded) |
| 2026-12-29 | [2.4] action pins | 4ed0c7f54 | `tests/ci/test_workflows.py::test_every_action_is_pinned_to_a_commit`; GitHub CI run 52484005799 (the pins in `ci.yml`). The two deploy workflows have not run with theirs; the `appleboy/ssh-action` SHA matches tag v1.0.3 by `git ls-remote` |
| 2026-12-29 | [3.8 #1] | 99f0c7540 | awaiting: paper rehearsal; `MAX_ORDERS_PER_HOUR` reviewed on Box A |
| 2026-12-29 | [3.8 #2] | a0ef3b549 | awaiting (partly fixed): the opt-in paper test run once with paper keys |
| 2026-12-29 | [3.8 #3] | 3952f0eb8 | awaiting (partly fixed): owner's decision on run-independent order IDs, with a paper test |
| 2026-12-29 | [3.8 #5] | 4dd249a45 | `tests/integration/test_rebalance_lock_postgres.py::test_a_rebalance_that_finishes_while_another_is_starting_is_not_repeated` |
| 2026-12-29 | [3.8 #4] | 1364e1e40 (guard removed) | `tests/application/services/test_rebalance_concurrency.py::test_a_visible_running_row_does_not_block_the_rebalance` |
| 2026-12-29 | [3.8 #6] | 139545210 | `tests/application/services/test_rebalance_concurrency.py::test_retry_of_a_run_skipped_by_the_kill_switch_does_not_rebalance_later` |
| 2026-12-29 | [3.8 #7] | dcf1f9177 (inner scopes are savepoints) | `tests/storage/test_unit_of_work_nesting.py::test_inner_scope_does_not_commit_the_outer_scope_s_work` |
| 2026-12-29 | [3.8 #8] | cc73e63ad, 80aad3c79 | awaiting: [3.8 #2] proven on paper |
| 2026-12-29 | [3.8 #9] | b8b2b9138 | `tests/application/services/test_rebalance_concurrency.py::test_applied_rebalance_commits_once_after_taking_the_lock` |
| 2026-12-29 | [3.8 #10] | b30049ca3 | `tests/execution/test_order_execution_service.py::test_retry_waits_are_not_the_same_every_time` |
| 2026-12-29 | [5.8 #1] | 952aa2b59 | `tests/storage/test_repository_upsert_columns.py::test_upsert_onto_an_existing_row_writes_every_column` |
| 2026-12-29 | [found 2026-11-19, beside 5.8 #2] | 707075041, 76b872475 | awaiting: table sizes checked on Box A and Box B before the deploy; `alembic check` clean after it |
| 2026-12-29 | [5.8 #3] | de09bae51 | `tests/interfaces/rest/test_request_session_lifecycle.py::test_a_request_through_the_app_closes_its_session` |
| 2026-12-29 | [5.8 #4] | b57c97678 | `tests/interfaces/rest/test_write_routes_require_a_role.py::test_every_write_route_declares_a_role` |
| 2026-12-29 | [5.8 #5] | 40d48aa9e, 1125f36ea, 9589bcd64 | `tests/ci/test_import_contracts.py::test_lint_imports_passes`; GitHub CI run 52484005799, job `layers` |
| 2026-12-29 | [5.6, 5.8 #7] | fd38d6620 | awaiting (partly fixed): the frontend importing the generated types |
| 2026-12-29 | [5.8 #8] | 6983f56db | awaiting: `market_bars` size checked on Box A and Box B before the deploy runs migration `dd10ee21ff32` |
| 2026-12-29 | [6.5 #2] | 7a2da7a65 | `tests/storage/test_parquet_compaction_keeps_unread_fragments.py::test_an_unreadable_fragment_is_kept_and_the_readable_ones_are_compacted` |
| 2026-12-29 | [6.5 #1] | f2a4bac81 | `tests/storage/test_bar_reader_fragments_beside_data_file.py::test_bars_appended_after_a_compaction_are_read` |
| 2026-12-29 | [6.5 #4] | 8b4ad729e | `tests/storage/test_bar_chunk_writer_atomic.py::test_a_write_that_dies_leaves_the_month_file_as_it_was` |
| 2026-12-29 | [6.5 #5] | 15581fd1b | `tests/storage/test_table_checksum_canonical.py::test_the_same_rows_in_two_chunk_layouts_hash_the_same` |
| 2026-12-29 | [6.5 #3] | 1abb0c74b | `tests/storage/test_appended_version_metadata.py::test_the_row_count_is_of_every_append_not_the_last` |
| 2026-12-29 | [6.5 #6] | c15ff9543 | awaiting: first end-of-day `rolling_raw_bars` step watched on Box A |
| 2026-12-29 | [6.5 #8] | 8ce2767b1 | `tests/storage/test_bar_partition_exchange_date.py::test_the_writer_partitions_a_bar_by_its_exchange_date` |
| 2026-12-29 | [6.5 #9] | 580e77689 | docs only, no test: `docs/backend/storage-lineage/storage.md` read on the branch (it describes the version registry, checksums and lineage) |
| 2026-12-29 | [6.4] | 26851e5fd | awaiting: one real end-of-day run on Box A |
| 2026-12-29 | [7.10 #1] | PR #181 (15b4d4b9d); real-engine test 643cdb208 | `tests/research/pipeline/test_monte_carlo_stage.py::TestVerdict::test_distribution_is_real`, `tests/research/test_stage_gates_on_real_runs.py::test_monte_carlo_paths_differ_from_one_another_on_the_real_engine` |
| 2026-12-29 | [7.10 #3] | PR #201 (91d402695) | `tests/research/test_research_resume_on_real_runs.py::test_an_attempt_killed_partway_resumes_and_matches_an_uninterrupted_one`; plan R3, closed 2026-11-24 |
| 2026-12-29 | [7.10 #2] | PR #201 (91d402695), closed by decision | `tests/research/test_research_resume_on_real_runs.py::test_reuse_is_off_unless_asked_for`; plan R3, closed 2026-11-24 |
| 2026-12-29 | [7.10 #4] | PR #201 (91d402695); fill settings added by dba197c58, 11bbb48d9 | `tests/research/simulation/test_completed_run_reuse.py::test_what_the_run_id_leaves_out_changes_the_fingerprint` |
| 2026-12-29 | [7.10 #5] | PR #201 (91d402695) | `tests/research/test_research_resume_on_real_runs.py::test_a_run_made_by_other_code_is_simulated_again` |
| 2026-12-29 | [7.10 #6] | PR #181 (15b4d4b9d) | `monte_carlo_stage.py::_derive_seed` with window roles `mc_base` and `mc_bootstrap`; `tests/research/pipeline/test_monte_carlo_stage.py::TestVerdict::test_same_seed_same_verdict_different_seed_different_paths` |
| 2026-12-29 | [7.10 #8] | b34876714 | awaiting: 5c parity check re-run (plan R8's verify) |
| 2026-12-29 | [7.5 #1] | 5ded21318 | awaiting: owner's decision on `stochastic_draw_mode`, then the 5c parity check re-run |
| 2026-12-29 | [7.5 #2] | bfe08b914 | awaiting: 5c parity check re-run (plan R8's verify) |
| 2026-12-29 | [7.10 #7] | f2cac56e0 (renamed; no fitness selection added) | `tests/research/strategy_generation/test_mutation_search_naming.py::test_mutation_search_is_a_method_and_gives_what_evolutionary_gave` |
| 2026-12-29 | [7.10 #10] | PR #181 (e5bbab498) | a comment, no test: the "42-day" line is gone from `research_hooks.py`, where `DEFAULT_RESEARCH_LOOKBACK_DAYS = 90` |
| 2026-12-29 | [7.4] | PR #197 (b8fa569e1) | `tests/research/test_real_run_across_processes.py::test_two_processes_produce_identical_artifacts` |
| 2026-12-29 | [9.8 #1] | 71bd30eb7 | `tests/config/test_environment_policy.py::test_live_empty_allowlist_blocks_every_account` |
| 2026-12-29 | [9.8 #2] | b3b6f7840 | `tests/application/services/test_drawdown_ladder_mode_setting.py::test_the_mode_is_a_stored_operator_setting_that_defaults_to_observe` |
| 2026-12-29 | [9.8 #5] | 6aef78c2a | awaiting (partly fixed): two-year replay rerun in observe and in enforce |
| 2026-12-29 | [9.8 #3] | 51723019f | `tests/safety/test_runtime_gate_persistence.py::test_arm_in_one_instance_is_read_by_another_instance` |
| 2026-12-29 | [9.8 #4] | ef28a66f3 | `tests/safety/test_runtime_trading_guard_service.py::test_live_mode_without_account_id_blocked_by_kill_switch` |
| 2026-12-29 | [8.8 #1] | 833f9bdae | awaiting: paper rehearsal of `activate_kill_switch` |

## Found during the 2026-12-29 fix pass (not in this backlog)

From the "new findings" sections of the nine stream reports and the integration report, the broker rig's scenarios (`atp runtime broker-rig --scenario <name>`), and the follow-up pass that worked through them. One line each. Nothing is waiting on `claude/mp-followup` any more: it is merged into `claude/money-proof` (`64991570d`), so a fix named here is on that branch, which is not merged to `main` and not deployed. 61 findings: 21 fixed on the branch (19 of them need a paper rehearsal under the rehearsal rule above, because they touch `safety/`, `execution/`, the trading cycle or the bars it reads) and 40 open, each with the reason.

| Finding | Source | Status |
|---------|--------|--------|
| The cash ledger forks, and drops fills, when one tick books fills from two runs (the snapshot upsert sets `recorded_at` to null, so `get_latest` can return the older row) | rig `open_two_runs_fill_in_one_tick`; replay report | fixed on claude/money-proof (77f48860e); needs a paper rehearsal |
| A partial fill is booked at the order's running average price, not at what that piece executed for | rig `open_partial_fill_prices`; replay report | fixed on claude/money-proof (dc22ba6db); needs a paper rehearsal |
| An order the broker accepted just before the process died is never looked for after the restart; its fill is never booked | rig `open_process_death_after_submit` | fixed on claude/money-proof (957202402); needs a paper rehearsal |
| When every submit attempt fails ambiguously and the final lookup also fails, the order is booked as rejected although it may be live; nothing alerts on `order_state_unknown_after_submit_failure` | reliability report; rig `unknown_order_state_found_next_tick` | fixed on claude/money-proof (715b15c3d); needs a paper rehearsal |
| A submit response that is already partly filled is never booked | replay report; rig `submit_answer_already_partly_filled` | fixed on claude/money-proof (26a12160c); needs a paper rehearsal |
| A fill whose ledger update fails is saved and never applied to positions and cash | follow-up report; rig `ledger_update_fails_once_in_reconciliation` | fixed on claude/money-proof (fe4e9e570); needs migration `gg11hh33ii44` (table `unapplied_fills`) run before the new code trades, and a paper rehearsal |
| A broker update with a filled quantity and no price advances and closes the order with nothing booked | follow-up report; rig `fill_reported_without_a_price` | fixed on claude/money-proof (541546bd5); needs a paper rehearsal |
| An order the broker keeps reporting as filled without a price stays open for good; nothing escalates it | follow-up report | open: needs an escalation rule |
| A fill the ledger refuses every time stops all orders until a ledger resync, with no alert beyond the CRITICAL log, the audit event and the failed tick | follow-up report | open: fail-closed as intended; needs an alert |
| `atp execution reconcile-order` books its fill directly and does not move the sleeve ledger | follow-up report | open: old behaviour, not changed |
| `apply_reconciliation_result` sets `is_open=False` for a PENDING_CANCEL order, so the `atp execution` listings and the nightly open-order comparison do not show it | follow-up report | open: small |
| Broker dividends and fees are never booked to the paper or live account book | replay report | open: owner to decide whether to book them or accept the difference |
| A trading freeze stops nothing: `TradingFreezeService.is_trading_frozen()` always returns False | rig `open_freeze_does_not_stop_orders`; reliability report | fixed on claude/money-proof (463fd68cb); needs migration `ff10gg22hh33` and a paper rehearsal |
| `atp safety release-kill-switch` cleared a trading freeze when the kill switch was not on | follow-up report (its soak, seed 2) | fixed on claude/money-proof (62723f222); needs a paper rehearsal |
| Paused, disabled, mode-mismatch and frozen ticks skip reconciliation, so fills that arrive meanwhile are booked only after trading resumes | follow-up report | open: owner's rule to choose |
| The kill switch is not re-read between the orders of one tick | rig `open_kill_switch_between_orders` | fixed on claude/money-proof (ff5636a06); needs a paper rehearsal |
| The kill switch going on during a submit retry: the second try of a failed submit was sent with the switch on | rig `kill_switch_during_a_submit_retry`; follow-up report (its soak, seed 40) | fixed on claude/money-proof (6caa29ec0); needs a paper rehearsal |
| The kill switch marks working orders cancelled without sending a cancel; the order can still fill | rig `open_kill_switch_with_an_order_working` | fixed on claude/money-proof (1eb9230df); needs a paper rehearsal |
| A halt set from a process without broker keys cannot cancel: an order sent earlier in the same tick keeps working until the scheduler's next tick | follow-up report | open: limit of the cancel fix; the `app` container needs broker keys |
| One failed account read hands the drawdown guard the ledger's equity, and the peak can keep a number the account never had | rig `open_equity_read_failure_moves_the_peak` | fixed on claude/money-proof (92f6073e7); needs a paper rehearsal |
| The account ID the live gate checks is the placeholder "paper", also on a live run, so the live allowlist protects nothing | safety report (N1) | fixed on claude/money-proof (750e24ad9); needs a paper rehearsal |
| The portfolio drawdown guard fails open: any exception in it is logged once and the cycle trades | safety report (N2) | fixed on claude/money-proof (92f6073e7); needs a paper rehearsal |
| `portfolio_max_drawdown_pct`, `portfolio_drawdown_action` and `portfolio_drawdown_recovery_mode` cannot be set through the settings API or `atp settings set` | safety report (N4) | open: not started; SQL is the only way to set them |
| A stored live arm survives a kill switch release inside the arm window | safety report (N5) | open: owner's rule to choose (should a trip also disarm) |
| Exposure caps under-count: a position with no price counts as $0, and percent caps pass every order when equity is zero or missing | safety report (N6) | fixed on claude/money-proof (fcead4273); needs a paper rehearsal |
| Sector caps are never enforced on the trading path (no caller passes a sector map) | safety report (N7) | fixed on claude/money-proof (07ef13016): a sector cap with no sector map refuses buys; needs a paper rehearsal, and a symbol-to-sector map before any sector cap is set (none exists) |
| The unknown-sector policy `reject` also refuses a reducing sell of an unmapped symbol | follow-up report | open: seen while fixing N7, not started |
| An exit for a held name with no price in the bar is dropped, on every bar until a price comes back (not reproduced on a replay) | safety report (N8) | open: owner's rule to choose (which price, or an alert) |
| The nightly broker reconciliation gates nothing: a FAILED or DRIFTED result does not hold the next session | safety report (N9) | open: owner's rule to choose |
| The backtest broker (`simulated_broker_client.py`) has six silent `except Exception` blocks; a failed price or bar read in a replay is treated as no bar | safety report (outside the sweep) | open: not started; it can change replay results |
| An exit can be delayed by one bar: a sell refused in one run is not retried by another run of the same bar | reliability report | open: accepted on purpose (refusing is the safe side for duplicates), bounded to one bar |
| The portfolio review is not one unit: its swaps are committed by the re-weight before the review is recorded (read, not tested) | reliability report | open: not small (`rebalance()` commits the caller's session) |
| No index serves the new order-activity queries on `order_intents` (`timestamp`, `bar_timestamp`) | reliability report | open: needs a migration |
| The dry-run CLIs (`atp safety pre-trade-check`, the execution CLI) still use the stub order-activity reader | reliability report | open: not started; they place no orders |
| `MAX_PORTFOLIO_SYMBOL_PCT` and the sector cap settings are not in `.env.example` | follow-up report | open: small |
| `atp backtesting verify-auto-demotion` (deprecated) writes seed rows and operator settings into whatever database it points at, and a severe demotion there now also freezes trading in that database | follow-up report | open: not started; do not point it at Box A |
| The controls page change for the trading freeze (`frontend/src/pages/Controls.tsx`, `controlsService.ts`) has never been compiled | follow-up report | open: needs `npm run build` on the owner's machine (`package-lock.json` is out of step with `package.json`) |
| A worker token can read much of the API: 32 of the 69 authenticated GET routes declare no role | data-layer report | fixed on claude/money-proof (3726597a5); needs a check that Box B uses its worker token on the two worker routes only |
| `/portfolio/summary`, `/holdings` and `/allocation` swallow every broker exception and answer from the database with no sign | testing-ci report | open: not started |
| Stored JSON key order differs between SQLite (tests) and Postgres JSONB (live); the readers of about 140 JSONB columns were not audited for it | data-layer report | open: an audit of about 140 columns' readers |
| `adjustment_factor` loses its Decimal before the database (`float()` in the mapper, `float64` in Parquet) | data-layer report | open: needs the Parquet schema changed with it (an on-disk layout change) |
| `symbol_date_coverages` carries a plain index on exactly the columns of its unique constraint | data-layer report | open: harmless; dropping it needs a migration |
| The three earliest migrations still cannot be downgraded (the round trip covers 100 of 103) | testing-ci report | open: not started |
| 49 of 90 tables have no contract pair and were never reviewed, among them `kill_switch_state`, `reconciliation_snapshots`, `broker_account_snapshots` and the sleeve ledgers | testing-ci report | open: owner's review, table by table |
| The layer rule is broken more widely than counted: `contracts/` imports `governance.models.governance_state` in two places, beside the 139 service imports of ORM models | testing-ci report | open: not started |
| Two fragments holding the same `bar_id` are resolved by random file name, not by write time | parquet report | fixed on claude/money-proof (f54c7b645) for fragments written from now on; needs a paper rehearsal. Fragments already on disk keep the old name order: re-ingest a day whose correction was ingested before the deploy |
| With fragments only, the reader returned the same bar twice, once with each value | follow-up report (found while reproducing the row above) | fixed on claude/money-proof (f54c7b645); needs a paper rehearsal |
| Live daily versions are marked `validated` on every cycle with no checksum and no file rows until end of day | parquet report | open: small |
| `staged.py` temporary parts are named `_writing-<uuid>.parquet`; after a hard kill the publish upload would carry one | parquet report | open: checked and left alone (readers skip names that start with `_`; the publish uploads every file whatever its name, so a rename would not help) |
| A daily version published and then appended to is not published again | parquet report | open: small, existing behaviour |
| Checksum verification passes what it cannot check: a version with no rows, or rows that match no path on this box, is reported and does not fail the step | parquet report | open: small |
| There is no `atp datasets verify` command; verification runs in the end-of-day step only | parquet report | open: small |
| The cash, equity and position drift alerts are still weak: signed drift on a histogram that starts at 0, read as a p95 over `rate(...[10m])` | observability report | open: owner's decision on the alert design |
| The Tempo drill-down query `{ratp.correlation_id="..."}` is probably not valid TraceQL (not verified) | observability report | open: needs one link tried on live Grafana |
| `ratp_portfolio_drawdown_pct`, `ratp_drawdown_utilization` and `ratp_strategy_allocation_scalar` are still state values on histograms | observability report | open: not started |
| A state gauge keeps reporting its last value after the evaluation that sets it stops running | observability report | open: how a gauge behaves; the scheduler heartbeat alert covers a stalled loop |
| A carried-forward order and a fresh order for the same shortfall are both placed when the 5% volume cap bites (fills above the cap, costs paid twice) | research report | open: changes research results; owner decides |
| Fill ids are positional: one more symbol renumbers every later fill | research report | open: changing them changes artifact checksums |
| The unwired `SimulationResultCache` loses fields on reload and its key holds none of the random fill settings | research report | open: waits on plan R3's delete-or-keep decision |
| The rig's soak runner never clears a freeze, so a frozen world sends no more orders for the rest of its sessions | follow-up report | open: rig limit; see the soak note below |
| Four broker-rig checks written against main's defects were marked expected-fail once the [3.8 #8] and [3.8 #2] fixes were on the branch | integration report | fixed on claude/money-proof (337be3bc3, 9eafcee39): tests only, no rehearsal needed; no scenario carries an open label now |

Broker rig long soak (`atp runtime broker-rig --sessions 200 --seed 0 --faults soak --workers 2`), as the follow-up report measured it: 1,092 breaks of 12 kinds before the follow-up fixes, 46 of 1 kind after (`tick_failed`: one failed broker read fails its tick and asks for a freeze, which is by design). Caveat from the same report: the freeze is real now and the soak runner never clears it, so the 46 worlds that froze sent no more orders, and the final run put 1,848 orders at the broker against 2,448 (about a quarter fewer); the ledger kinds were already at 0 in the run before the freeze fix, at the full order count. Measured at `26a12160c`; after the two later fixes (`fe4e9e570`, `541546bd5`) only the fills and submit mixes were run again, 0 breaks each.

Left out of the table: findings the reports record as closed by their own commits on `claude/money-proof` (the kill switch auto-trip that was never wired, `833f9bdae`, under [8.8 #1]; the drift alerts' series name, `8fdc856af`; fill settings missing from the research reuse fingerprint, `dba197c58` and `11bbb48d9`; tests that reached the paper broker's host, `5e8730d71`; five broken migration downgrades and the logger leak, `055a2ae85`), findings that are items above ([3.8 #2], [3.8 #8], [2.1], [2.4]), and the fill after the 15:55 poll that stays unapplied overnight, which is by design.
