"""Database engine and sessions (SQLAlchemy 2.0, sync, PyMySQL)."""

from collections.abc import Callable, Iterator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def database_url(settings: Settings) -> URL:
    # URL.create escapes the password, so special characters can't break the URL.
    return URL.create(
        "mysql+pymysql",
        username=settings.mysql_user,
        password=settings.mysql_password,
        host=settings.mysql_host,
        port=settings.mysql_port,
        database=settings.mysql_database,
        query={"charset": "utf8mb4"},
    )


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(
            database_url(get_settings()),
            pool_pre_ping=True,
            pool_recycle=3600,
            # Fail fast, so the health check answers 503 instead of hanging.
            connect_args={"connect_timeout": 3},
        )
    return _engine


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    with _session_factory() as session:
        yield session


def db_ping() -> bool:
    """True if the database answers `SELECT 1`."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def get_db_ping() -> Callable[[], bool]:
    """FastAPI dependency, so tests can replace the database check."""
    return db_ping
