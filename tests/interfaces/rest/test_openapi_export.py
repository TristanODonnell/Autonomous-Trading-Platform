"""scripts/export_openapi.py and the type generation built on it ([5.6, 5.8 #7])."""

from __future__ import annotations

import json
import re
from pathlib import Path

from scripts.export_openapi import build_openapi_schema, main, render

REPO_ROOT = Path(__file__).resolve().parents[3]
GENERATE_SCRIPT = REPO_ROOT / "scripts" / "generate_frontend_api_types.sh"


def test_schema_describes_the_api_the_frontend_calls() -> None:
    schema = build_openapi_schema()

    assert schema["openapi"].startswith("3.")
    for path in (
        "/api/v1/portfolio/summary",
        "/api/v1/portfolio/holdings",
        "/api/v1/strategies/active",
        "/api/v1/system/health",
    ):
        assert path in schema["paths"], f"{path} is missing from the schema"
    assert "PortfolioSummaryResponse" in schema["components"]["schemas"]


def test_typed_routes_name_their_response_model() -> None:
    # This is what makes generated types worth having: the 200 response of a route is a
    # reference to a named model, not an untyped object.
    summary = build_openapi_schema()["paths"]["/api/v1/portfolio/summary"]["get"]
    response_schema = summary["responses"]["200"]["content"]["application/json"]["schema"]

    assert "$ref" in response_schema
    assert "PortfolioSummaryResponse" in response_schema["$ref"]


def test_export_is_deterministic() -> None:
    # Same code, same bytes: otherwise a generated file would change on every run.
    first, second = render(build_openapi_schema()), render(build_openapi_schema())

    assert first == second
    assert first.endswith("\n")
    assert json.loads(first)["paths"]


def test_main_writes_the_schema_to_the_output_file(tmp_path: Path) -> None:
    output = tmp_path / "nested" / "openapi.json"

    assert main(["--output", str(output)]) == 0

    assert json.loads(output.read_text(encoding="utf-8")) == build_openapi_schema()


def test_generator_script_pins_openapi_typescript_to_an_exact_version() -> None:
    script = GENERATE_SCRIPT.read_text(encoding="utf-8")

    match = re.search(r'^OPENAPI_TYPESCRIPT_VERSION="([^"]+)"$', script, re.M)
    assert match, "the script must name the openapi-typescript version it runs"
    assert re.fullmatch(r"\d+\.\d+\.\d+", match[1]), f"not an exact version: {match[1]}"
    assert "openapi-typescript@${OPENAPI_TYPESCRIPT_VERSION}" in script
    assert "export_openapi.py" in script


def test_generated_types_are_not_committed() -> None:
    ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert "frontend/src/types/api.generated.ts" in ignored
