import os

import jwt
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.make_admin import make_admin
from conftest import messages, token

SARA = {"first_name": "Sara", "last_name": "Ben Ali", "email": "Sara@Example.com", "password": "correct horse"}


def sign_up(client, **changes):
    return client.post("/api/auth/register", json=SARA | changes)


def sign_in(client, email="sara@example.com", password=SARA["password"]):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def bearer(client, **kwargs):
    return {"Authorization": "Bearer " + sign_in(client, **kwargs).json()["access_token"]}


def test_sign_up_sign_in_and_see_your_profile(client):
    created = sign_up(client)
    assert created.status_code == 201
    assert created.json()["email"] == "sara@example.com"
    assert "password" not in created.text
    me = client.get("/api/users/me", headers=bearer(client))
    assert me.status_code == 200
    assert me.json() == created.json()


def test_the_token_has_what_the_other_services_expect(client):
    user = sign_up(client).json()
    answer = sign_in(client).json()
    claims = jwt.decode(answer["access_token"], os.environ["JWT_SECRET"], ["HS256"], audience="uniflow")
    assert (claims["sub"], claims["role"]) == (user["user_id"], "student")
    assert claims["exp"] - claims["iat"] == answer["expires_in"] == 3600


def test_nobody_can_choose_their_own_role(client):
    assert sign_up(client, role="admin").json()["role"] == "student"


def test_one_account_per_email(client, connection):
    sign_up(client)
    assert sign_up(client, email="SARA@example.com").status_code == 409
    assert [m["event_type"] for m in messages(connection)] == ["UserRegistered"]


def test_wrong_password_and_unknown_email_get_the_same_answer(client):
    sign_up(client)
    wrong = sign_in(client, password="something else")
    unknown = sign_in(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize("change", [{"email": "not-an-email"}, {"password": "short"}, {"first_name": "  "}])
def test_bad_sign_ups_are_refused(change):
    response = TestClient(app).post("/api/auth/register", json=SARA | change)
    assert response.status_code == 422


def test_change_your_name(client):
    sign_up(client)
    headers = bearer(client)
    changed = client.patch("/api/users/me", json={"first_name": "Sarah"}, headers=headers).json()
    assert (changed["first_name"], changed["last_name"]) == ("Sarah", "Ben Ali")
    assert client.patch("/api/users/me", json={}, headers=headers).status_code == 200


def test_only_administrators_see_users_and_change_roles(client, begin, connection):
    sara = sign_up(client).json()
    admin = sign_up(client, email="admin@example.com").json()
    assert client.get("/api/users", headers=bearer(client)).status_code == 403
    assert client.get("/api/users").status_code == 401

    assert make_admin("Admin@example.com", begin) is True
    assert make_admin("nobody@example.com", begin) is False
    headers = bearer(client, email="admin@example.com")
    assert len(client.get("/api/users", headers=headers).json()) == 2
    path = f"/api/users/{sara['user_id']}/role"
    assert client.patch(path, json={"role": "professor"}, headers=headers).json()["role"] == "professor"
    assert client.patch(path, json={"role": "king"}, headers=headers).status_code == 422
    own = f"/api/users/{admin['user_id']}/role"
    assert client.patch(own, json={"role": "student"}, headers=headers).status_code == 409

    last = messages(connection)[-1]
    assert last["event_type"] == "UserUpdated"
    assert last["payload"] == {"user_id": sara["user_id"], "role": "professor"}


def test_a_test_token_has_no_profile():
    assert TestClient(app).get("/api/users/me", headers=token(user="dev")).status_code == 401
