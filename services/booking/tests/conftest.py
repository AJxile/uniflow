import os
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

# Unit tests run without a database: nothing listens on port 1.
os.environ.update(
    DB_HOST="127.0.0.1",
    DB_PORT="1",
    DB_NAME="booking_db",
    DB_USER="booking_user",
    DB_PASSWORD="test",
    JWT_SECRET="test-secret-that-is-long-enough-for-hs256",
)

import jwt  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402

from app.database import get_begin  # noqa: E402
from app.main import app  # noqa: E402
from app.models import OutboxEvent  # noqa: E402

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


def alembic_config(connection):
    config = Config(Path(__file__).parent.parent / "alembic.ini")
    config.attributes["connection"] = connection
    return config


def token(role="student", user="u1"):
    claims = {"sub": user, "role": role, "aud": "uniflow", "exp": datetime.now(UTC) + timedelta(hours=1)}
    return {"Authorization": "Bearer " + jwt.encode(claims, os.environ["JWT_SECRET"], "HS256")}


def messages(connection):
    """What is waiting for Kafka, oldest first."""
    return list(connection.scalars(select(OutboxEvent.payload).order_by(OutboxEvent.position)))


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
def client(begin):
    app.dependency_overrides[get_begin] = lambda: begin
    yield TestClient(app)
    app.dependency_overrides.clear()
