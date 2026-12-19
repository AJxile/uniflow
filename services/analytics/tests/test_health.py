from fastapi.testclient import TestClient

from app.main import app
from app.routes import health

client = TestClient(app)


def test_live_works_without_a_database():
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_returns_503_when_the_database_is_down():
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}


def test_ready_returns_200_when_the_database_answers(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: None)
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
