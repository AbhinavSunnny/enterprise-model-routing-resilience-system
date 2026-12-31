"""Request correlation middleware."""
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger(__name__)
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


class RequestTrackingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        supplied = (request.headers.get("X-Request-ID") or "").strip()
        request_id = supplied if _REQUEST_ID_RE.fullmatch(supplied) else str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "Request completed | id=%s | method=%s | path=%s | status=%s | duration_ms=%.2f",
                request_id, request.method, request.url.path,
                response.status_code, (time.perf_counter() - started) * 1000,
            )
            return response
        except Exception:
            logger.exception(
                "Request failed | id=%s | method=%s | path=%s | duration_ms=%.2f",
                request_id, request.method, request.url.path,
                (time.perf_counter() - started) * 1000,
            )
            raise
