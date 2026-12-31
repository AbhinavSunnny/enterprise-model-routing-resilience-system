"""Model Routing & Resilience dashboard."""
import sys
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _APP_DIR.parents[1]
for _path in (str(_REPO_ROOT), str(_APP_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from dotenv import load_dotenv
load_dotenv(_REPO_ROOT / ".env")

import pandas as pd
import streamlit as st

from api_client import ApiError, counter_sum, metrics, routing_status
from assistant_view import render_assistant
from routing_view import render_routing
from theme import inject_css, kpi_card, section

st.set_page_config(
    page_title="Model Routing & Resilience",
    page_icon="🔀",
    layout="wide",
)
inject_css()

with st.sidebar:
    st.markdown("### MODEL ROUTING")
    st.caption("Resilience Platform")
    st.markdown("**CORE OPERATIONS**")
    page = st.radio(
        "Navigation",
        ["Routing Resilience", "Overview", "Metrics", "AI Assistant"],
        key="model_routing_navigation",
        index=0,
        label_visibility="collapsed",
    )
    st.markdown("---")
    st.markdown(
        "<p style='font-size:0.8rem;color:#64748B;'>Monitoring: "
        "<a href='http://localhost:3003'>Grafana</a> · "
        "<a href='http://localhost:9094'>Prometheus</a><br>"
        "API docs: <a href='http://localhost:8011/docs'>/docs</a></p>",
        unsafe_allow_html=True,
    )

st.title("Model Routing & Resilience")
st.caption(
    "Intelligent inference routing · Automatic failover · "
    "Circuit-breaker recovery · Observability"
)


def _metric_samples(data, prefix):
    """Return Prometheus samples whose metric name starts with prefix."""
    samples = []
    for family_samples in data.values():
        for sample_name, labels, value in family_samples:
            if sample_name.startswith(prefix):
                samples.append((sample_name, labels, value))
    return samples


def _render_overview():
    section(
        "Overview",
        "Live health and utilization of the primary and fallback inference services.",
    )
    try:
        status = routing_status()
    except ApiError as exc:
        st.error(f"Routing gateway is unavailable: {exc}")
        return

    services = status.get("services", {})
    primary = services.get("primary", {})
    fallback = services.get("fallback", {})

    try:
        data = metrics()
        total_requests = counter_sum(data, "emrs_routing_requests_total")
        total_fallbacks = counter_sum(data, "emrs_routing_fallbacks_total")
    except ApiError:
        total_requests = None
        total_fallbacks = None

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card(
            "Gateway status",
            status.get("status", "unknown"),
            tone="success" if status.get("status") == "healthy" else "warning",
        )
    with c2:
        kpi_card(
            "Primary service",
            primary.get("health", "unknown"),
            tone="success" if primary.get("health") == "healthy" else "failure",
        )
    with c3:
        kpi_card(
            "Fallback service",
            fallback.get("health", "unknown"),
            tone="success" if fallback.get("health") == "healthy" else "failure",
        )
    with c4:
        kpi_card("Routed requests", str(total_requests) if total_requests is not None else "—")

    c1, c2 = st.columns(2)
    with c1:
        kpi_card("Fallback events", str(total_fallbacks) if total_fallbacks is not None else "—")
    with c2:
        kpi_card("Routing policy", status.get("routing_policy", "unknown"))

    rows = []
    for service_name, item in services.items():
        rows.append({
            "Service": service_name,
            "Health": item.get("health"),
            "Circuit breaker": item.get("circuit_breaker"),
            "Consecutive failures": item.get("consecutive_failures"),
            "Recovery in (s)": item.get("recovery_in_seconds"),
            "Active requests": item.get("active_requests"),
            "Max concurrency": item.get("max_concurrency"),
            "Utilization": item.get("utilization"),
            "Last error": item.get("last_error"),
        })
    st.markdown("### Model-service status")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def _render_metrics():
    section(
        "Routing Metrics",
        "Request volume, fallback activity, service errors and end-to-end routing latency.",
    )
    try:
        data = metrics()
    except ApiError as exc:
        st.error(f"Routing metrics are unavailable: {exc}")
        return

    total_requests = counter_sum(data, "emrs_routing_requests_total")
    total_fallbacks = counter_sum(data, "emrs_routing_fallbacks_total")
    total_errors = counter_sum(data, "emrs_routing_service_errors_total")

    latency_sum = 0.0
    latency_count = 0
    for sample_name, _labels, value in _metric_samples(data, "emrs_routing_latency_seconds_"):
        if sample_name.endswith("_sum"):
            latency_sum += float(value)
        elif sample_name.endswith("_count"):
            latency_count += int(value)
    average_latency_ms = (latency_sum / latency_count * 1000) if latency_count else None

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card("Routed requests", str(total_requests))
    with c2:
        kpi_card("Fallback events", str(total_fallbacks))
    with c3:
        kpi_card("Service errors", str(total_errors), tone="warning" if total_errors else "success")
    with c4:
        kpi_card("Average routing latency", f"{average_latency_ms:.1f} ms" if average_latency_ms is not None else "—")

    fallback_rows = [
        {"Reason": labels.get("reason", "unknown"), "Requests": int(value)}
        for _name, labels, value in _metric_samples(data, "emrs_routing_fallbacks_total")
    ]
    if fallback_rows:
        st.markdown("### Fallback reasons")
        st.dataframe(pd.DataFrame(fallback_rows), use_container_width=True, hide_index=True)

    health_rows = [
        {"Service": labels.get("service", "unknown"), "Healthy": bool(value)}
        for _name, labels, value in _metric_samples(data, "emrs_routing_service_health")
    ]
    utilization_rows = [
        {"Service": labels.get("service", "unknown"), "Utilization": round(float(value), 4)}
        for _name, labels, value in _metric_samples(data, "emrs_routing_service_utilization")
    ]
    if health_rows or utilization_rows:
        st.markdown("### Live service telemetry")
        health_by_service = {row["Service"]: row["Healthy"] for row in health_rows}
        utilization_by_service = {row["Service"]: row["Utilization"] for row in utilization_rows}
        names = sorted(set(health_by_service) | set(utilization_by_service))
        st.dataframe(pd.DataFrame([
            {
                "Service": name,
                "Healthy": health_by_service.get(name),
                "Utilization": utilization_by_service.get(name),
            }
            for name in names
        ]), use_container_width=True, hide_index=True)

    if total_requests == 0:
        st.info("No routed requests have been recorded yet. Submit a request from Routing Resilience to populate these metrics.")


if page == "Routing Resilience":
    render_routing()
elif page == "Overview":
    _render_overview()
elif page == "Metrics":
    _render_metrics()
elif page == "AI Assistant":
    render_assistant()
