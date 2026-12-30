from __future__ import annotations

import os
from collections.abc import Sequence

import jwt
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

# "worker" is Box B, the research box. Its token reaches the routes below and no other:
# they are everything the worker code calls (application/services/worker_result_client.py).
# The routes' own require_worker_or_admin still applies; this is the outer wall, so a read
# route that declares no role is not open to a token that lives on another machine.
VALID_ROLES = {"operator", "researcher", "risk_manager", "admin", "worker"}
WORKER_ROLE = "worker"
WORKER_ALLOWED_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/v1/worker/results"),
        ("GET", "/api/v1/worker/bench-inputs"),
    }
)
WORKER_REFUSED_DETAIL = (
    "The worker token may only post results and fetch bench inputs "
    "(POST /api/v1/worker/results, GET /api/v1/worker/bench-inputs)."
)

JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256")

# Routes that don't require authentication
PUBLIC_PATHS: Sequence[str] = [
    "/health",
    "/docs",
    "/openapi.json",
    "/redoc",
]


def _worker_may_call(request: Request) -> bool:
    """Exact method and exact path: no prefix match, so nothing added under /worker/
    later (the operator's listing of results is there already) is opened by accident."""
    return (request.method.upper(), request.url.path) in WORKER_ALLOWED_ROUTES


class JWTAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        if any(request.url.path.startswith(p) for p in PUBLIC_PATHS):
            return await call_next(request)

        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing or malformed Authorization header"},
            )

        token = auth_header.removeprefix("Bearer ")

        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        except jwt.ExpiredSignatureError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Token has expired"},
            )
        except jwt.InvalidTokenError as exc:
            return JSONResponse(
                status_code=401,
                content={"detail": f"Invalid token: {exc}"},
            )

        role: str | None = payload.get("role")
        if not role or role not in VALID_ROLES:
            return JSONResponse(
                status_code=403,
                content={"detail": f"Token must carry a valid role claim; got {role!r}"},
            )

        if role == WORKER_ROLE and not _worker_may_call(request):
            return JSONResponse(status_code=403, content={"detail": WORKER_REFUSED_DETAIL})

        request.state.user_id = payload.get("sub")
        request.state.role = role

        return await call_next(request)
