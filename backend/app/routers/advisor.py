"""POST /api/advisor/ask (docs/spec.md, API → Advisor; AI pipeline → Advisor flow)."""

from __future__ import annotations

import time
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai import advisor
from app.ai.client import ModelUnavailable
from app.auth import CurrentUser, require_role
from app.db import get_session
from app.errors import error_response
from app.schemas.responses import AdvisorAnswer, ok
from app.student import get_today

router = APIRouter(dependencies=[Depends(require_role("student"))])
Db = Annotated[Session, Depends(get_session)]
Today = Annotated[date, Depends(get_today)]


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, Field(max_length=5000)]  # checked again after trimming


@router.post("/api/advisor/ask", response_model=None, responses=ok(AdvisorAnswer))
def ask(body: AskIn, request: Request, user: CurrentUser, db: Db, today: Today) -> Any:
    started = time.monotonic()  # the 60 s deadline runs from here
    settings = request.app.state.settings
    model_id = settings.gemini_model if settings.model_provider == "vertex" else "mock"
    try:
        client = request.app.state.model_client()
    except ModelUnavailable:
        client = None
    try:
        if client is None:
            client = _Unavailable()
        return advisor.ask(db, user, body.question, client, today=today, started=started,
                           model_id=model_id)
    except advisor.QuestionRefused as exc:
        fields = {"question": exc.message} if exc.status == 422 else None
        return error_response(exc.status, exc.code, exc.message, fields)


class _Unavailable:
    """Stands in when the provider can't even be built (e.g. no project set), so the run is
    still stored as `unavailable`."""

    def chat(self, **_: Any) -> Any:
        raise ModelUnavailable("auth", "model client could not be created")

    def generate_json(self, **_: Any) -> Any:
        raise ModelUnavailable("auth", "model client could not be created")
