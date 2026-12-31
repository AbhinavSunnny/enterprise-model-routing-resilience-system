import pytest
from app.routing.idempotency import IdempotencyConflict, IdempotencyStore


def test_completed_request_is_replayed_without_new_reservation(tmp_path):
    store = IdempotencyStore(str(tmp_path / "routing.db"))
    payload = {"type": "L", "torque": 40.0}
    assert store.reserve("key-1", payload, "request-1")["action"] == "reserved"
    response = {"prediction": 0, "selected_service": "primary"}
    store.complete("key-1", response)
    replay = store.reserve("key-1", payload, "request-2")
    assert replay == {"action": "replay", "response": response}


def test_same_key_with_different_payload_is_rejected(tmp_path):
    store = IdempotencyStore(str(tmp_path / "routing.db"))
    store.reserve("key-2", {"torque": 40.0})
    with pytest.raises(IdempotencyConflict):
        store.reserve("key-2", {"torque": 41.0})


def test_in_progress_request_is_not_executed_twice(tmp_path):
    store = IdempotencyStore(str(tmp_path / "routing.db"), stale_after_seconds=120)
    payload = {"type": "M"}
    assert store.reserve("key-3", payload)["action"] == "reserved"
    assert store.reserve("key-3", payload)["action"] == "in_progress"


def test_failed_request_can_be_retried_with_same_key(tmp_path):
    store = IdempotencyStore(str(tmp_path / "routing.db"))
    payload = {"type": "H"}
    store.reserve("key-4", payload)
    store.fail("key-4")
    assert store.reserve("key-4", payload)["action"] == "reserved"
