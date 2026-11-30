"""FastAPI application. Run with `uvicorn app.main:app` (see backend/start.sh)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import health
from app.config import Settings, get_settings
from app.errors import install_error_handlers


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # In-process start-up work (expired-session clean-up, interrupted imports and runs) goes here
    # before `ready` is set. Migrations and seeding run before uvicorn, in start.sh.
    app.state.ready = True
    yield
    app.state.ready = False


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Course Compass API",
        lifespan=lifespan,
        # The OpenAPI schema and docs are dev only (docs/spec.md, API → Conventions).
        openapi_url="/api/openapi.json" if settings.is_dev else None,
        docs_url="/api/docs" if settings.is_dev else None,
        redoc_url=None,
    )
    app.state.ready = False
    install_error_handlers(app)
    app.include_router(health.router)
    return app


app = create_app()
