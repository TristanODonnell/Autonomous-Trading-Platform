"""The layer rules in .importlinter ([5.8 #5]).

`lint-imports` enforces the rules; CI runs it. These tests guard the rule file itself: the
lists of existing violations may only shrink, and nobody widens a rule with a wildcard.
"""

from __future__ import annotations

import configparser
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / ".importlinter"
_PREFIX = "importlinter:contract:"

# The number of existing violations each rule tolerates, counted on 2026-12-29. These
# numbers only go down: when an import is fixed, lint-imports makes you delete its line (an
# ignore that matches nothing is an error), and you lower the number here to match.
# Raising one means a new import broke a layer rule; fix the import instead.
IGNORED_IMPORT_CEILINGS: dict[str, int] = {
    "contracts-are-the-bottom": 3,
    "storage-below-application": 0,
    "application-below-interfaces": 4,
    "nothing-imports-the-entry-points": 1,
    "services-use-repositories-not-orm": 139,
}


def _contracts() -> dict[str, dict[str, str]]:
    parser = configparser.ConfigParser()
    parser.read(CONFIG, encoding="utf-8")
    return {
        section.removeprefix(_PREFIX): dict(parser[section])
        for section in parser.sections()
        if section.startswith(_PREFIX)
    }


def _lines(value: str | None) -> list[str]:
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def test_the_expected_contracts_exist() -> None:
    contracts = _contracts()

    assert set(contracts) == set(IGNORED_IMPORT_CEILINGS)
    for name, contract in contracts.items():
        assert contract["type"] == "forbidden", name
        assert _lines(contract["source_modules"]), name
        assert _lines(contract["forbidden_modules"]), name


@pytest.mark.parametrize("name", sorted(IGNORED_IMPORT_CEILINGS))
def test_the_list_of_tolerated_violations_only_shrinks(name: str) -> None:
    ignored = _lines(_contracts()[name].get("ignored_imports"))
    ceiling = IGNORED_IMPORT_CEILINGS[name]

    assert len(set(ignored)) == len(ignored), f"{name}: duplicate lines"
    assert len(ignored) <= ceiling, (
        f"{name}: {len(ignored)} ignored imports, ceiling {ceiling}. A new import broke this "
        "layer rule and was added to the ignore list. Fix the import instead."
    )
    assert len(ignored) == ceiling, (
        f"{name}: {len(ignored)} ignored imports, ceiling {ceiling}. An import was fixed: "
        "lower the ceiling in IGNORED_IMPORT_CEILINGS to match."
    )


def test_tolerated_violations_are_exact_imports_not_patterns() -> None:
    # One line, one import. A wildcard would let new violations in unnoticed.
    for name, contract in _contracts().items():
        for line in _lines(contract.get("ignored_imports")):
            importer, arrow, imported = line.partition(" -> ")
            assert arrow and importer and imported, f"{name}: not `a -> b`: {line!r}"
            assert "*" not in line, f"{name}: wildcard in {line!r}"
            assert importer.startswith("autonomous_trading_platform."), line
            assert imported.startswith("autonomous_trading_platform."), line


def test_services_rule_lists_only_services_importing_orm_models() -> None:
    for line in _lines(_contracts()["services-use-repositories-not-orm"].get("ignored_imports")):
        importer, _, imported = line.partition(" -> ")
        assert importer.startswith("autonomous_trading_platform.application.services."), line
        assert imported.startswith("autonomous_trading_platform.storage.sor.models"), line


def test_lint_imports_passes() -> None:
    """Runs import-linter when it is installed (it is in requirements-dev.txt and in CI)."""
    try:
        import importlinter  # noqa: F401
    except ImportError:
        if os.environ.get("CI"):
            pytest.fail("import-linter is not installed in CI; it is in requirements-dev.txt")
        pytest.skip("import-linter is not installed (pip install -r requirements-dev.txt)")

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(REPO_ROOT / "src"), env.get("PYTHONPATH")])
    )
    completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [
            sys.executable,
            "-c",
            "import sys; from importlinter.cli import lint_imports_command; "
            "sys.exit(lint_imports_command())",
            "--config",
            str(CONFIG),
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout[-6000:] + completed.stderr[-2000:]
