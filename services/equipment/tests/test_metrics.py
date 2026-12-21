from fastapi.testclient import TestClient

from app.main import app


def test_requests_are_counted_by_route_pattern():
    client = TestClient(app)
    client.post("/api/loans/3fa85f64-5717-4562-b3fc-2c963f66afa6/return")
    body = client.get("/metrics").text
    assert 'http_requests_total{method="POST",route="/api/loans/{loan_id}/return",status="401"}' in body
    assert "http_request_duration_seconds_bucket" in body
    assert "process_resident_memory_bytes" in body
