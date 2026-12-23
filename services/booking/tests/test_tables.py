"""These tests use a real PostgreSQL, which the Dockerfile starts."""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.models import Base
from conftest import alembic_config

TABLES = {"rooms", "bookings", "processed_commands", "outbox_events"}


def test_migrations_create_exactly_the_tables_in_models(connection):
    assert set(inspect(connection).get_table_names()) == TABLES | {"alembic_version"}
    assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_migrations_can_be_undone(connection):
    command.downgrade(alembic_config(connection), "base")
    assert TABLES.isdisjoint(inspect(connection).get_table_names())
