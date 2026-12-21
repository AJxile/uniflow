import json
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

# Unit tests run without a database: nothing listens on port 1.
os.environ.update(
    DB_HOST="127.0.0.1",
    DB_PORT="1",
    DB_NAME="analytics_db",
    DB_USER="analytics_user",
    DB_PASSWORD="test",
    JWT_SECRET="test-secret-that-is-long-enough-for-hs256",
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


def alembic_config(connection):
    config = Config(Path(__file__).parent.parent / "alembic.ini")
    config.attributes["connection"] = connection
    return config


@pytest.fixture
def connection():
    """A real database with empty tables. Everything is undone after each test."""
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    engine = create_engine(TEST_DATABASE_URL)
    with engine.connect() as connection:
        transaction = connection.begin()
        command.upgrade(alembic_config(connection), "head")
        yield connection
        transaction.rollback()
    engine.dispose()


@pytest.fixture
def begin(connection):
    """Like engine.begin, but inside the test's transaction."""

    @contextmanager
    def nested():
        with connection.begin_nested():
            yield connection

    return nested


@pytest.fixture
def make_event():
    """A message in Tesnim's envelope format, as bytes."""

    def make(event_type="BookingCreated", event_id="evt-1", occurred_at="2026-12-07T09:30:00Z", **payload):
        if not payload and event_type.startswith("Booking"):
            payload = {
                "room_id": "LAB-03",
                "start_time": "2026-12-10T10:00:00Z",
                "end_time": "2026-12-10T12:00:00Z",
            }
        return json.dumps(
            {
                "event_id": event_id,
                "event_type": event_type,
                "occurred_at": occurred_at,
                "source": "test",
                "version": 1,
                "aggregate_id": "BK-101",
                "payload": payload,
            }
        ).encode()

    return make
