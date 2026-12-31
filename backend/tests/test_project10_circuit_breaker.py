from app.routing.circuit_breaker import CircuitBreaker


def test_circuit_breaker_opens_after_threshold_and_recovers():
    now = [100.0]
    breaker = CircuitBreaker(
        failure_threshold=2,
        recovery_timeout_seconds=10,
        clock=lambda: now[0],
    )
    assert breaker.allow_request() is True
    breaker.record_failure()
    assert breaker.snapshot().state == "closed"
    breaker.record_failure()
    assert breaker.snapshot().state == "open"
    assert breaker.allow_request() is False

    now[0] += 10.1
    assert breaker.allow_request() is True
    assert breaker.snapshot().state == "half_open"
    assert breaker.allow_request() is False  # only one probe in flight

    breaker.record_success()
    assert breaker.snapshot().state == "closed"
    assert breaker.snapshot().consecutive_failures == 0


def test_half_open_failure_reopens_circuit():
    now = [0.0]
    breaker = CircuitBreaker(1, 5, clock=lambda: now[0])
    assert breaker.allow_request()
    breaker.record_failure()
    now[0] = 5.1
    assert breaker.allow_request()
    breaker.record_failure()
    assert breaker.snapshot().state == "open"


def test_half_open_probe_can_be_released_when_no_inference_was_sent():
    now = [0.0]
    breaker = CircuitBreaker(1, 5, clock=lambda: now[0])
    assert breaker.allow_request()
    breaker.record_failure()
    now[0] = 5.1
    assert breaker.allow_request()
    assert breaker.snapshot().state == "half_open"
    breaker.release_probe()
    assert breaker.snapshot().state == "half_open"
    assert breaker.allow_request() is True
