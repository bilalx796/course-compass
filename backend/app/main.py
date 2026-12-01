"""FastAPI application. Run with `uvicorn app.main:app` (see backend/start.sh)."""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from app import health
from app.ai.client import get_client
from app.auth import delete_expired_sessions, install_auth
from app.config import Settings, get_settings
from app.errors import install_error_handlers
from app.routers import admin as admin_routes
from app.routers import advisor as advisor_routes
from app.routers import auth as auth_routes
from app.routers import courses as course_routes
from app.routers import engine as engine_routes
from app.routers import plans as plan_routes
from app.routers import record as record_routes

log = logging.getLogger(__name__)


def startup_cleanup() -> None:
    """In-process start-up work. Migrations and seeding run before uvicorn, in start.sh."""
    from app.db import get_session

    db = next(get_session())
    try:
        deleted = delete_expired_sessions(db)
        log.info("start-up: deleted %d expired sessions", deleted)
        from app.ai.importer import fail_interrupted

        log.info("start-up: %d interrupted imports marked failed", fail_interrupted(db))
        from app.ai.advisor import fail_interrupted as fail_interrupted_runs

        log.info("start-up: %d interrupted advisor runs marked unavailable",
                 fail_interrupted_runs(db))
    except SQLAlchemyError:
        log.exception("start-up clean-up failed; the health check will report the database")
    finally:
        db.close()


def create_app(settings: Settings | None = None,
               startup: Callable[[], None] | None = startup_cleanup) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if startup is not None:
            startup()
        app.state.ready = True
        yield
        app.state.ready = False

    app = FastAPI(
        title="Course Compass API",
        lifespan=lifespan,
        # The OpenAPI schema and docs are dev only (docs/spec.md, API → Conventions).
        openapi_url="/api/openapi.json" if settings.is_dev else None,
        docs_url="/api/docs" if settings.is_dev else None,
        redoc_url=None,
    )
    app.state.ready = False
    app.state.settings = settings
    # Background jobs take their model client from here; tests replace it with a scripted mock.
    app.state.model_client = lambda: get_client(settings)
    install_error_handlers(app)
    install_auth(app)
    app.include_router(health.router)
    app.include_router(auth_routes.router)
    app.include_router(auth_routes.profile)
    app.include_router(record_routes.router)
    app.include_router(course_routes.router)
    app.include_router(engine_routes.router)
    app.include_router(plan_routes.router)
    app.include_router(advisor_routes.router)
    app.include_router(admin_routes.router)
    return app


app = create_app()
