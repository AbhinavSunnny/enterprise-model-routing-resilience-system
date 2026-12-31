"""Locust workload for Model Routing & Resilience /routing/predict endpoint."""
import os
from locust import HttpUser, between, task


class RoutingGatewayUser(HttpUser):
    wait_time = between(0.05, 0.25)

    @task
    def routed_prediction(self):
        payload = {
            "type": "L",
            "air_temperature": 300.0,
            "process_temperature": 310.0,
            "rotational_speed": 1500.0,
            "torque": 40.0,
            "tool_wear": 10.0,
        }
        with self.client.post(
            "/routing/predict",
            json=payload,
            name="POST /routing/predict",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"routing returned HTTP {response.status_code}")
            else:
                body = response.json()
                if "selected_service" not in body or "prediction" not in body:
                    response.failure("routing response is missing expected fields")
