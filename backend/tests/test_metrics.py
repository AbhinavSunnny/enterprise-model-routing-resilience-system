from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_metrics_endpoint_exposes_routing_metrics():
    response = client.get("/metrics")
    assert response.status_code == 200
    body = response.text
    assert "emrs_routing_requests_total" in body
    assert "emrs_routing_service_health" in body
    assert "emrs_routing_circuit_state" in body
