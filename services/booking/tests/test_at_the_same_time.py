"""Many people booking one room at exactly the same moment, each in their own transaction."""

import os
import threading

import pytest
from alembic import command
from sqlalchemy import create_engine, func, insert, select

from app import reservations
from app.models import Booking, OutboxEvent, Room
from conftest import alembic_config
from helpers import ROOM, at

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")
PEOPLE = 10


@pytest.fixture
def engine():
    engine = create_engine(TEST_DATABASE_URL, pool_size=PEOPLE)
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
        connection.execute(insert(Room).values(**ROOM, status="ACTIVE"))
    yield engine
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
    engine.dispose()


def test_ten_people_one_room(engine):
    start = threading.Barrier(PEOPLE)
    results = [None] * PEOPLE

    def person(n):
        start.wait()
        with engine.begin() as connection:
            results[n], _ = reservations.book(connection, f"user-{n}", "LAB-03", at(10), at(12))

    threads = [threading.Thread(target=person, args=(n,)) for n in range(PEOPLE)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(result is not None for result in results) == 1
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(Booking)) == 1
        kinds = list(connection.scalars(select(OutboxEvent.payload["event_type"].astext)))
        assert sorted(kinds) == ["BookingCreated"] + ["BookingRejected"] * (PEOPLE - 1)
