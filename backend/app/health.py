"""GET /api/health (docs/spec.md, API → Auth and profile). Anonymous."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.db import get_db_ping
from app.errors import error_response
from app.schemas.responses import Health, ok

router = APIRouter()


@router.get("/api/health", response_model=None, responses=ok(Health))
def health(
    request: Request, db_ping: Annotated[Callable[[], bool], Depends(get_db_ping)]
) -> dict[str, str] | JSONResponse:
    if not getattr(request.app.state, "ready", False):
        return error_response(503, "starting", "The service is starting.")
    if not db_ping():
        return error_response(503, "database_unavailable", "The database is not answering.")
    return {"status": "ok"}
