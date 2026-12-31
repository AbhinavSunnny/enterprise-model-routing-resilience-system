"""Routing operations dashboard page."""
import streamlit as st

from api_client import ApiError, routing_compare, routing_events, routing_predict, routing_status
from theme import badge, kpi_card, section


def render_routing():
    section(
        "Model Routing & Resilience",
        "The router selects between two independently running models: Random Forest "
        "as primary and XGBoost as fallback. Inspect their health, load and circuit-breaker state.",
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
            kpi_card("Primary model · Random Forest", primary.get("health", "unknown"),
                     tone="success" if primary.get("health") == "healthy" else "failure",
                     sub="Primary inference service")
        with c3:
            kpi_card("Fallback model · XGBoost", fallback.get("health", "unknown"),
                     tone="success" if fallback.get("health") == "healthy" else "failure",
                     sub="Fallback inference service")

        rows = []
        for name, item in services.items():
            rows.append({
                "Model": "Random Forest" if name == "primary" else "XGBoost",
                "Role": "Primary" if name == "primary" else "Fallback",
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
        st.markdown("**Configured models and routing-service state**")
        st.dataframe(rows, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("### Test a routed inference request")
    # Initialize widget state explicitly for reliable Streamlit reruns.
    widget_defaults = {
        "routing_type": "L",
        "routing_air": 300.0,
        "routing_process": 310.0,
        "routing_speed": 1500.0,
        "routing_torque": 40.0,
        "routing_wear": 10.0,
    }
    for key, default in widget_defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default

    with st.form("model_route_prediction"):
        c1, c2 = st.columns(2)
        machine_type = c1.selectbox("Machine type", ["L", "M", "H"], key="routing_type")
        air_temp = c1.number_input("Air temperature [K]", 250.0, 350.0, 300.0, 1.0, key="routing_air")
        process_temp = c1.number_input("Process temperature [K]", 250.0, 400.0, 310.0, 1.0, key="routing_process")
        speed = c2.number_input("Rotational speed [rpm]", 0.0, 10000.0, 1500.0, 1.0, key="routing_speed")
        torque = c2.number_input("Torque [Nm]", 0.0, 200.0, 40.0, 1.0, key="routing_torque")
        wear = c2.number_input("Tool wear [min]", 0.0, 300.0, 10.0, 1.0, key="routing_wear")
        action_col1, action_col2 = st.columns(2)
        with action_col1:
            submit = st.form_submit_button("Route request", use_container_width=True)
        with action_col2:
            compare_submit = st.form_submit_button("Compare both models", use_container_width=True)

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


    if compare_submit:
        payload = {
            "type": machine_type,
            "air_temperature": air_temp,
            "process_temperature": process_temp,
            "rotational_speed": speed,
            "torque": torque,
            "tool_wear": wear,
        }
        st.markdown("---")
        st.markdown("### Side-by-side model comparison")
        st.caption(
            "The same input is sent to both services for diagnosis. This does not "
            "change the normal least-loaded routing policy."
        )
        try:
            comparison_result = routing_compare(payload)
        except ApiError as exc:
            st.error(f"Model comparison failed: {exc}")
        else:
            model_results = comparison_result.get("services", {})
            model_columns = st.columns(2)
            display_names = {
                "primary": "Random Forest · Primary",
                "fallback": "XGBoost · Fallback",
            }
            for column, service_name in zip(model_columns, ("primary", "fallback")):
                item = model_results.get(service_name, {})
                with column:
                    st.markdown(f"**{display_names[service_name]}**")
                    if item.get("available"):
                        kpi_card("Prediction", item.get("prediction_label", "—"))
                        kpi_card("Failure probability", f"{float(item.get('probability', 0))*100:.2f}%")
                        kpi_card("Decision threshold", f"{float(item.get('threshold', 0))*100:.2f}%")
                        kpi_card("Inference latency", f"{float(item.get('inference_latency_ms') or 0):.2f} ms")
                    else:
                        st.warning(f"Service unavailable: {item.get('reason', 'unknown')}")

            summary = comparison_result.get("comparison", {})
            if summary.get("both_available"):
                if summary.get("prediction_agreement"):
                    st.success("Both models returned the same class prediction.")
                else:
                    st.warning("The models disagree on the class prediction. Review both probabilities and thresholds.")
                st.metric(
                    "Absolute probability difference",
                    f"{summary.get('probability_difference_percentage_points', 0):.2f} percentage points",
                )
            else:
                st.info("A complete comparison requires both model services to be healthy and available.")
            st.caption(
                f"Comparison request ID: {comparison_result.get('request_id') or 'not supplied'} · "
                f"Total comparison time: {comparison_result.get('comparison_latency_ms', 0):.2f} ms"
            )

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
