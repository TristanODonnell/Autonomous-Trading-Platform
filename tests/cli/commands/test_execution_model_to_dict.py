"""``atp execution`` prints ORM rows through ``_model_to_dict``.

Same fault as the repository upserts in backlog [5.8 #1]: it read ``getattr(row,
column.name)``, and for ``fills`` and ``order_intents`` the column ``metadata`` is the
attribute ``meta``, so the output carried SQLAlchemy's table registry (which is not JSON)
instead of the stored metadata.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from autonomous_trading_platform.cli.commands.execution import _model_to_dict
from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.storage.sor.models.fills import Fill


def test_model_to_dict_reports_the_metadata_column_of_a_fill() -> None:
    fill = Fill(
        fill_id="fill-1",
        broker_order_id="broker-order-1",
        intent_id=uuid.UUID(int=1),
        run_id=uuid.UUID(int=2),
        timestamp=datetime(2026, 1, 5, 15, 30, tzinfo=UTC),
        symbol="AAPL",
        side=Side.BUY,
        quantity=Decimal("3"),
        price=Decimal("101.5"),
        meta={"source": "reconciliation"},
    )

    payload = _model_to_dict(fill)

    assert payload["metadata"] == {"source": "reconciliation"}
    assert "meta" not in payload
    assert set(payload) == {column.name for column in Fill.__table__.columns}
    json.dumps(payload)  # the CLI prints this as JSON
