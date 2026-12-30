"""The broker rig's tests.

The fast subset (seconds) runs in the normal suite. The long seeded runs carry the
``rig_soak`` marker and are skipped unless asked for::

    python -m pytest tests/broker_rig -m rig_soak -s
"""

from __future__ import annotations

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if "rig_soak" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="long rig run: select with -m rig_soak")
    for item in items:
        if "rig_soak" in item.keywords:
            item.add_marker(skip)
