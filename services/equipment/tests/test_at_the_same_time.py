"""Many requests at exactly the same moment, each in its own transaction."""

import os
import threading

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select

from app import stock
from app.models import Equipment, OutboxEvent
from app.security import User
from conftest import alembic_config

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")
PEOPLE = 10


@pytest.fixture
def engine():
    engine = create_engine(TEST_DATABASE_URL, pool_size=PEOPLE)
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    yield engine
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
    engine.dispose()


def at_once(work):
    """Run work(n) for n in 0..PEOPLE-1, all released at the same moment."""
    start = threading.Barrier(PEOPLE)
    results = [None] * PEOPLE

    def person(n):
        start.wait()
        try:
            results[n] = work(n)
        except (stock.Conflict, stock.NotFound) as error:
            results[n] = type(error).__name__

    threads = [threading.Thread(target=person, args=(n,)) for n in range(PEOPLE)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_ten_people_one_last_item(engine):
    with engine.begin() as connection:
        item = stock.add_equipment(connection, "Last projector", "projector", 1)

    def borrow(n):
        with engine.begin() as connection:
            return stock.borrow(connection, User(id=f"user-{n}", role="student"), item["equipment_id"], 1)

    results = at_once(borrow)
    assert results.count("Conflict") == PEOPLE - 1
    with engine.connect() as connection:
        assert connection.scalar(select(Equipment.available_quantity)) == 0
        assert connection.scalar(select(func.count()).select_from(OutboxEvent)) == 1


def test_ten_return_clicks_one_return(engine):
    with engine.begin() as connection:
        item = stock.add_equipment(connection, "Camera", "camera", 1)
        loan = stock.borrow(connection, User(id="sara", role="student"), item["equipment_id"], 1)

    def give_back(n):
        with engine.begin() as connection:
            return stock.return_loan(connection, User(id="sara", role="student"), loan["loan_id"])

    results = at_once(give_back)
    assert results.count("Conflict") == PEOPLE - 1
    with engine.connect() as connection:
        assert connection.scalar(select(Equipment.available_quantity)) == 1
        assert connection.scalar(select(func.count()).select_from(OutboxEvent)) == 2
