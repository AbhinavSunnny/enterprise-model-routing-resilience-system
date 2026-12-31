"""HTTP client helpers for the routing gateway and Prometheus metrics."""
import os
import requests
from prometheus_client.parser import text_string_to_metric_families

API_BASE_URL = os.environ.get("MRE_API_URL", "http://localhost:8011").rstrip("/")
PROMETHEUS_URL = os.environ.get("MRE_PROMETHEUS_URL", "http://localhost:9094").rstrip("/")


class ApiError(RuntimeError):
    """Raised when the routing API or Prometheus is unavailable."""


def _request(method, path, payload=None, timeout=8, raise_on_error=True, headers=None):
    try:
        response = requests.request(
            method, f"{API_BASE_URL}{path}", json=payload,
            headers=headers, timeout=timeout,
        )
        if raise_on_error:
            response.raise_for_status()
        return response
    except requests.RequestException as exc:
        raise ApiError(f"{method} {path}: {exc}") from exc


def health():
    return _request("GET", "/health").json()


def ready():
    response = _request("GET", "/ready", raise_on_error=False)
    return response.json(), response.status_code


def routing_predict(payload, idempotency_key=None):
    headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
    return _request("POST", "/routing/predict", payload=payload, timeout=15, headers=headers).json()


def routing_compare(payload):
    return _request("POST", "/routing/compare", payload=payload, timeout=30).json()


def routing_status():
    return _request("GET", "/routing/status", timeout=5).json()


def routing_events(limit=50):
    return _request("GET", f"/routing/events?limit={int(limit)}", timeout=8).json()


def metrics():
    response = _request("GET", "/metrics")
    parsed = {}
    for family in text_string_to_metric_families(response.text):
        parsed[family.name] = [
            (sample.name, sample.labels, sample.value)
            for sample in family.samples
        ]
    return parsed


def counter_sum(metric_data, name):
    key = name if name in metric_data else name.removesuffix("_total")
    return int(sum(value for _, _, value in metric_data.get(key, [])))
