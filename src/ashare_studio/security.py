"""Local Web security (X-Studio-Session memory token + same-origin check) and safe JSON."""

from __future__ import annotations

import json
import math
import secrets
from typing import Any
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import Response

SESSION_HEADER = "X-Studio-Session"
BOOTSTRAP_PATH = "/api/session/bootstrap"
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


def new_session_token() -> str:
    return secrets.token_urlsafe(24)


def _sanitize_json(obj: Any) -> Any:
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {str(k): _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json(v) for v in obj]
    return obj


class SafeJSONResponse(Response):
    """JSONResponse that cleanly converts NaN/Inf floats into JSON null."""

    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        cleaned = _sanitize_json(content)
        return json.dumps(cleaned, ensure_ascii=False, allow_nan=False).encode("utf-8")


def _is_allowed_origin(origin_or_ref: str | None) -> bool:
    if not origin_or_ref:
        return True
    parsed = urlparse(origin_or_ref)
    host = (parsed.hostname or "").lower()
    return host in LOOPBACK_HOSTS


async def protect_request(request: Request, call_next):
    """Enforce same-origin & memory session token on mutating API endpoints."""
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    origin = request.headers.get("origin") or request.headers.get("referer")
    if not _is_allowed_origin(origin):
        return SafeJSONResponse(status_code=403, content={"detail": "拒绝跨站来源请求"})

    if request.method in MUTATING_METHODS:
        expected = getattr(request.app.state, "session_token", "")
        provided = request.headers.get(SESSION_HEADER, "")
        if not expected or not secrets.compare_digest(provided, expected):
            return SafeJSONResponse(
                status_code=403,
                content={"detail": f"缺少或无效的本地会话令牌 ({SESSION_HEADER})"},
            )

    return await call_next(request)
