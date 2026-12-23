import uuid

import pytest
from sqlalchemy import update

from app.models import Booking
from conftest import messages, token
from helpers import ROOM, at, times

ADMIN = token("admin", "boss")
SARA = token("student", "sara")
YOUSSEF = token("student", "youssef")


@pytest.fixture
def room(client):
    assert client.post("/api/rooms", json=ROOM, headers=ADMIN).status_code == 201
    return ROOM["room_id"]


def book(client, start, end, who=SARA, room_id="LAB-03"):
    return client.post("/api/bookings", json=times(start, end, room_id=room_id), headers=who)


def kinds(connection):
    return [m["event_type"] for m in messages(connection)]


def test_everything_needs_a_login(client):
    assert client.get("/api/rooms").status_code == 401
    assert client.post("/api/bookings", json={}).status_code == 401


def test_only_administrators_manage_rooms(client, room):
    assert client.post("/api/rooms", json=ROOM, headers=SARA).status_code == 403
    assert client.patch("/api/rooms/LAB-03", json={"capacity": 5}, headers=SARA).status_code == 403
    assert client.get("/api/bookings", headers=SARA).status_code == 403
    assert client.post("/api/rooms", json=ROOM, headers=ADMIN).status_code == 409
    assert client.patch("/api/rooms/LAB-03", json={"capacity": 5}, headers=ADMIN).json()["capacity"] == 5
    assert client.patch("/api/rooms/NOPE", json={"capacity": 5}, headers=ADMIN).status_code == 404


def test_find_rooms(client, room):
    client.post("/api/rooms", json=ROOM | {"room_id": "AMPHI-1", "building": "B", "capacity": 200}, headers=ADMIN)

    def found(**filters):
        return [r["room_id"] for r in client.get("/api/rooms", params=filters, headers=SARA).json()]

    assert found() == ["AMPHI-1", "LAB-03"]
    assert found(building="Building A") == ["LAB-03"]
    assert found(min_capacity=100) == ["AMPHI-1"]
    book(client, 10, 12)
    assert found(free_from=at(11).isoformat(), free_to=at(13).isoformat()) == ["AMPHI-1"]
    assert found(free_from=at(12).isoformat(), free_to=at(13).isoformat()) == ["AMPHI-1", "LAB-03"]
    half = client.get("/api/rooms", params={"free_from": at(11).isoformat()}, headers=SARA)
    assert half.status_code == 422


def test_book_a_room(client, room, connection):
    response = book(client, 10, 12)
    assert response.status_code == 201
    booking = response.json()
    assert (booking["user_id"], booking["status"]) == ("sara", "CONFIRMED")
    message = messages(connection)[0]
    assert message["event_type"] == "BookingCreated"
    assert message["aggregate_id"] == booking["booking_id"]
    assert {"room_id", "start_time", "end_time"} <= set(message["payload"])
    assert client.get("/api/bookings/me", headers=SARA).json()[0]["room_name"] == ROOM["name"]
    assert client.get("/api/bookings/me", headers=YOUSSEF).json() == []


@pytest.mark.parametrize("start, end", [(10, 12), (9, 11), (11, 13), (10.5, 11), (9, 13)])
def test_a_taken_room_is_refused_and_announced(client, room, connection, start, end):
    book(client, 10, 12)
    assert book(client, start, end, YOUSSEF).status_code == 409
    assert kinds(connection) == ["BookingCreated", "BookingRejected"]


def test_right_before_and_right_after_are_fine(client, room):
    assert [book(client, *t).status_code for t in [(10, 12), (12, 14), (8, 10)]] == [201] * 3


def test_impossible_bookings(client, room):
    assert book(client, 12, 10).status_code == 422
    assert book(client, -72, -70).status_code == 422
    assert book(client, 1, 20).status_code == 422
    assert book(client, 10, 12, room_id="NOPE").status_code == 404
    no_zone = {"room_id": room, "start_time": "2099-01-01T10:00:00", "end_time": "2099-01-01T11:00:00"}
    assert client.post("/api/bookings", json=no_zone, headers=SARA).status_code == 422


def test_an_inactive_room_cannot_be_booked(client, room):
    client.patch("/api/rooms/LAB-03", json={"status": "INACTIVE"}, headers=ADMIN)
    assert book(client, 10, 12).status_code == 409
    assert client.get("/api/rooms", headers=SARA).json() == []
    assert len(client.get("/api/rooms", headers=ADMIN).json()) == 1


def test_cancel(client, room, connection):
    path = "/api/bookings/" + book(client, 10, 12).json()["booking_id"]
    assert client.delete(path, headers=YOUSSEF).status_code == 403
    assert client.delete(path, headers=SARA).json()["status"] == "CANCELLED"
    assert client.delete(path, headers=SARA).status_code == 409
    assert client.delete(f"/api/bookings/{uuid.uuid4()}", headers=SARA).status_code == 404
    # The time is free again.
    assert book(client, 10, 12, YOUSSEF).status_code == 201
    assert kinds(connection) == ["BookingCreated", "BookingCancelled", "BookingCreated"]


def test_administrators_can_cancel_for_others_but_not_past_bookings(client, room, connection):
    booking_id = book(client, 10, 12).json()["booking_id"]
    connection.execute(update(Booking).values(start_time=at(10, day=-2), end_time=at(12, day=-2)))
    assert client.delete(f"/api/bookings/{booking_id}", headers=ADMIN).status_code == 409
    other = book(client, 14, 15).json()["booking_id"]
    assert client.delete(f"/api/bookings/{other}", headers=ADMIN).status_code == 200
    listed = client.get("/api/bookings", params={"status": "CANCELLED"}, headers=ADMIN).json()
    assert [b["booking_id"] for b in listed] == [other]


def test_availability_hides_who_booked(client, room):
    book(client, 10, 12)
    period = {"start": at(8).isoformat(), "end": at(20).isoformat()}
    response = client.get("/api/rooms/LAB-03/availability", params=period, headers=YOUSSEF)
    assert (len(response.json()["busy"]), len(response.json()["free"])) == (1, 2)
    assert "sara" not in response.text
    period["end"] = at(20, day=60).isoformat()
    assert client.get("/api/rooms/LAB-03/availability", params=period, headers=SARA).status_code == 422
