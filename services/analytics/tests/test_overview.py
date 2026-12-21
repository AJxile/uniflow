from datetime import UTC, date, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.database import get_connection
from app.dev_token import make_token
from app.main import app
from app.processing import process

URL = "/api/analytics/overview"
PERIOD = {"from": "2026-12-06", "to": "2026-12-12"}


def auth(token):
    return {"Authorization": f"Bearer {token}"}


ADMIN = auth(make_token("admin"))


@pytest.fixture
def client(connection):
    app.dependency_overrides[get_connection] = lambda: connection
    yield TestClient(app)
    app.dependency_overrides.clear()


def token_with(**changes):
    claims = {
        "sub": "u1",
        "role": "admin",
        "aud": "uniflow",
        "exp": datetime.now(UTC) + timedelta(hours=1),
    } | changes
    secret = changes.pop("secret", "test-secret-that-is-long-enough-for-hs256")
    claims.pop("secret", None)
    return jwt.encode(claims, secret, "HS256")


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        (auth("not-a-token"), 401),
        (auth(token_with(secret="someone-elses-secret-that-is-long-enough")), 401),
        (auth(token_with(exp=datetime.now(UTC) - timedelta(minutes=1))), 401),
        (auth(token_with(aud="another-app")), 401),
        (auth(token_with(role=None)), 401),
        (auth(token_with(role="student")), 403),
    ],
)
def test_only_administrators_get_in(headers, status):
    response = TestClient(app).get(URL, headers=headers)
    assert response.status_code == status
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"


def test_the_numbers_come_from_the_counted_events(client, begin, make_event):
    process(make_event(event_id="1", occurred_at="2026-12-07T09:00:00Z"), begin)
    process(make_event(event_id="2", occurred_at="2026-12-07T10:00:00Z", room_id="LAB-01",
                       start_time="2026-12-10T08:00:00Z", end_time="2026-12-10T14:00:00Z"), begin)
    process(make_event(event_id="3", occurred_at="2026-12-09T10:00:00Z"), begin)
    process(make_event("BookingCancelled", event_id="4", occurred_at="2026-12-09T11:00:00Z"), begin)
    process(make_event("BookingRejected", event_id="5", occurred_at="2026-12-09T12:00:00Z"), begin)
    process(make_event("EquipmentBorrowed", event_id="6", equipment_id="PROJ-1"), begin)
    process(make_event("EventCreated", event_id="7"), begin)
    process(make_event(event_id="8", occurred_at="2026-11-01T10:00:00Z",
                       start_time="2026-11-02T10:00:00Z", end_time="2026-11-02T11:00:00Z"), begin)

    response = client.get(URL, params=PERIOD, headers=ADMIN)
    assert response.status_code == 200
    body = response.json()
    assert (body["period_start"], body["period_end"]) == ("2026-12-06", "2026-12-12")
    assert [day["count"] for day in body["reservations_per_day"]] == [0, 2, 0, 1, 0, 0, 0]
    assert body["reservations_per_day"][1]["date"] == "2026-12-07"
    assert body["booking_status"] == {"created": 3, "cancelled": 1, "rejected": 1}
    assert body["events_by_type"] == {
        "BookingCancelled": 1,
        "BookingCreated": 3,
        "BookingRejected": 1,
        "EquipmentBorrowed": 1,
        "EventCreated": 1,
    }
    assert body["requests_by_resource_type"] == [
        {"resource_type": "room", "requests": 4},
        {"resource_type": "equipment", "requests": 1},
    ]
    assert body["most_requested_resources"] == [
        {"resource_type": "room", "resource_id": "LAB-03", "requests": 3},
        # Ties are sorted by name.
        {"resource_type": "room", "resource_id": "LAB-01", "requests": 1},
        {"resource_type": "equipment", "resource_id": "PROJ-1", "requests": 1},
    ]
    # LAB-03: 2 bookings of 120 minutes in the period, one cancelled. LAB-01: 360 minutes.
    # Open 720 minutes a day for 7 days = 5040 minutes.
    assert body["room_utilization"] == [
        {"room_id": "LAB-01", "reserved_minutes": 360, "utilization": round(360 / 5040, 4)},
        {"room_id": "LAB-03", "reserved_minutes": 120, "utilization": round(120 / 5040, 4)},
    ]


def test_without_dates_it_shows_the_last_30_days(client):
    body = client.get(URL, headers=ADMIN).json()
    today = datetime.now(UTC).date()
    assert body["period_end"] == str(today)
    assert body["period_start"] == str(today - timedelta(days=29))
    assert len(body["reservations_per_day"]) == 30
    assert body["booking_status"] == {"created": 0, "cancelled": 0, "rejected": 0}


@pytest.mark.parametrize(
    "params",
    [{"from": "2026-12-12", "to": "2026-12-06"}, {"from": "2025-01-01", "to": "2026-12-06"}, {"from": "soon"}],
)
def test_wrong_periods_are_refused(client, params):
    assert client.get(URL, params=params, headers=ADMIN).status_code == 422


def test_when_the_database_is_down_the_answer_is_503():
    response = TestClient(app).get(URL, headers=ADMIN)
    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}


def test_a_dev_token_works_for_one_role_only():
    claims = jwt.decode(make_token("student"), options={"verify_signature": False})
    assert claims["role"] == "student"
    assert claims["aud"] == "uniflow"
    assert date.fromtimestamp(claims["exp"]) >= datetime.now(UTC).date()
