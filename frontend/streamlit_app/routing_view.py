"""Project 10 routing operations dashboard page."""
import streamlit as st

from api_client import ApiError, routing_events, routing_predict, routing_status
from theme import badge, kpi_card, section


def render_routing():
    section(
        "Enterprise Model Routing",
        "Submit an inference request through the gateway, inspect both model services, "
        "and review health-aware fallback and circuit-breaker state.",
    )

    try:
        status = routing_status()
    except ApiError as exc:
        st.error(f"Routing status unavailable: {exc}")
        status = None

    if status:
        services = status.get("services", {})
        primary = services.get("primary", {})
        fallback = services.get("fallback", {})
        c1, c2, c3 = st.columns(3)
        with c1:
            kpi_card("Routing status", status.get("status", "unknown"),
                     tone="success" if status.get("status") == "healthy" else "warning")
        with c2:
            kpi_card("Primary service", primary.get("health", "unknown"),
                     tone="success" if primary.get("health") == "healthy" else "failure")
        with c3:
            kpi_card("Fallback service", fallback.get("health", "unknown"),
                     tone="success" if fallback.get("health") == "healthy" else "failure")

        rows = []
        for name, item in services.items():
            rows.append({
                "Service": name,
                "Health": item.get("health"),
                "Circuit breaker": item.get("circuit_breaker"),
                "Consecutive failures": item.get("consecutive_failures"),
                "Recovery in (s)": item.get("recovery_in_seconds"),
                "In flight": item.get("active_requests"),
                "Capacity": item.get("max_concurrency"),
                "Utilization": item.get("utilization"),
                "Last error": item.get("last_error"),
            })
        st.markdown("**Model-service state**")
        st.dataframe(rows, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("### Test a routed inference request")
    # Initialize widget state explicitly for reliable Streamlit reruns.
    widget_defaults = {
        "p10_type": "L",
        "p10_air": 300.0,
        "p10_process": 310.0,
        "p10_speed": 1500.0,
        "p10_torque": 40.0,
        "p10_wear": 10.0,
    }
    for key, default in widget_defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default

    with st.form("project10_route_prediction"):
        c1, c2 = st.columns(2)
        machine_type = c1.selectbox("Machine type", ["L", "M", "H"], key="p10_type")
        air_temp = c1.number_input("Air temperature [K]", 250.0, 350.0, 300.0, 1.0, key="p10_air")
        process_temp = c1.number_input("Process temperature [K]", 250.0, 400.0, 310.0, 1.0, key="p10_process")
        speed = c2.number_input("Rotational speed [rpm]", 0.0, 10000.0, 1500.0, 1.0, key="p10_speed")
        torque = c2.number_input("Torque [Nm]", 0.0, 200.0, 40.0, 1.0, key="p10_torque")
        wear = c2.number_input("Tool wear [min]", 0.0, 300.0, 10.0, 1.0, key="p10_wear")
        submit = st.form_submit_button("Route request", use_container_width=True)

    if submit:
        payload = {
            "type": machine_type,
            "air_temperature": air_temp,
            "process_temperature": process_temp,
            "rotational_speed": speed,
            "torque": torque,
            "tool_wear": wear,
        }
        try:
            result = routing_predict(payload)
        except ApiError as exc:
            st.error(f"Routing failed: {exc}")
        else:
            st.success(f"Request served by {result.get('selected_service')} / {result.get('model_name')}")
            c1, c2, c3 = st.columns(3)
            with c1:
                kpi_card("Prediction", result.get("prediction_label", "—"))
            with c2:
                kpi_card("Probability", f"{float(result.get('probability', 0))*100:.2f}%")
            with c3:
                kpi_card("Gateway latency", f"{result.get('latency_ms', 0):.1f} ms")
            if result.get("fallback_used"):
                badge(f"Non-primary route: {result.get('fallback_reason')}", "warning")
            st.json({
                "selected_service": result.get("selected_service"),
                "fallback_used": result.get("fallback_used"),
                "fallback_reason": result.get("fallback_reason"),
                "routing_reason": result.get("routing_reason"),
                "attempted_services": result.get("attempted_services"),
                "request_id": result.get("request_id"),
            })

    st.markdown("---")
    st.markdown("### Routing audit history")
    try:
        events = routing_events(50).get("events", [])
        if events:
            st.dataframe([
                {
                    "Timestamp": event.get("timestamp"),
                    "Event": event.get("event_type"),
                    "Selected service": event.get("model_name"),
                    "Request ID": event.get("request_id"),
                    "Evidence": event.get("detail"),
                }
                for event in events
            ], use_container_width=True, hide_index=True)
        else:
            st.caption("No routing events recorded yet. Submit a routed request to create evidence.")
    except ApiError as exc:
        st.warning(f"Routing audit history unavailable: {exc}")

    st.info(
        "Controlled failure exercise: in a terminal run `docker compose stop model-primary`, "
        "submit a routed request, and confirm that the fallback service handles it. "
        "Restore the primary with `docker compose start model-primary`."
    )
