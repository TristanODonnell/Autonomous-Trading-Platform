# Failure Modes

## Overview

This document describes the main failure modes currently relevant to the platform’s runtime flows and how the system behaves when they occur.

It focuses on actual implemented behavior first, while also calling out the intended behavior where the implementation is still incomplete.

---

## Ingestion Readiness Miss

### Intended Behavior

Earlier runtime and scheduler docs expected ingestion readiness to support skip, degrade, or halt behavior based on completeness and timing.

### Current Behavior

The current trading cycle only performs a deadline-based readiness check:
- before deadline → ready
- after deadline → `safe_mode=True`, reason `ingestion_deadline_missed`

If readiness fails:
- the cycle may skip evaluation when `skip_evaluation_on_ingestion_failure` is enabled
- otherwise it raises an error

Current limitations:
- no symbol-level skip
- no carry-forward data behavior
- no validation that required bars, universe snapshot, or corporate actions are actually present

---

## Order Submission Errors

### Current Behavior

During order submission:
- successful broker submission transitions an order from `NEW` to `SUBMITTED`
- submission exceptions transition the order to `REJECTED`

Retry behavior exists in the execution service for `httpx.HTTPError`, using exponential backoff.

Current limitations:
- retries are broader than the earlier design intended
- strategy state is not fully updated on broker rejection
- no full freeze hook is triggered on invalid execution semantics

---

## Invalid State Transitions

### Current Behavior

Both order and strategy state machines raise exceptions on invalid transitions.

However:
- invalid transitions do not currently trigger full freeze behavior
- required events like `ORDER_TRANSITION_INVALID` and `STRATEGY_TRANSITION_INVALID` are not emitted
- a transition error that escapes the trading cycle is an `ExecutionError`, so the cycle freezes trading (see Freeze Conditions)

So invalid transitions are detected, but the failure response is incomplete.

---

## Reconciliation Mismatch

### Intended Behavior

The original design expected reconciliation mismatches to:
- freeze trading
- cancel open orders
- emit reconciliation failure events
- require human acknowledgment before resuming

### Current Behavior

Current reconciliation is limited to tracked orders:
- it updates order statuses
- extracts new fills
- updates cash and position state

It does not:
- compare full positions vs broker
- compare cash/buying power comprehensively
- freeze trading on mismatch
- emit `RECONCILIATION_STARTED/PASSED/FAILED`
- require human acknowledgment

So full reconciliation failure handling is largely deferred.

---

## Freeze Conditions

### Intended Behavior

Freeze should occur for:
- reconciliation mismatch
- ingestion SLA breach
- broker connectivity instability
- kill switch activation
- invalid state transitions

### Current Behavior

The freeze is real since 2026-12-29 (it was a stub that printed a line and always
answered "not frozen").

- `TradingFreezeService.freeze_trading()` writes the single row of `trading_freeze_state`
  (reason, source, time) in its own transaction and an audit event `TRADING_FROZEN`.
  It never raises. If the row cannot be written, the process that asked stays frozen
  in memory and logs `trading_freeze.not_persisted` at critical level.
- `is_trading_frozen()` reads that row from the database every time. A state that
  cannot be read counts as frozen.
- The trading cycle asks at the start of a tick (a frozen tick is skipped whole: no
  evaluation, no orders, no reconciliation), before the submission step, and before
  each single order (`ORDER_BLOCKED_BY_TRADING_HALT`, reason `trading_frozen`).
- It is cleared only by a person: `atp controls clear-freeze --updated-by … --reason …`,
  `atp controls resume`, or Resume on the controls page. Releasing the kill switch does
  not clear a freeze under it; that takes a second resume. The freeze survives restarts.
- `GET /api/v1/controls/state` reports `trading_frozen`, `freeze_reason`, `frozen_by`,
  `frozen_at`, and shows a frozen platform as paused. `atp controls status`,
  `atp safety status` and the detailed health check report it too.

What calls it today:
- a reconciliation step that fails for any reason, including one broker read that
  times out (`FREEZE_TRADING_ON_RECONCILIATION_FAILURE`, default true);
- a `SafetyError`, `ExecutionError` or `PersistentInfrastructureError` that ends a tick;
- auto-demotion, when the candidate asks for a freeze.

Not done:
- an ingestion SLA breach and the kill switch do not set the freeze (the kill switch
  is its own stored halt and cancels working orders itself);
- a freeze does not cancel working orders, and while frozen their fills are booked
  only after the reset, by the first tick's reconciliation.

---

## Kill Switch and Runtime Gates

### Current Behavior

A kill switch service and runtime gate service exist, and the live trading gate can check them.

However:
- kill switch state is in-memory
- runtime gate state is in-memory
- order submission does not consistently invoke live gate checks
- paper runs do not receive the same enforcement path

This means safety-gate failure handling exists structurally but is not yet fully enforced at the actual execution boundary.

---

## Airflow and Scheduler Failure Handling

Current Airflow callbacks:
- print incidents
- do not persist structured failure artifacts
- do not emit the full scheduler event sequence

This means scheduler failures are visible in logs but not yet captured as a robust runtime incident stream.

---

## Operator Response Expectations

The older paper-mode operational playbook is still useful as the intended manual response model.

For critical incidents, it expects:
1. halt trading
2. snapshot internal state
3. snapshot broker state
4. record an incident report
5. require manual review before restart

It also prohibits direct DB edits and expects manual actions to be logged. That is useful as an operational target even though the automated runtime enforcement is not fully implemented yet.

---

## Current Summary

The most important current failure-mode reality is:

- failures are often detected
- some degraded paths exist
- the freeze is enforced and needs a person to clear it; the full acknowledgment / cancellation model described in the earlier runtime plans is not built

In other words, many failure conditions are recognized, but the response path is still partial or stubbed.
