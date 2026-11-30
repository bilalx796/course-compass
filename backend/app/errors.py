"""The one error format (docs/spec.md, API → Conventions).

Every non-2xx body is `{"error": {"code", "message", "fields"?}}`; `fields` only for 422.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

_DEFAULTS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "The request could not be read."),
    401: ("not_signed_in", "Please sign in."),
    403: ("forbidden", "Not available for your account."),
    404: ("not_found", "Not found."),
    405: ("method_not_allowed", "Not found."),
    409: ("conflict", "That conflicts with the current state."),
    422: ("validation_error", "Some fields are not valid."),
    429: ("rate_limited", "Too many attempts; try again later."),
    503: ("unavailable", "The service is not available right now."),
}


def error_response(
    status: int, code: str, message: str, fields: dict[str, str] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"code": code, "message": message}
    if fields is not None:
        body["fields"] = fields
    return JSONResponse(status_code=status, content={"error": body})


async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, default_message = _DEFAULTS.get(exc.status_code, ("error", "Something went wrong."))
    message = exc.detail if isinstance(exc.detail, str) and exc.detail else default_message
    # Starlette's own 404/405 details ("Not Found") are not user-facing text.
    if message in ("Not Found", "Method Not Allowed"):
        message = default_message
    return error_response(exc.status_code, code, message)


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if any(e.get("type") == "json_invalid" for e in errors):
        code, message = _DEFAULTS[400]
        return error_response(400, code, message)
    fields: dict[str, str] = {}
    for e in errors:
        # loc is like ("body", "credits") or ("query", "limit"); drop where it came from.
        loc = [str(p) for p in e.get("loc", ())[1:]] or ["request"]
        fields.setdefault(".".join(loc), str(e.get("msg", "Invalid value")))
    code, message = _DEFAULTS[422]
    return error_response(422, code, message, fields)


async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
    log.exception("Unhandled error", exc_info=exc)
    return error_response(500, "internal_error", "Something went wrong.")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled)
