"""59 json columns -> jsonb, as the models declare them (backlog, found 2026-11-19)

Ten portfolio-construction and research tables were created with ``sa.JSON`` columns
while their models, written with them, say JSONB (as every other JSON column in the
schema is). ``alembic revision --autogenerate`` therefore proposed 59 ``modify_type``
changes in every generated migration.

Behaviour does not change. The models already bind these values as jsonb, so Postgres
has been parsing them as jsonb and then storing the result as json text: what is stored
today is already in jsonb's form (keys ordered and de-duplicated), and what is read
back is the same before and after. No stored value can fail the conversion for the
same reason.

Cost on a live database: each ``ALTER TABLE`` REWRITES its table once (all of a table's
columns are changed in one statement) while holding an ACCESS EXCLUSIVE lock, so the
table cannot be read or written until it finishes, and needs about the table's size
again in free disk. These tables hold snapshots and research runs, not orders or
fills. Check their sizes before deploying:

    SELECT relname, n_live_tup, pg_size_pretty(pg_total_relation_size(relid))
    FROM pg_stat_user_tables
    WHERE relname IN ('black_litterman_research_runs', 'correlation_snapshots',
        'covariance_snapshots', 'factor_exposure_snapshots', 'factor_neutralization_runs',
        'optimizer_runs', 'portfolio_factor_exposures', 'risk_budget_snapshots',
        'strategy_factor_exposures', 'strategy_quality_score_history')
    ORDER BY pg_total_relation_size(relid) DESC;

Each lock request gives up after 30 seconds (``lock_timeout``); the whole upgrade then
rolls back, nothing has changed, and it can be run again.

Downgrade converts back to json (another rewrite per table). The values survive it
unchanged.

Revision ID: ee21ff32aa43
Revises: dd10ee21ff32
Create Date: 2026-12-29

"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from alembic import context, op

revision = "ee21ff32aa43"
down_revision = "dd10ee21ff32"
branch_labels = None
depends_on = None

_LOCK_TIMEOUT = "30s"

# Every json column in the schema at dd10ee21ff32 (59 in 10 tables).
_COLUMNS: dict[str, tuple[str, ...]] = {
    "black_litterman_research_runs": (
        "benchmark_weights",
        "confidences",
        "constraints_used",
        "diagnostics",
        "metadata_json",
        "posterior_covariance",
        "posterior_returns",
        "prior_returns",
        "proposed_weights",
        "universe",
        "views",
    ),
    "correlation_snapshots": (
        "asset_universe",
        "clusters",
        "correlation_matrix",
        "top_correlated_pairs",
        "warnings",
    ),
    "covariance_snapshots": (
        "asset_universe",
        "covariance_matrix",
        "warnings",
    ),
    "factor_exposure_snapshots": (
        "concentration_diagnostics",
        "data_lineage",
        "factor_methodology",
        "portfolio_exposures",
        "sector_exposures",
        "strategy_exposures",
        "symbol_exposures",
        "warnings",
    ),
    "factor_neutralization_runs": (
        "binding_constraints",
        "config_json",
        "constraint_utilization",
        "constraint_violations",
        "exposure_reduction",
        "metadata_json",
        "original_weights",
        "post_exposures",
        "pre_exposures",
        "residual_exposure",
        "target_weights",
        "warnings",
    ),
    "optimizer_runs": (
        "asset_universe",
        "binding_constraints",
        "constraints_applied",
        "current_weights",
        "metadata_json",
        "target_weights",
        "warnings",
    ),
    "portfolio_factor_exposures": (
        "concentration_diagnostics",
        "exposures",
        "sector_exposures",
    ),
    "risk_budget_snapshots": (
        "metadata_json",
        "realized_risk_contributions",
        "recommended_weights",
        "strategy_universe",
        "target_risk_budgets",
        "warnings",
    ),
    "strategy_factor_exposures": (
        "exposures",
        "top_symbol_contributors",
    ),
    "strategy_quality_score_history": (
        "data_window",
        "score_components",
    ),
}


@contextmanager
def _bounded_lock_wait() -> Iterator[None]:
    """Fail fast on a lock we cannot get; put the previous setting back afterwards
    (alembic runs every pending migration in one transaction)."""
    if context.is_offline_mode():
        op.execute(f"SET LOCAL lock_timeout = '{_LOCK_TIMEOUT}'")
        yield
        op.execute("SET LOCAL lock_timeout = DEFAULT")
        return
    bind = op.get_bind()
    previous = bind.exec_driver_sql("SHOW lock_timeout").scalar_one()
    bind.exec_driver_sql(f"SET LOCAL lock_timeout = '{_LOCK_TIMEOUT}'")
    yield
    bind.exec_driver_sql(f"SET LOCAL lock_timeout = '{previous}'")


def _retype(target: str) -> None:
    """One ALTER TABLE per table, so each table is rewritten once, not once per column."""
    with _bounded_lock_wait():
        for table, columns in _COLUMNS.items():
            changes = ", ".join(
                f'ALTER COLUMN "{column}" TYPE {target} USING "{column}"::{target}'
                for column in columns
            )
            op.execute(f'ALTER TABLE "{table}" {changes}')


def upgrade() -> None:
    _retype("jsonb")


def downgrade() -> None:
    _retype("json")
