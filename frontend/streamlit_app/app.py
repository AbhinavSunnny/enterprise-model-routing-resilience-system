"""Project 10 — Enterprise Model Routing Resilience System dashboard."""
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

from api_client import (
    ApiError, counter_sum, gauge_map, health, histogram_stats, metrics,
    predict, prometheus_query_range, ready,
)
from assistant_view import render_assistant
from drift_view import render_drift
from registry_view import render_registry
from release_view import render_releases
from routing_view import render_routing
from theme import badge, inject_css, kpi_card, section

st.set_page_config(
    page_title="Project 10 — Enterprise Model Routing Resilience",
    page_icon="🔀",
    layout="wide",
)
inject_css()

with st.sidebar:
    st.markdown("### Project 10 Dashboard")
    st.caption("Enterprise Model Routing Resilience System")
    page = st.radio(
        "Navigation",
        ["Routing Resilience", "Overview", "Predict", "Metrics", "Drift", "Model Registry", "Model Releases", "AI Assistant"],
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

st.title("Enterprise Model Routing Resilience System")
st.caption("Runtime model routing, fallback, recovery and inherited model-release governance")


def _load_serving_state():
    state = {"api_ok": False, "ready": None, "ready_code": None, "deps": {}, "m": {}, "metrics_ok": False}
    try:
        health()
        state["api_ok"] = True
    except ApiError:
        pass
    try:
        body, code = ready()
        state["ready"], state["ready_code"] = body, code
        state["deps"] = body.get("dependencies", {})
    except ApiError:
        pass
    try:
        state["m"] = metrics()
        state["metrics_ok"] = True
    except ApiError:
        pass
    return state


def render_overview():
    section("Overview", "API readiness and inherited model-serving health.")
    state = _load_serving_state()
    data = state["m"]
    total = counter_sum(data, "mre_predictions_total") if state["metrics_ok"] else None
    errors = counter_sum(data, "mre_prediction_errors_total") if state["metrics_ok"] else None
    latency = histogram_stats(data, "mre_prediction_latency_seconds") if state["metrics_ok"] else {}
    avg = (sum(item["avg"] for item in latency.values()) / len(latency)) if latency else None
    ready_body = state["ready"] or {}
    status = ready_body.get("status", "unavailable") if state["ready"] else "unavailable"
    degraded = ready_body.get("degraded", False)
    tone = "success" if state["ready_code"] == 200 and not degraded else "warning" if state["ready_code"] == 200 else "failure"
    c1, c2, c3, c4 = st.columns(4)
    with c1: kpi_card("API", "Connected" if state["api_ok"] else "Unreachable", tone="success" if state["api_ok"] else "failure")
    with c2: kpi_card("Readiness", status, sub="degraded" if degraded else None, tone=tone)
    with c3: kpi_card("Legacy predictions", str(total) if total is not None else "—")
    with c4: kpi_card("Legacy avg latency", f"{avg*1000:.1f} ms" if avg is not None else "—")
    deps = state["deps"]
    c1, c2 = st.columns(2)
    with c1: kpi_card("Random Forest", deps.get("primary_model", "unknown"), tone="success" if deps.get("primary_model") == "healthy" else "failure")
    with c2: kpi_card("XGBoost", deps.get("backup_model", "unknown"), tone="success" if deps.get("backup_model") == "healthy" else "failure")
    if errors: badge(f"{errors} legacy prediction error(s)", "warning")
    if not state["api_ok"]: st.warning("API unreachable — start Docker Compose using the Project 10 README.")


def render_predict():
    section("Legacy Prediction Endpoint", "Project 09's original /predict route is preserved for comparison.")
    with st.form("legacy_predict_form"):
        c1, c2 = st.columns(2)
        machine_type = c1.selectbox("Machine type", ["L", "M", "H"])
        air_temp = c1.number_input("Air temperature [K]", 250.0, 350.0, 300.0, 1.0)
        process_temp = c1.number_input("Process temperature [K]", 250.0, 400.0, 310.0, 1.0)
        speed = c2.number_input("Rotational speed [rpm]", 0.0, 10000.0, 1500.0, 1.0)
        torque = c2.number_input("Torque [Nm]", 0.0, 200.0, 40.0, 1.0)
        wear = c2.number_input("Tool wear [min]", 0.0, 300.0, 10.0, 1.0)
        submitted = st.form_submit_button("Run legacy prediction", use_container_width=True)
    if not submitted: return
    payload = {"type": machine_type, "air_temperature": air_temp, "process_temperature": process_temp, "rotational_speed": speed, "torque": torque, "tool_wear": wear}
    try: result = predict(payload)
    except ApiError as exc:
        st.error(f"Prediction failed — {exc}")
        return
    probability = float(result.get("probability", 0.0))
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"### Decision: {result.get('prediction_label', '?')}")
        st.progress(probability)
        st.caption(f"Failure probability: {probability*100:.2f}%")
    with c2:
        kpi_card("Threshold", f"{result.get('threshold', 0):.3f}")
        kpi_card("Model", result.get("model_name", "?"))


def render_metrics():
    section("Serving Metrics", "Instant Prometheus metrics. Use Grafana for routing and service time-series dashboards.")
    try: data = metrics()
    except ApiError as exc:
        st.error(f"Metrics unavailable: {exc}")
        return
    total = counter_sum(data, "mre_predictions_total")
    errors = counter_sum(data, "mre_prediction_errors_total")
    routing_total = counter_sum(data, "emrs_routing_requests_total")
    routing_fallbacks = counter_sum(data, "emrs_routing_fallbacks_total")
    latency = histogram_stats(data, "mre_prediction_latency_seconds")
    avg = sum(x["avg"] for x in latency.values()) / len(latency) if latency else None
    c1, c2, c3, c4 = st.columns(4)
    with c1: kpi_card("Legacy predictions", str(total))
    with c2: kpi_card("Legacy errors", str(errors), tone="warning" if errors else "success")
    with c3: kpi_card("Routed requests", str(routing_total))
    with c4: kpi_card("Fallback events", str(routing_fallbacks), tone="warning" if routing_fallbacks else "success")
    if latency:
        st.markdown("**Legacy inference latency by model (ms)**")
        st.bar_chart(pd.DataFrame({"model": list(latency), "avg_latency_ms": [x["avg"]*1000 for x in latency.values()]}).set_index("model"))
    st.caption("Project 10 routing telemetry is available in Grafana at localhost:3003.")


if page == "Routing Resilience":
    render_routing()
elif page == "Overview":
    render_overview()
elif page == "Predict":
    render_predict()
elif page == "Metrics":
    render_metrics()
elif page == "Drift":
    render_drift()
elif page == "Model Registry":
    render_registry()
elif page == "Model Releases":
    render_releases()
elif page == "AI Assistant":
    render_assistant()
