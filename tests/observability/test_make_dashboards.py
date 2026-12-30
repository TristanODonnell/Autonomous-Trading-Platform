"""[1.8 #2] The dashboard generator must run from any checkout and stay in
step with the three JSON files it owns."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = REPO_ROOT / "infra/observability/grafana/make_dashboards.py"
DASHBOARD_DIR = REPO_ROOT / "infra/observability/grafana/dashboards"
GENERATED = ("infra.json", "trading-ops.json", "eod-pipeline.json")


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_dashboards", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Importing must not write anything: the files are written by main() only.
    spec.loader.exec_module(module)
    return module


def test_output_directory_is_relative_to_the_script(generator: ModuleType) -> None:
    assert generator.OUT == DASHBOARD_DIR
    source = GENERATOR.read_text(encoding="utf-8")
    assert "C:\\" not in source
    assert "Users" not in source


def test_generator_reproduces_the_committed_dashboards(
    generator: ModuleType, tmp_path: Path
) -> None:
    written = generator.write_dashboards(tmp_path)

    assert sorted(path.name for path in written) == sorted(GENERATED)
    for name in GENERATED:
        assert (tmp_path / name).read_text(encoding="utf-8") == (DASHBOARD_DIR / name).read_text(
            encoding="utf-8"
        ), f"{name} was edited by hand or the generator was not re-run"
