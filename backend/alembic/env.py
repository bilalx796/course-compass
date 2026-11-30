"""Alembic environment: URL from app.config, metadata from app.models."""

from logging.config import fileConfig

from alembic import context
from app.config import get_settings
from app.db import get_engine
from app.models import Base

if context.config.config_file_name is not None:
    # Keep loggers that already exist (the app's), so running migrations in-process never
    # silences them.
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_offline() -> None:
    from app.db import database_url

    context.configure(
        url=database_url(get_settings()).render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
