"""Routing-focused assistant for the Model Routing & Resilience platform."""
import json
import os

import streamlit as st

from api_client import ApiError, counter_sum, metrics, routing_events, routing_status
from theme import section

DEFAULT_MODEL = "gpt-4o-mini"
HISTORY_LIMIT = 8

SYSTEM_PROMPT = """You are the operations assistant for a Model Routing & Resilience platform.
The platform routes inference requests between a primary model service and a fallback model service.
It uses health checks, in-flight utilization, bounded retries, timeouts, circuit breakers,
idempotency, routing audit events, and Prometheus telemetry.
Answer using ONLY the live snapshot provided in the conversation. Never invent health states,
request counts, latencies, model names, or incident details. If data is unavailable, say so.
Explain technical terms plainly and keep answers concise. Distinguish primary model selection
from fallback activation: under least-loaded routing, a healthy fallback may be selected when
it has lower utilization; fallback is not exclusively for outages.
"""


def build_routing_context():
    snapshot = {"routing_status": None, "recent_events": [], "metrics": None, "unavailable": []}
    try:
        snapshot["routing_status"] = routing_status()
    except ApiError as exc:
        snapshot["unavailable"].append(f"routing status: {exc}")
    try:
        snapshot["recent_events"] = routing_events(10).get("events", [])
    except ApiError as exc:
        snapshot["unavailable"].append(f"routing events: {exc}")
    try:
        metric_data = metrics()
        snapshot["metrics"] = {
            "routed_requests_total": counter_sum(metric_data, "emrs_routing_requests_total"),
            "fallback_events_total": counter_sum(metric_data, "emrs_routing_fallbacks_total"),
            "service_errors_total": counter_sum(metric_data, "emrs_routing_service_errors_total"),
        }
    except ApiError as exc:
        snapshot["unavailable"].append(f"Prometheus metrics: {exc}")
    return snapshot


def _ask_model(context, history):
    from openai import OpenAI

    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    response = client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", DEFAULT_MODEL),
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT + "\n\nLIVE ROUTING SNAPSHOT:\n" + json.dumps(context, default=str)},
            *history,
        ],
        temperature=0.2,
        max_tokens=500,
    )
    return response.choices[0].message.content or "The assistant returned an empty response."


def render_assistant():
    section(
        "Routing Assistant",
        "Ask questions about current model-service health, routing decisions, fallback events and circuit-breaker recovery.",
    )
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        st.info("Add OPENAI_API_KEY to the local .env file and restart the dashboard to enable the assistant.")
        return

    if "routing_chat_history" not in st.session_state:
        st.session_state["routing_chat_history"] = []

    if st.button("Clear conversation"):
        st.session_state["routing_chat_history"] = []
        st.rerun()

    for message in st.session_state["routing_chat_history"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Ask about primary/fallback health, routing or recovery…")
    if not prompt:
        return

    st.session_state["routing_chat_history"].append({"role": "user", "content": prompt})
    with st.spinner("Reading live routing status and telemetry…"):
        context = build_routing_context()
        history = st.session_state["routing_chat_history"][-HISTORY_LIMIT:]
        try:
            answer = _ask_model(context, history)
        except Exception as exc:
            answer = f"I couldn't complete the request ({type(exc).__name__}: {exc}). Check the API key, model access and network connection."

    st.session_state["routing_chat_history"].append({"role": "assistant", "content": answer})
    st.rerun()
