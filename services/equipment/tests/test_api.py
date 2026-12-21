"""The API, with a real PostgreSQL started by the Dockerfile."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import OutboxEvent
from conftest import token

ADMIN = token("admin", "admin-1")
SARA = token("student", "sara")
YOUSSEF = token("student", "youssef")


def add(client, name="Epson projector", quantity=2):
    response = client.post(
        "/api/equipment", json={"name": name, "category": "projector", "total_quantity": quantity}, headers=ADMIN
    )
    assert response.status_code == 201
    return response.json()


def stock_of(client, item):
    return client.get(f"/api/equipment/{item['equipment_id']}", headers=SARA).json()["available_quantity"]


def outbox(connection):
    return [row.payload for row in connection.execute(select(OutboxEvent).order_by(OutboxEvent.created_at))]


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/api/equipment"), ("post", "/api/loans"), ("get", "/api/loans/me"),
     ("post", f"/api/loans/{uuid.uuid4()}/return")],
)
def test_everything_needs_a_login(method, path):
    assert getattr(TestClient(app), method)(path).status_code == 401


def test_only_administrators_add_or_change_equipment(client):
    item = add(client)
    assert client.post("/api/equipment", json={"name": "x", "category": "y", "total_quantity": 1},
                       headers=SARA).status_code == 403
    assert client.patch(f"/api/equipment/{item['equipment_id']}", json={"total_quantity": 5},
                        headers=SARA).status_code == 403


def test_borrowing_takes_stock_and_queues_a_message(client, connection):
    item = add(client, quantity=2)
    response = client.post("/api/loans", json={"equipment_id": item["equipment_id"]}, headers=SARA)
    assert response.status_code == 201
    loan = response.json()
    assert (loan["user_id"], loan["quantity"], loan["status"], loan["returned_at"]) == ("sara", 1, "ACTIVE", None)
    assert loan["due_at"] > loan["borrowed_at"]
    assert stock_of(client, item) == 1

    [message] = outbox(connection)
    assert message["event_type"] == "EquipmentBorrowed"
    assert message["source"] == "equipment-service"
    assert message["aggregate_id"] == item["equipment_id"]
    assert message["payload"] == {
        "loan_id": loan["loan_id"],
        "equipment_id": item["equipment_id"],
        "user_id": "sara",
        "quantity": 1,
        "borrowed_at": message["payload"]["borrowed_at"],
        "due_at": message["payload"]["due_at"],
    }
    uuid.UUID(message["event_id"])


def test_out_of_stock_is_409_and_changes_nothing(client, connection):
    item = add(client, quantity=1)
    response = client.post("/api/loans", json={"equipment_id": item["equipment_id"], "quantity": 2}, headers=SARA)
    assert response.status_code == 409
    assert response.json() == {"detail": "not enough in stock"}
    assert stock_of(client, item) == 1
    assert outbox(connection) == []


@pytest.mark.parametrize(
    ("body", "status"),
    [({"equipment_id": str(uuid.uuid4())}, 404), ({"equipment_id": "nope"}, 422),
     ({"equipment_id": str(uuid.uuid4()), "quantity": 0}, 422)],
)
def test_bad_loan_requests(client, body, status):
    assert client.post("/api/loans", json=body, headers=SARA).status_code == status


def test_returning_gives_the_stock_back_once(client, connection):
    item = add(client, quantity=1)
    loan = client.post("/api/loans", json={"equipment_id": item["equipment_id"]}, headers=SARA).json()
    response = client.post(f"/api/loans/{loan['loan_id']}/return", headers=SARA)
    assert response.status_code == 200
    assert response.json()["status"] == "RETURNED"
    assert response.json()["returned_at"] is not None
    assert stock_of(client, item) == 1

    again = client.post(f"/api/loans/{loan['loan_id']}/return", headers=SARA)
    assert again.status_code == 409
    assert stock_of(client, item) == 1
    assert [m["event_type"] for m in outbox(connection)] == ["EquipmentBorrowed", "EquipmentReturned"]


def test_only_the_borrower_or_an_administrator_can_return(client):
    item = add(client, quantity=2)
    first = client.post("/api/loans", json={"equipment_id": item["equipment_id"]}, headers=SARA).json()
    second = client.post("/api/loans", json={"equipment_id": item["equipment_id"]}, headers=SARA).json()
    assert client.post(f"/api/loans/{first['loan_id']}/return", headers=YOUSSEF).status_code == 403
    assert client.post(f"/api/loans/{second['loan_id']}/return", headers=ADMIN).status_code == 200
    assert client.post(f"/api/loans/{uuid.uuid4()}/return", headers=SARA).status_code == 404


def test_my_loans_shows_only_mine_newest_first(client):
    item = add(client, quantity=3)
    for headers in (SARA, YOUSSEF, SARA):
        client.post("/api/loans", json={"equipment_id": item["equipment_id"]}, headers=headers)
    mine = client.get("/api/loans/me", headers=SARA).json()
    assert len(mine) == 2
    assert {loan["user_id"] for loan in mine} == {"sara"}
    assert mine[0]["equipment_name"] == "Epson projector"
    assert mine[0]["borrowed_at"] >= mine[1]["borrowed_at"]


def test_the_total_can_change_but_not_below_what_is_on_loan(client):
    item = add(client, quantity=3)
    client.post("/api/loans", json={"equipment_id": item["equipment_id"], "quantity": 2}, headers=SARA)
    url = f"/api/equipment/{item['equipment_id']}"
    assert client.patch(url, json={"total_quantity": 1}, headers=ADMIN).status_code == 409
    changed = client.patch(url, json={"total_quantity": 5}, headers=ADMIN).json()
    assert (changed["total_quantity"], changed["available_quantity"]) == (5, 3)


def test_the_list_is_sorted_by_category_then_name(client):
    for name, category in (("Zoom H5", "audio"), ("Canon", "camera"), ("Blue Yeti", "audio")):
        client.post("/api/equipment", json={"name": name, "category": category, "total_quantity": 1}, headers=ADMIN)
    names = [item["name"] for item in client.get("/api/equipment", headers=SARA).json()]
    assert names == ["Blue Yeti", "Zoom H5", "Canon"]


def test_when_the_database_is_down_the_answer_is_503():
    response = TestClient(app).get("/api/equipment", headers=SARA)
    assert response.status_code == 503
