from fastapi.testclient import TestClient

from app.routing import model_service_app


class FakeModel:
    def predict_proba(self, features):
        assert len(features) == 1
        return [[0.8, 0.2]]


def test_independent_model_service_health_and_prediction(monkeypatch):
    monkeypatch.setattr(
        model_service_app,
        "_load_runtime",
        lambda: (FakeModel(), 0.5),
    )
    payload = {
        "type": "L",
        "air_temperature": 300.0,
        "process_temperature": 310.0,
        "rotational_speed": 1500.0,
        "torque": 40.0,
        "tool_wear": 10.0,
    }

    with TestClient(model_service_app.app) as client:
        health = client.get("/internal/health")
        assert health.status_code == 200
        assert health.json()["model_loaded"] is True
        assert health.json()["max_concurrency"] >= 1

        response = client.post("/internal/predict", json=payload)
        assert response.status_code == 200
        body = response.json()
        assert body["prediction"] == 0
        assert body["prediction_label"] == "Normal"
        assert body["model_name"] == model_service_app.settings.ROUTING_MODEL_NAME
        assert body["threshold"] == 0.5
