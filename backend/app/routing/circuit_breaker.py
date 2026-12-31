"""Thread-safe circuit breaker with a single half-open probe."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class CircuitSnapshot:
    state: str
    consecutive_failures: int
    recovery_in_seconds: float


class CircuitBreaker:
    """Closed -> open after repeated failures -> half-open after cooldown.

    In half-open state, only one concurrent caller is allowed through. A
    successful model request closes the circuit; a failure reopens it.
    """

    def __init__(
        self,
        failure_threshold: int = 2,
        recovery_timeout_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if recovery_timeout_seconds <= 0:
            raise ValueError("recovery_timeout_seconds must be > 0")
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._state = "closed"
        self._failures = 0
        self._opened_at = 0.0
        self._half_open_in_flight = False

    def allow_request(self) -> bool:
        """Return whether one request may be attempted now."""
        with self._lock:
            if self._state == "closed":
                return True
            if self._state == "open":
                if self._clock() - self._opened_at < self.recovery_timeout_seconds:
                    return False
                self._state = "half_open"
                self._half_open_in_flight = True
                return True
            if self._state == "half_open" and not self._half_open_in_flight:
                self._half_open_in_flight = True
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._state = "closed"
            self._failures = 0
            self._half_open_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._state == "half_open" or self._failures >= self.failure_threshold:
                self._state = "open"
                self._opened_at = self._clock()
                self._half_open_in_flight = False

    def release_probe(self) -> None:
        """Release a half-open permit when no model request was performed."""
        with self._lock:
            if self._state == "half_open":
                self._half_open_in_flight = False

    def snapshot(self) -> CircuitSnapshot:
        with self._lock:
            recovery = 0.0
            if self._state == "open":
                recovery = max(
                    0.0,
                    self.recovery_timeout_seconds - (self._clock() - self._opened_at),
                )
            return CircuitSnapshot(
                state=self._state,
                consecutive_failures=self._failures,
                recovery_in_seconds=round(recovery, 3),
            )
