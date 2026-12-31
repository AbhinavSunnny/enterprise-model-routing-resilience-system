from fastapi.testclient import TestClient

from app.main import app
from app.routing.router import routing_manager

client = TestClient(app)

VALID_PAYLOAD = {
    "type": "L",
    "air_temperature": 300.0,
    "process_temperature": 310.0,
    "rotational_speed": 1500.0,
    "torque": 40.0,
    "tool_wear": 10.0,
}


def test_compare_endpoint_forwards_same_validated_payload_and_request_id(monkeypatch):
    captured = {}

    def fake_compare(payload, request_id=None):
        captured["payload"] = payload
        captured["request_id"] = request_id
        return {
            "request_id": request_id,
            "services": {
                "primary": {"available": True, "model_name": "random_forest"},
                "fallback": {"available": True, "model_name": "xgboost"},
            },
            "comparison": {"both_available": True, "prediction_agreement": True},
        }

    monkeypatch.setattr(routing_manager, "compare", fake_compare)
    response = client.post("/routing/compare", json=VALID_PAYLOAD)

    assert response.status_code == 200
    assert captured["payload"] == VALID_PAYLOAD
    assert captured["request_id"]
    assert response.json()["comparison"]["both_available"] is True
