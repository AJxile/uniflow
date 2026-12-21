"""Connection to equipment_db."""

from collections.abc import Callable
from contextlib import AbstractContextManager

from sqlalchemy import URL, Connection, create_engine, text

from app.config import settings

engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    ),
    # Replace connections that died, for example after a database restart.
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3},
)

Begin = Callable[[], AbstractContextManager[Connection]]


def get_begin() -> Begin:
    """Opens a transaction: everything inside is saved together, or not at all.
    A FastAPI dependency, so tests can replace it."""
    return engine.begin


def check_database() -> None:
    """Raise SQLAlchemyError if the database can't answer."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
