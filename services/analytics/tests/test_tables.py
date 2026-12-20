"""These tests use a real PostgreSQL, which the Dockerfile starts."""

import os
from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Base, DailyStatistic, ProcessedEvent, ResourceUsage

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")

TABLES = {"daily_statistics", "resource_usage", "processed_events"}
DAY = date(2026, 12, 10)


@pytest.fixture
def connection():
    """Empty tables, undone after each test."""
    engine = create_engine(TEST_DATABASE_URL)
    with engine.connect() as connection:
        transaction = connection.begin()
        command.upgrade(alembic_config(connection), "head")
        yield connection
        transaction.rollback()
    engine.dispose()


def alembic_config(connection):
    config = Config(Path(__file__).parent.parent / "alembic.ini")
    config.attributes["connection"] = connection
    return config


def test_migrations_create_exactly_the_tables_in_models(connection):
    assert set(inspect(connection).get_table_names()) == TABLES | {"alembic_version"}
    assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_migrations_can_be_undone(connection):
    command.downgrade(alembic_config(connection), "base")
    assert TABLES.isdisjoint(inspect(connection).get_table_names())


def test_counters_start_at_zero(connection):
    with Session(connection) as session:
        session.add(DailyStatistic(stat_date=DAY, event_type="BookingCreated"))
        session.add(ResourceUsage(usage_date=DAY, resource_type="room", resource_id="LAB-03"))
        session.add(ProcessedEvent(event_id="evt-1", event_type="BookingCreated"))
        session.flush()
        session.expire_all()
        assert session.scalar(select(DailyStatistic.event_count)) == 0
        assert session.execute(
            select(ResourceUsage.request_count, ResourceUsage.reserved_minutes)
        ).one() == (0, 0)
        assert session.scalar(select(ProcessedEvent.processed_at)).tzinfo is not None


def daily(**changes):
    return DailyStatistic(**{"stat_date": DAY, "event_type": "BookingCreated"} | changes)


def usage(**changes):
    row = {"usage_date": DAY, "resource_type": "room", "resource_id": "LAB-03"}
    return ResourceUsage(**row | changes)


def processed():
    return ProcessedEvent(event_id="evt-1", event_type="BookingCreated")


@pytest.mark.parametrize(
    ("rows", "constraint"),
    [
        ([processed(), processed()], "pk_processed_events"),
        ([daily(), daily()], "pk_daily_statistics"),
        ([usage(), usage()], "pk_resource_usage"),
        ([daily(event_count=-1)], "ck_daily_statistics_event_count_not_negative"),
        ([usage(request_count=-1)], "ck_resource_usage_request_count_not_negative"),
        ([usage(reserved_minutes=-1)], "ck_resource_usage_reserved_minutes_not_negative"),
        ([usage(resource_type="car")], "ck_resource_usage_resource_type_known"),
    ],
)
def test_the_database_refuses_bad_rows(connection, rows, constraint):
    with Session(connection, join_transaction_mode="create_savepoint") as session:
        with pytest.raises(IntegrityError) as error:
            for row in rows:
                session.add(row)
                session.flush()
                session.expunge(row)
        assert error.value.orig.diag.constraint_name == constraint
