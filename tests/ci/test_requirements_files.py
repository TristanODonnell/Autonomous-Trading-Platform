"""requirements.txt (production) and requirements-dev.txt (CI and development) agree ([2.4]).

Production installs requirements.txt (see the Dockerfile). CI must test those same versions,
so it installs requirements-dev.txt, which has to be requirements.txt plus the test tools:
every production pin present, at the same version. Before this test the two files pinned ten
packages differently (charset-normalizer, greenlet, numpy, pandas, pydantic, sqlalchemy, ...)
and could not be installed together.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(?P<version>\S+)")


# requirements.txt was compiled on Windows, where click needs colorama. requirements-dev.txt
# is compiled on Linux, where it does not.
_WINDOWS_ONLY = frozenset({"colorama"})


def _pins(filename: str) -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in (REPO_ROOT / filename).read_text(encoding="utf-8").splitlines():
        match = _PIN.match(line.strip())
        if match:
            name = re.sub(r"[-_.]+", "-", match["name"]).lower()
            assert name not in pins, f"{filename} pins {name} twice"
            pins[name] = match["version"]
    return pins


def test_both_files_pin_something() -> None:
    assert len(_pins("requirements.txt")) > 50
    assert len(_pins("requirements-dev.txt")) > len(_pins("requirements.txt"))


def test_no_package_is_pinned_to_two_versions() -> None:
    production, development = _pins("requirements.txt"), _pins("requirements-dev.txt")

    conflicts = {
        name: f"requirements.txt {production[name]} != requirements-dev.txt {development[name]}"
        for name in sorted(production.keys() & development.keys())
        if production[name] != development[name]
    }

    assert not conflicts, (
        "the two files cannot be installed together; recompile requirements-dev.txt "
        f"(command in its header): {conflicts}"
    )


def test_dev_requirements_contain_every_production_pin() -> None:
    production, development = _pins("requirements.txt"), _pins("requirements-dev.txt")

    missing = sorted(production.keys() - development.keys() - _WINDOWS_ONLY)

    assert not missing, (
        "requirements-dev.txt must be requirements.txt plus the test tools, so that CI tests "
        f"the versions production runs. Missing: {missing}"
    )


def test_the_test_tools_ci_uses_are_pinned() -> None:
    development = _pins("requirements-dev.txt")

    for tool in (
        "pytest",
        "pytest-asyncio",
        "pytest-cov",
        "pytest-xdist",
        "ruff",
        "mypy",
        "pre-commit",
        "import-linter",
    ):
        assert tool in development, f"{tool} is not pinned in requirements-dev.txt"
