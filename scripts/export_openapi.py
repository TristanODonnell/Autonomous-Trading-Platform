"""Write the REST API's OpenAPI schema to a file, without starting a server.

    python scripts/export_openapi.py --output openapi.json

The schema is what `/openapi.json` serves: it is built from the FastAPI routes and their
Pydantic response models. scripts/generate_frontend_api_types.sh turns it into TypeScript
types for the frontend, so the frontend's types can come from the API instead of being
copied by hand.

Building the schema opens no database connection and makes no network call. The keys are
sorted, so the same code always writes the same bytes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# The REST package reads JWT_SECRET when it is imported. The schema does not depend on its
# value and this script serves no request, so a placeholder is enough when none is set.
os.environ.setdefault("JWT_SECRET", "openapi-export-placeholder-not-a-secret")


def build_openapi_schema() -> dict[str, Any]:
    from autonomous_trading_platform.interfaces.rest.app import create_app

    schema: dict[str, Any] = create_app().openapi()
    return schema


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="file to write; standard output when omitted",
    )
    args = parser.parse_args(argv)

    text = render(build_openapi_schema())
    if args.output is None:
        sys.stdout.write(text)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
