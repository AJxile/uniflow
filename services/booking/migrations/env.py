"""Runs the migrations. Used by the alembic command and by the tests."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, text

from app.database import engine
from app.models import Base

config = context.config


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        # If several copies of the service start at once, they take turns.
        connection.execute(text("SELECT pg_advisory_xact_lock(8002)"))
        context.run_migrations()


# The tests pass in a connection to their own database.
test_connection = config.attributes.get("connection")
if test_connection is not None:
    run(test_connection)
else:
    fileConfig(config.config_file_name, disable_existing_loggers=False)
    with engine.connect() as connection:
        run(connection)
