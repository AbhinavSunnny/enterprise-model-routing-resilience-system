import httpx
import pytest

from app.routing.router import ModelRouter, RoutingUnavailable


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code = status_code
        self._body = body or {}
        self.text = text

    def json(self):
        return self._body


class FakeClient:
    def __init__(self, health=None, predictions=None):
        self.health = health or {}
        self.predictions = predictions or {}
        self.post_calls = []
        self.get_calls = []

    def get(self, url, **kwargs):
        self.get_calls.append(url)
        service = "primary" if "primary" in url else "fallback"
        value = self.health.get(service, True)
        if isinstance(value, Exception):
            raise value
        if isinstance(value, dict):
            healthy = value.get("healthy", True)
            body = {
                "status": "healthy" if healthy else "unhealthy",
                "model_loaded": bool(healthy),
                "active_requests": value.get("active_requests", 0),
                "max_concurrency": value.get("max_concurrency", 8),
            }
            return FakeResponse(200 if healthy else 503, body)
        return FakeResponse(200 if value else 503, {
            "status": "healthy" if value else "unhealthy",
            "model_loaded": bool(value),
            "active_requests": 0,
            "max_concurrency": 8,
        })

    def post(self, url, **kwargs):
        service = "primary" if "primary" in url else "fallback"
        self.post_calls.append(service)
        queue = self.predictions.setdefault(service, [])
        value = queue.pop(0) if queue else "success"
        if isinstance(value, Exception):
            raise value
        if value == "failure":
            return FakeResponse(503, {"detail": "unavailable"})
        return FakeResponse(200, {
            "probability": 0.12,
            "prediction": 0,
            "prediction_label": "Normal",
            "model_name": "random_forest" if service == "primary" else "xgboost",
            "threshold": 0.5,
        })


def make_router(client, **kwargs):
    return ModelRouter(
        "http://primary:8000",
        "http://fallback:8000",
        client=client,
        health_cache_ttl_seconds=0,
        max_retries_per_service=kwargs.get("retries", 0),
        failure_threshold=kwargs.get("threshold", 1),
        recovery_timeout_seconds=kwargs.get("recovery", 10),
        policy=kwargs.get("policy", "least_loaded"),
    )


PAYLOAD = {
    "type": "L", "air_temperature": 300.0, "process_temperature": 310.0,
    "rotational_speed": 1500.0, "torque": 40.0, "tool_wear": 10.0,
}


def test_routes_to_primary_when_primary_is_healthy():
    client = FakeClient()
    router = make_router(client)
    result = router.route(PAYLOAD, "req-1")
    assert result["selected_service"] == "primary"
    assert result["fallback_used"] is False
    assert result["model_name"] == "random_forest"
    assert client.post_calls == ["primary"]


def test_routes_to_fallback_when_primary_health_probe_fails():
    client = FakeClient(health={"primary": False, "fallback": True})
    router = make_router(client)
    result = router.route(PAYLOAD, "req-2")
    assert result["selected_service"] == "fallback"
    assert result["fallback_used"] is True
    assert result["fallback_reason"] == "primary_unhealthy"
    assert client.post_calls == ["fallback"]


def test_routes_to_fallback_after_primary_request_timeout():
    client = FakeClient(predictions={"primary": [httpx.ReadTimeout("timed out")]})
    router = make_router(client)
    result = router.route(PAYLOAD, "req-3")
    assert result["selected_service"] == "fallback"
    assert result["fallback_used"] is True
    assert result["fallback_reason"] == "primary_timeout"
    assert client.post_calls == ["primary", "fallback"]


def test_all_services_unhealthy_raises_routing_unavailable():
    client = FakeClient(health={"primary": False, "fallback": False})
    router = make_router(client)
    with pytest.raises(RoutingUnavailable) as exc:
        router.route(PAYLOAD, "req-4")
    assert len(exc.value.attempts) == 2


def test_primary_retry_is_bounded_before_fallback():
    client = FakeClient(predictions={"primary": [httpx.ConnectError("down"), "success"]})
    router = make_router(client, retries=1, threshold=3)
    result = router.route(PAYLOAD, "req-5")
    assert result["selected_service"] == "primary"
    assert client.post_calls == ["primary", "primary"]


def test_least_loaded_policy_selects_lower_utilization_service():
    client = FakeClient(health={
        "primary": {"healthy": True, "active_requests": 7, "max_concurrency": 8},
        "fallback": {"healthy": True, "active_requests": 0, "max_concurrency": 8},
    })
    router = make_router(client, policy="least_loaded")
    result = router.route(PAYLOAD, "req-6")
    assert result["selected_service"] == "fallback"
    assert result["fallback_used"] is True
    assert result["fallback_reason"] == "primary_load_shed"
    assert client.post_calls == ["fallback"]


def test_equal_load_prefers_primary():
    client = FakeClient(health={
        "primary": {"healthy": True, "active_requests": 1, "max_concurrency": 8},
        "fallback": {"healthy": True, "active_requests": 1, "max_concurrency": 8},
    })
    router = make_router(client, policy="least_loaded")
    result = router.route(PAYLOAD, "req-7")
    assert result["selected_service"] == "primary"


def test_compare_runs_same_input_on_both_healthy_services():
    client = FakeClient()
    router = make_router(client)
    result = router.compare(PAYLOAD, "compare-1")

    assert result["comparison"]["both_available"] is True
    assert result["services"]["primary"]["model_name"] == "random_forest"
    assert result["services"]["fallback"]["model_name"] == "xgboost"
    assert result["comparison"]["prediction_agreement"] is True
    assert result["comparison"]["probability_difference"] == 0.0
    assert client.post_calls == ["primary", "fallback"]



def test_diagnostic_compare_runs_both_services_without_changing_breakers():
    client = FakeClient()
    router = make_router(client, threshold=2)
    before = {service.name: service.breaker.snapshot().state for service in router.services}
    result = router.compare(PAYLOAD, "compare-safe-1")
    after = {service.name: service.breaker.snapshot().state for service in router.services}

    assert result["comparison"]["both_available"] is True
    assert result["services"]["primary"]["model_name"] == "random_forest"
    assert result["services"]["fallback"]["model_name"] == "xgboost"
    assert before == after == {"primary": "closed", "fallback": "closed"}
