from sqlalchemy import select

from app.models import OutboxEvent
from conftest import token


def test_the_correlation_id_is_echoed_and_travels_with_the_message(client, connection):
    admin = token("admin") | {"X-Correlation-ID": "click-42"}
    item = client.post(
        "/api/equipment", json={"name": "Mic", "category": "audio", "total_quantity": 1}, headers=admin
    )
    assert item.headers["x-correlation-id"] == "click-42"
    client.post("/api/loans", json={"equipment_id": item.json()["equipment_id"]}, headers=admin)
    [payload] = connection.scalars(select(OutboxEvent.payload)).all()
    assert payload["correlation_id"] == "click-42"


def test_a_missing_or_strange_id_is_replaced(client):
    for headers in ({}, {"X-Correlation-ID": "bad id with spaces"}):
        response = client.get("/health/live", headers=headers)
        assert len(response.headers["x-correlation-id"]) == 36
