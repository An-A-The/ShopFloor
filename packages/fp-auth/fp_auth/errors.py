"""Consistent JSON error handling for all FactoryPulse services."""
import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

_STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}


def _error_response(status_code: int, message: str, request_id: str) -> JSONResponse:
    code = _STATUS_CODES.get(status_code, "ERROR")
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "status": status_code,
                "request_id": request_id,
            }
        },
        headers={"X-Request-ID": request_id},
    )


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", f"req-{uuid.uuid4().hex[:8]}")
        response = _error_response(exc.status_code, str(exc.detail), request_id)
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", f"req-{uuid.uuid4().hex[:8]}")
        errors = exc.errors()
        messages = []
        for e in errors[:5]:
            loc = " → ".join(str(x) for x in e.get("loc", []))
            messages.append(f"{loc}: {e.get('msg', 'invalid value')}")
        message = "; ".join(messages) if messages else "Request validation failed"
        return _error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, message, request_id)

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", f"req-{uuid.uuid4().hex[:8]}")
        log.exception("Unhandled exception [request_id=%s]", request_id)
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "An unexpected error occurred. Please try again or contact support.",
            request_id,
        )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next: Any) -> Any:
        # Honour inbound X-Request-ID (e.g. from NGINX $request_id) for end-to-end correlation.
        # Fall back to a locally generated ID if the header is absent.
        inbound = request.headers.get("X-Request-ID")
        request_id = inbound if inbound else f"req-{uuid.uuid4().hex}"
        request.state.request_id = request_id
        # Propagate into the ContextVar so structured log records can include it.
        from fp_auth.middleware import _request_id_var
        token = _request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            _request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        return response
