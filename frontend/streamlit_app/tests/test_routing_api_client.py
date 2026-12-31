from unittest.mock import patch

from api_client import routing_compare, routing_events, routing_predict, routing_status


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"status": "healthy"}


def test_routing_helpers_use_expected_paths():
    with patch("api_client.requests.request", return_value=FakeResponse()) as request:
        assert routing_status() == {"status": "healthy"}
        assert routing_events(10) == {"status": "healthy"}
        assert routing_predict({"type": "L"}) == {"status": "healthy"}
        assert routing_compare({"type": "L"}) == {"status": "healthy"}
    paths = [call.args[1] for call in request.call_args_list]
    assert paths == [
        "http://localhost:8011/routing/status",
        "http://localhost:8011/routing/events?limit=10",
        "http://localhost:8011/routing/predict",
        "http://localhost:8011/routing/compare",
    ]
