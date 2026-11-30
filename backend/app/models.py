"""ORM models. Tables arrive with the schema MR (docs/spec.md, Data model)."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
