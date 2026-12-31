"""Low-cardinality Prometheus metrics for runtime model routing."""
from prometheus_client import Counter, Gauge, Histogram

ROUTING_REQUESTS = Counter(
    "emrs_routing_requests_total",
    "Gateway requests by selected service and outcome.",
    ["selected_service", "outcome"],
)
ROUTING_FALLBACKS = Counter(
    "emrs_routing_fallbacks_total",
    "Requests served by a non-primary service, by primary failure reason.",
    ["reason"],
)
ROUTING_SERVICE_ERRORS = Counter(
    "emrs_routing_service_errors_total",
    "Errors observed while communicating with a model service.",
    ["service", "error_type"],
)
ROUTING_LATENCY = Histogram(
    "emrs_routing_latency_seconds",
    "End-to-end gateway routing and inference latency.",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
ROUTING_SERVICE_LATENCY = Histogram(
    "emrs_routing_service_latency_seconds",
    "Model service request latency by logical service.",
    ["service"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
ROUTING_SERVICE_HEALTH = Gauge(
    "emrs_routing_service_health",
    "1 when the model service health probe succeeds, otherwise 0.",
    ["service"],
)
ROUTING_SERVICE_UTILIZATION = Gauge(
    "emrs_routing_service_utilization",
    "Estimated model-service in-flight utilization, from 0 to 1.",
    ["service"],
)
ROUTING_CIRCUIT_STATE = Gauge(
    "emrs_routing_circuit_state",
    "Circuit state: 0=closed, 1=open, 2=half-open.",
    ["service"],
)

MODEL_SERVICE_REQUESTS = Counter(
    "emrs_model_service_requests_total",
    "Requests executed by an independent model service.",
    ["model_name", "outcome"],
)
MODEL_SERVICE_LATENCY = Histogram(
    "emrs_model_service_inference_latency_seconds",
    "Inference latency inside a model service.",
    ["model_name"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
