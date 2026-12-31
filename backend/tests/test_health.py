from fastapi.testclient import TestClient

from app.main import app
from app.routing.router import routing_manager

client = TestClient(app)


def test_root_identifies_standalone_routing_service():
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "Model Routing & Resilience"
    assert "automatic-failover" in body["capabilities"]


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_liveness_endpoint():
    response = client.get("/live")
    assert response.status_code == 200
    assert response.json()["status"] == "alive"


def test_readiness_is_ready_when_at_least_one_model_service_is_healthy(monkeypatch):
    monkeypatch.setattr(routing_manager, "status", lambda: {
        "status": "degraded",
        "services": {
            "primary": {"health": "unhealthy", "circuit_breaker": "open"},
            "fallback": {"health": "healthy", "circuit_breaker": "closed"},
        },
    })
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["degraded"] is True


def test_readiness_fails_when_no_model_service_is_healthy(monkeypatch):
    monkeypatch.setattr(routing_manager, "status", lambda: {
        "status": "unknown_or_unavailable",
        "services": {
            "primary": {"health": "unhealthy"},
            "fallback": {"health": "unhealthy"},
        },
    })
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_only_health_metrics_and_routing_endpoints_are_registered():
    paths = set(app.openapi()["paths"])
    assert "/routing/predict" in paths
    assert "/routing/compare" in paths
    assert "/predict" not in paths
    assert "/releases" not in paths
    assert "/promotions" not in paths
