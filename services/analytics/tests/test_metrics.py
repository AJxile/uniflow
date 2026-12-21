from fastapi.testclient import TestClient

from app.main import app


def test_requests_are_counted_by_route_pattern():
    client = TestClient(app)
    client.get("/api/analytics/overview")
    body = client.get("/metrics").text
    assert 'http_requests_total{method="GET",route="/api/analytics/overview",status="401"}' in body
    assert "http_request_duration_seconds_bucket" in body
    assert "process_resident_memory_bytes" in body
