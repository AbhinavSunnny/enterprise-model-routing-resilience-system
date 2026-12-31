"""SQLite-backed Idempotency-Key store for routed inference requests."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class IdempotencyConflict(ValueError):
    """The same idempotency key was reused with a different request body."""


class IdempotencyStore:
    def __init__(self, path: str, stale_after_seconds: float = 120.0, clock=time.time):
        self.path = Path(path)
        self.stale_after_seconds = float(stale_after_seconds)
        self.clock = clock
        self._lock = threading.Lock()

    @staticmethod
    def payload_hash(payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS routing_idempotency (
                idempotency_key TEXT PRIMARY KEY,
                payload_sha256 TEXT NOT NULL,
                status TEXT NOT NULL,
                response_json TEXT,
                request_id TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)
        return connection

    def reserve(self, key: str, payload: dict[str, Any], request_id: str | None = None):
        if not key or len(key) > 128:
            raise ValueError("Idempotency-Key must contain 1 to 128 characters")
        digest = self.payload_hash(payload)
        now = self.clock()
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT payload_sha256, status, response_json, updated_at "
                    "FROM routing_idempotency WHERE idempotency_key = ?",
                    (key,),
                ).fetchone()
                if row is None:
                    connection.execute(
                        "INSERT INTO routing_idempotency "
                        "(idempotency_key, payload_sha256, status, request_id, created_at, updated_at) "
                        "VALUES (?, ?, 'in_progress', ?, ?, ?)",
                        (key, digest, request_id, now, now),
                    )
                    connection.execute("COMMIT")
                    return {"action": "reserved"}

                stored_hash, status, response_json, updated_at = row
                if stored_hash != digest:
                    connection.execute("ROLLBACK")
                    raise IdempotencyConflict(
                        "This Idempotency-Key was already used with a different request body"
                    )
                if status == "completed" and response_json:
                    connection.execute("COMMIT")
                    return {"action": "replay", "response": json.loads(response_json)}
                if status == "in_progress" and now - float(updated_at) < self.stale_after_seconds:
                    connection.execute("COMMIT")
                    return {"action": "in_progress"}

                # Failed or stale in-progress requests can be retried. The stale
                # lease exceeds the bounded gateway timeout/retry window.
                connection.execute(
                    "UPDATE routing_idempotency SET status='in_progress', response_json=NULL, "
                    "request_id=?, updated_at=? WHERE idempotency_key=?",
                    (request_id, now, key),
                )
                connection.execute("COMMIT")
                return {"action": "reserved"}
            except Exception:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
            finally:
                connection.close()

    def complete(self, key: str, response: dict[str, Any]):
        now = self.clock()
        encoded = json.dumps(response, separators=(",", ":"), allow_nan=False)
        with self._lock:
            connection = self._connect()
            try:
                connection.execute(
                    "UPDATE routing_idempotency SET status='completed', response_json=?, updated_at=? "
                    "WHERE idempotency_key=? AND status='in_progress'",
                    (encoded, now, key),
                )
            finally:
                connection.close()

    def fail(self, key: str):
        with self._lock:
            connection = self._connect()
            try:
                connection.execute(
                    "UPDATE routing_idempotency SET status='failed', updated_at=? "
                    "WHERE idempotency_key=? AND status='in_progress'",
                    (self.clock(), key),
                )
            finally:
                connection.close()
