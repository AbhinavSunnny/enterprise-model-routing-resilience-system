"""Project 09/10 API client helpers, metrics parsing and Prometheus queries."""
import os
import time
import requests
from prometheus_client.parser import text_string_to_metric_families

API_BASE_URL = os.environ.get("MRE_API_URL", "http://localhost:8011")
PROMETHEUS_URL = os.environ.get("MRE_PROMETHEUS_URL", "http://localhost:9094")


class ApiError(Exception):
    """Raised when an API is unreachable or returns an error status."""


def _request(method, path, payload=None, timeout=5, raise_on_error=True, headers=None):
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


def predict(payload):
    return _request("POST", "/predict", payload=payload, timeout=10).json()


def routing_predict(payload):
    return _request("POST", "/routing/predict", payload=payload, timeout=15).json()


def routing_status():
    return _request("GET", "/routing/status", timeout=5).json()


def routing_events(limit=50):
    return _request("GET", f"/routing/events?limit={int(limit)}", timeout=5).json()


def metrics():
    response = _request("GET", "/metrics")
    output = {}
    for family in text_string_to_metric_families(response.text):
        output[family.name] = [
            (sample.name, sample.labels, sample.value)
            for sample in family.samples
        ]
    return output


def counter_sum(metric_data, name):
    key = name if name in metric_data else name.removesuffix("_total")
    return int(sum(value for _, _, value in metric_data.get(key, [])))


def gauge_map(metric_data, name, label="model_name"):
    return {
        labels.get(label, "?"): value
        for sample_name, labels, value in metric_data.get(name, [])
        if not sample_name.endswith("_created")
    }


def histogram_stats(metric_data, name, label="model_name"):
    output = {}
    for sample_name, labels, value in metric_data.get(name, []):
        key = labels.get(label, "?")
        if sample_name.endswith("_count"):
            output.setdefault(key, {})["count"] = int(value)
        elif sample_name.endswith("_sum"):
            output.setdefault(key, {})["sum"] = float(value)
    for stats in output.values():
        count = stats.get("count", 0)
        stats["avg"] = stats.get("sum", 0.0) / count if count else 0.0
    return output


def prometheus_query_range(query, minutes=60, step="60s"):
    end = time.time()
    start = end - minutes * 60
    try:
        response = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query_range",
            params={"query": query, "start": start, "end": end, "step": step},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        raise ApiError(f"Prometheus query failed: {exc}") from exc
    if data.get("status") != "success":
        raise ApiError(f"Prometheus query error: {data.get('error')}")
    return [
        (result["metric"], [(float(ts), float(val)) for ts, val in result["values"]])
        for result in data["data"]["result"]
    ]


# Project 09 release controls.
RELEASE_CONTROL_TOKEN = (
    os.environ.get("MRE_RELEASE_CONTROL_TOKEN")
    or os.environ.get("RELEASE_CONTROL_TOKEN", "")
)


def get_release(model_name):
    return _request("GET", f"/releases/{model_name}", timeout=10).json()


def get_releases():
    return _request("GET", "/releases", timeout=10).json()


def get_release_events(model_name, limit=100):
    return _request(
        "GET", f"/releases/{model_name}/events?limit={int(limit)}", timeout=10
    ).json()


def release_action(method, path, payload):
    if not RELEASE_CONTROL_TOKEN:
        raise ApiError(
            "Release controls are disabled. Set MRE_RELEASE_CONTROL_TOKEN to "
            "the same value as the API's RELEASE_CONTROL_TOKEN."
        )
    return _request(
        method, path, payload=payload, timeout=20,
        headers={"X-Release-Token": RELEASE_CONTROL_TOKEN},
    ).json()
