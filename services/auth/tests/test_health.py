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
    assert client.get("/health/ready").json() == {"status": "ok", "database": "ok"}


def test_metrics_name_the_route():
    client.get("/health/live")
    assert 'route="/health/live"' in client.get("/metrics").text


def test_the_correlation_id_is_kept_or_made():
    assert client.get("/health/live", headers={"X-Correlation-ID": "demo-1"}).headers["x-correlation-id"] == "demo-1"
    assert client.get("/health/live").headers["x-correlation-id"]
