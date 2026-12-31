"""Health- and load-aware request routing across model-service processes."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.monitoring.audit import audit_store
from app.routing.circuit_breaker import CircuitBreaker
from app.routing.metrics import (
    ROUTING_CIRCUIT_STATE,
    ROUTING_FALLBACKS,
    ROUTING_LATENCY,
    ROUTING_REQUESTS,
    ROUTING_SERVICE_ERRORS,
    ROUTING_SERVICE_HEALTH,
    ROUTING_SERVICE_LATENCY,
    ROUTING_SERVICE_UTILIZATION,
)

logger = logging.getLogger(__name__)


class RoutingContractError(RuntimeError):
    """Raised when a model service violates the internal response contract."""

    def __init__(self, message: str, attempts: list[dict[str, Any]]):
        super().__init__(message)
        self.attempts = attempts


class RoutingUnavailable(RuntimeError):
    """Raised when no configured model service can serve a request."""

    def __init__(self, message: str, attempts: list[dict[str, Any]]):
        super().__init__(message)
        self.attempts = attempts


class ServiceOverloaded(RuntimeError):
    """A healthy service rejected work because its in-flight limit was reached."""


@dataclass
class ServiceRuntime:
    name: str
    base_url: str
    breaker: CircuitBreaker
    healthy: bool | None = None
    health_checked_at: float = 0.0
    last_error: str | None = None
    active_requests: int = 0
    max_concurrency: int = 1
    utilization: float = 0.0
    gateway_inflight: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


class ModelRouter:
    """Routes requests according to health and current in-flight utilization.

    ``least_loaded`` probes both services and sorts healthy services by
    active_requests/max_concurrency (primary wins ties). The primary is still
    preferred when loads are equivalent. A failed/overloaded request proceeds
    to the next eligible service. Circuit state is process-local, so operate
    one gateway replica until shared circuit state or a service mesh is added.
    """

    def __init__(
        self,
        primary_url: str,
        fallback_url: str,
        timeout_seconds: float = 3.0,
        health_timeout_seconds: float = 0.75,
        health_cache_ttl_seconds: float = 1.0,
        max_retries_per_service: int = 1,
        failure_threshold: int = 2,
        recovery_timeout_seconds: float = 15.0,
        policy: str = "least_loaded",
        client: Any | None = None,
    ):
        if not primary_url or not fallback_url:
            raise ValueError("Both primary and fallback model-service URLs are required")
        if primary_url.rstrip("/") == fallback_url.rstrip("/"):
            raise ValueError("Primary and fallback URLs must be different")
        if max_retries_per_service < 0:
            raise ValueError("max_retries_per_service must be >= 0")
        if policy not in {"least_loaded", "primary_preferred"}:
            raise ValueError("policy must be 'least_loaded' or 'primary_preferred'")
        self.timeout_seconds = timeout_seconds
        self.health_timeout_seconds = health_timeout_seconds
        self.health_cache_ttl_seconds = health_cache_ttl_seconds
        self.max_retries_per_service = max_retries_per_service
        self.policy = policy
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_seconds))
        self._owns_client = client is None
        self.services = [
            ServiceRuntime(
                "primary", primary_url.rstrip("/"),
                CircuitBreaker(failure_threshold, recovery_timeout_seconds),
            ),
            ServiceRuntime(
                "fallback", fallback_url.rstrip("/"),
                CircuitBreaker(failure_threshold, recovery_timeout_seconds),
            ),
        ]
        for service in self.services:
            ROUTING_SERVICE_UTILIZATION.labels(service=service.name).set(0)
            ROUTING_CIRCUIT_STATE.labels(service=service.name).set(0)

    @staticmethod
    def _record_audit(event_type: str, detail: dict, request_id: str | None):
        try:
            audit_store.record_event(
                event_type,
                model_name=detail.get("selected_service"),
                detail=detail,
                request_id=request_id,
            )
        except Exception:
            logger.exception("Could not persist routing audit event: %s", event_type)

    def _set_circuit_metric(self, service: ServiceRuntime):
        state = service.breaker.snapshot().state
        ROUTING_CIRCUIT_STATE.labels(service=service.name).set(
            {"closed": 0, "open": 1, "half_open": 2}[state]
        )

    def _health_is_current(
        self, service: ServiceRuntime, force: bool = False,
        record_failure: bool = True,
    ) -> bool:
        now = time.monotonic()
        with service.lock:
            current = (
                not force
                and service.healthy is not None
                and now - service.health_checked_at < self.health_cache_ttl_seconds
            )
            if current:
                return bool(service.healthy)

        healthy = False
        health_data: dict[str, Any] = {}
        try:
            response = self.client.get(
                f"{service.base_url}/internal/health",
                timeout=self.health_timeout_seconds,
            )
            if response.status_code == 200:
                health_data = response.json()
                healthy = (
                    health_data.get("status") == "healthy"
                    and health_data.get("model_loaded") is True
                )
        except Exception as exc:
            with service.lock:
                service.last_error = f"health_probe: {type(exc).__name__}: {exc}"
            ROUTING_SERVICE_ERRORS.labels(
                service=service.name, error_type="health_probe"
            ).inc()
            logger.warning("Model service %s health probe failed: %s", service.name, exc)

        active = max(0, int(health_data.get("active_requests", 0)))
        capacity = max(1, int(health_data.get("max_concurrency", 1)))
        with service.lock:
            service.healthy = healthy
            service.health_checked_at = now
            service.active_requests = active
            service.max_concurrency = capacity
            service.utilization = min(1.0, active / capacity)
            if healthy:
                service.last_error = None
        ROUTING_SERVICE_HEALTH.labels(service=service.name).set(1 if healthy else 0)
        ROUTING_SERVICE_UTILIZATION.labels(service=service.name).set(
            self._effective_utilization(service)
        )
        if not healthy and record_failure:
            service.breaker.record_failure()
            self._set_circuit_metric(service)
        return healthy

    @staticmethod
    def _effective_utilization(service: ServiceRuntime) -> float:
        # Use max, not sum: a fresh service health probe may already include
        # the gateway's in-flight work, while this local counter covers work
        # launched since the last probe.
        with service.lock:
            local_ratio = service.gateway_inflight / max(1, service.max_concurrency)
            return round(min(1.0, max(service.utilization, local_ratio)), 4)

    def _reserve_service(self, service: ServiceRuntime) -> bool:
        with service.lock:
            effective = max(
                service.utilization,
                service.gateway_inflight / max(1, service.max_concurrency),
            )
            if effective >= 1.0:
                return False
            service.gateway_inflight += 1
            effective = max(
                service.utilization,
                service.gateway_inflight / max(1, service.max_concurrency),
            )
        ROUTING_SERVICE_UTILIZATION.labels(service=service.name).set(min(1.0, effective))
        return True

    def _release_service(self, service: ServiceRuntime):
        with service.lock:
            service.gateway_inflight = max(0, service.gateway_inflight - 1)
            effective = max(
                service.utilization,
                service.gateway_inflight / max(1, service.max_concurrency),
            )
        ROUTING_SERVICE_UTILIZATION.labels(service=service.name).set(min(1.0, effective))

    def _attempt(self, service: ServiceRuntime, payload: dict, request_id: str | None):
        """Make bounded attempts against one service. Return result or error."""
        last_error: Exception | None = None
        for attempt_number in range(self.max_retries_per_service + 1):
            started = time.perf_counter()
            try:
                response = self.client.post(
                    f"{service.base_url}/internal/predict",
                    json=payload,
                    headers={"X-Request-ID": request_id} if request_id else {},
                    timeout=self.timeout_seconds,
                )
                duration = time.perf_counter() - started
                ROUTING_SERVICE_LATENCY.labels(service=service.name).observe(duration)
                if response.status_code == 429:
                    raise ServiceOverloaded("upstream_in_flight_limit_reached")
                if response.status_code >= 500:
                    raise RuntimeError(f"upstream_http_{response.status_code}")
                if response.status_code >= 400:
                    raise ValueError(
                        f"upstream_http_{response.status_code}: {response.text[:200]}"
                    )
                data = response.json()
                required = {
                    "probability", "prediction", "prediction_label",
                    "model_name", "threshold",
                }
                if not required.issubset(data):
                    raise ValueError("model service response is missing required fields")
                service.breaker.record_success()
                self._set_circuit_metric(service)
                with service.lock:
                    service.last_error = None
                    service.healthy = True
                    service.health_checked_at = time.monotonic()
                ROUTING_SERVICE_HEALTH.labels(service=service.name).set(1)
                return data, None
            except ServiceOverloaded as exc:
                last_error = exc
                if service.breaker.snapshot().state == "half_open":
                    service.breaker.release_probe()
                    self._set_circuit_metric(service)
                ROUTING_SERVICE_ERRORS.labels(
                    service=service.name, error_type="overloaded"
                ).inc()
                with service.lock:
                    service.last_error = str(exc)
                # Capacity pressure is a load-shedding signal, not proof the
                # service is dead; do not open its circuit for a 429 alone.
                break
            except (
                httpx.TimeoutException, httpx.TransportError, RuntimeError, ValueError
            ) as exc:
                last_error = exc
                error_type = (
                    "timeout" if isinstance(exc, httpx.TimeoutException)
                    else "contract_or_http" if isinstance(exc, ValueError)
                    else "upstream_error"
                )
                ROUTING_SERVICE_ERRORS.labels(
                    service=service.name, error_type=error_type
                ).inc()
                service.breaker.record_failure()
                self._set_circuit_metric(service)
                with service.lock:
                    service.last_error = f"{type(exc).__name__}: {exc}"
                    if isinstance(
                        exc, (httpx.TimeoutException, httpx.TransportError, RuntimeError)
                    ):
                        service.healthy = False
                        ROUTING_SERVICE_HEALTH.labels(service=service.name).set(0)
                if isinstance(exc, ValueError):
                    break
                if attempt_number >= self.max_retries_per_service:
                    break
                if service.breaker.snapshot().state == "open":
                    break
        return None, last_error

    def route(self, payload: dict, request_id: str | None = None) -> dict:
        started = time.perf_counter()
        attempts: list[dict[str, Any]] = []
        candidates: list[tuple[int, ServiceRuntime]] = []
        primary_reason = "primary_unavailable"

        # Check both services up front. This provides real health-aware,
        # least-loaded selection rather than a static model-name switch.
        for index, service in enumerate(self.services):
            if not service.breaker.allow_request():
                attempts.append({
                    "service": service.name,
                    "status": "skipped",
                    "reason": "circuit_open",
                })
                if index == 0:
                    primary_reason = "primary_circuit_open"
                self._set_circuit_metric(service)
                continue
            force_probe = service.breaker.snapshot().state == "half_open"
            if not self._health_is_current(service, force=force_probe):
                attempts.append({
                    "service": service.name,
                    "status": "unhealthy",
                    "reason": "health_probe_failed",
                })
                if index == 0:
                    primary_reason = "primary_unhealthy"
                continue
            candidates.append((index, service))

        if self.policy == "least_loaded":
            candidates.sort(key=lambda pair: (self._effective_utilization(pair[1]), pair[0]))

        primary_was_candidate = any(service.name == "primary" for _, service in candidates)
        for _, service in candidates:
            if not self._reserve_service(service):
                attempts.append({"service": service.name, "status": "skipped", "reason": "gateway_in_flight_capacity"})
                if service.breaker.snapshot().state == "half_open":
                    service.breaker.release_probe()
                    self._set_circuit_metric(service)
                if service.name == "primary":
                    primary_reason = "primary_load_shed"
                continue
            try:
                data, error = self._attempt(service, payload, request_id)
            finally:
                self._release_service(service)
            if data is not None:
                for _, other_service in candidates:
                    if other_service is not service and other_service.breaker.snapshot().state == "half_open":
                        other_service.breaker.release_probe()
                        self._set_circuit_metric(other_service)
                fallback_used = service.name != "primary"
                routing_reason = "primary_preferred"
                fallback_reason = None
                if fallback_used:
                    if not primary_was_candidate:
                        fallback_reason = primary_reason
                    elif not any(
                        item.get("service") == "primary" and item.get("status") == "failed"
                        for item in attempts
                    ):
                        fallback_reason = "primary_load_shed"
                    else:
                        fallback_reason = primary_reason
                    routing_reason = fallback_reason
                total_seconds = time.perf_counter() - started
                data.update({
                    "selected_service": service.name,
                    "fallback_used": fallback_used,
                    "fallback_reason": fallback_reason,
                    "routing_reason": routing_reason,
                    "attempted_services": [
                        item["service"] for item in attempts
                    ] + [service.name],
                    "request_id": request_id,
                    "latency_ms": round(total_seconds * 1000, 3),
                })
                ROUTING_REQUESTS.labels(
                    selected_service=service.name, outcome="success"
                ).inc()
                if fallback_used:
                    ROUTING_FALLBACKS.labels(reason=fallback_reason or "non_primary_selected").inc()
                ROUTING_LATENCY.observe(total_seconds)
                self._record_audit("routing_success", {
                    "selected_service": service.name,
                    "fallback_used": fallback_used,
                    "fallback_reason": fallback_reason,
                    "routing_reason": routing_reason,
                    "attempts": attempts + [{"service": service.name, "status": "success"}],
                    "latency_ms": data["latency_ms"],
                    "model_name": data.get("model_name"),
                }, request_id)
                return data

            attempts.append({
                "service": service.name,
                "status": "failed",
                "reason": type(error).__name__ if error else "unknown",
            })
            if isinstance(error, ValueError):
                total_seconds = time.perf_counter() - started
                ROUTING_REQUESTS.labels(
                    selected_service="none", outcome="contract_error"
                ).inc()
                ROUTING_LATENCY.observe(total_seconds)
                self._record_audit("routing_failure", {
                    "attempts": attempts,
                    "failure_type": "upstream_contract_error",
                }, request_id)
                raise RoutingContractError(
                    "A model service returned an invalid response contract", attempts
                ) from error
            if service.name == "primary":
                if isinstance(error, httpx.TimeoutException):
                    primary_reason = "primary_timeout"
                elif isinstance(error, ServiceOverloaded):
                    primary_reason = "primary_load_shed"
                elif error:
                    primary_reason = "primary_request_failed"

        total_seconds = time.perf_counter() - started
        ROUTING_REQUESTS.labels(
            selected_service="none", outcome="unavailable"
        ).inc()
        ROUTING_LATENCY.observe(total_seconds)
        self._record_audit("routing_failure", {
            "attempts": attempts,
            "latency_ms": round(total_seconds * 1000, 3),
        }, request_id)
        raise RoutingUnavailable(
            "No model service is currently able to serve this request", attempts
        )

    def compare(self, payload: dict, request_id: str | None = None) -> dict:
        """Compare both model services without mutating routing circuit state.

        This diagnostic path performs one bounded inference per eligible service.
        It does not call record_success/record_failure and does not count as a
        normal routed request. Open/half-open circuits are not probed here.
        """
        started = time.perf_counter()
        results: dict[str, dict[str, Any]] = {}

        for service in self.services:
            circuit = service.breaker.snapshot()
            if circuit.state != "closed":
                results[service.name] = {
                    "available": False,
                    "reason": "circuit_open" if circuit.state == "open" else "circuit_half_open",
                }
                continue

            if not self._health_is_current(service, force=True, record_failure=False):
                results[service.name] = {"available": False, "reason": "health_probe_failed"}
                continue

            if not self._reserve_service(service):
                results[service.name] = {"available": False, "reason": "service_at_capacity"}
                continue

            request_started = time.perf_counter()
            try:
                response = self.client.post(
                    f"{service.base_url}/internal/predict",
                    json=payload,
                    headers={"X-Request-ID": request_id} if request_id else {},
                    timeout=self.timeout_seconds,
                )
                elapsed = time.perf_counter() - request_started
                ROUTING_SERVICE_LATENCY.labels(service=service.name).observe(elapsed)
                if response.status_code == 429:
                    raise ServiceOverloaded("upstream_in_flight_limit_reached")
                if response.status_code >= 500:
                    raise RuntimeError(f"upstream_http_{response.status_code}")
                if response.status_code >= 400:
                    raise ValueError(f"upstream_http_{response.status_code}: {response.text[:200]}")
                data = response.json()
                required = {"probability", "prediction", "prediction_label", "model_name", "threshold"}
                if not required.issubset(data):
                    raise ValueError("model service response is missing required fields")
                results[service.name] = {
                    "available": True,
                    "model_name": data.get("model_name"),
                    "prediction": data.get("prediction"),
                    "prediction_label": data.get("prediction_label"),
                    "probability": data.get("probability"),
                    "threshold": data.get("threshold"),
                    "inference_latency_ms": data.get("inference_latency_ms", round(elapsed * 1000, 3)),
                }
            except Exception as exc:
                error_type = "overloaded" if isinstance(exc, ServiceOverloaded) else "comparison_error"
                ROUTING_SERVICE_ERRORS.labels(service=service.name, error_type=error_type).inc()
                results[service.name] = {
                    "available": False,
                    "reason": type(exc).__name__,
                    "detail": str(exc)[:200],
                }
            finally:
                self._release_service(service)

        primary = results.get("primary", {})
        fallback = results.get("fallback", {})
        both_available = bool(primary.get("available") and fallback.get("available"))
        comparison = {
            "both_available": both_available,
            "prediction_agreement": None,
            "probability_difference": None,
            "probability_difference_percentage_points": None,
        }
        if both_available:
            comparison["prediction_agreement"] = primary["prediction"] == fallback["prediction"]
            difference = abs(float(primary["probability"]) - float(fallback["probability"]))
            comparison["probability_difference"] = round(difference, 6)
            comparison["probability_difference_percentage_points"] = round(difference * 100, 2)

        response = {
            "request_id": request_id,
            "services": results,
            "comparison": comparison,
            "comparison_latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self._record_audit(
            "routing_comparison",
            {"services": results, "comparison": comparison,
             "comparison_latency_ms": response["comparison_latency_ms"]},
            request_id,
        )
        return response

    def status(self) -> dict:
        results = {}
        for service in self.services:
            # Status reads refresh health/load telemetry but do not reserve a
            # half-open inference probe or alter circuit-breaker counters.
            self._health_is_current(service, record_failure=False)
            with service.lock:
                healthy = service.healthy
                checked_at = service.health_checked_at
                last_error = service.last_error
                active = service.active_requests
                capacity = service.max_concurrency
                utilization = service.utilization
                gateway_inflight = service.gateway_inflight
            snapshot = service.breaker.snapshot()
            results[service.name] = {
                "url": service.base_url,
                "health": "healthy" if healthy is True else "unhealthy" if healthy is False else "unknown",
                "circuit_breaker": snapshot.state,
                "consecutive_failures": snapshot.consecutive_failures,
                "recovery_in_seconds": snapshot.recovery_in_seconds,
                "active_requests": active,
                "max_concurrency": capacity,
                "utilization": self._effective_utilization(service),
                "gateway_in_flight": gateway_inflight,
                "last_health_check_age_seconds": (
                    round(max(0.0, time.monotonic() - checked_at), 3) if checked_at else None
                ),
                "last_error": last_error,
            }
        all_healthy = all(item["health"] == "healthy" for item in results.values())
        any_healthy = any(item["health"] == "healthy" for item in results.values())
        return {
            "status": "healthy" if all_healthy else "degraded" if any_healthy else "unknown_or_unavailable",
            "routing_policy": self.policy,
            "services": results,
        }

    def close(self):
        if self._owns_client:
            self.client.close()


routing_manager = ModelRouter(
    primary_url=settings.ROUTING_PRIMARY_URL,
    fallback_url=settings.ROUTING_FALLBACK_URL,
    timeout_seconds=settings.ROUTING_TIMEOUT_SECONDS,
    health_timeout_seconds=settings.ROUTING_HEALTH_TIMEOUT_SECONDS,
    health_cache_ttl_seconds=settings.ROUTING_HEALTH_CACHE_TTL_SECONDS,
    max_retries_per_service=settings.ROUTING_MAX_RETRIES_PER_SERVICE,
    failure_threshold=settings.ROUTING_CIRCUIT_FAILURE_THRESHOLD,
    recovery_timeout_seconds=settings.ROUTING_CIRCUIT_RECOVERY_SECONDS,
    policy=settings.ROUTING_POLICY,
)
