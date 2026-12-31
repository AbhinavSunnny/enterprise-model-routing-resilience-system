"""Append-only SQLite audit ledger for routing decisions and diagnostics."""
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    model_name TEXT,
    detail TEXT,
    request_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_events_timestamp ON audit_events(timestamp DESC);
CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update
BEFORE UPDATE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete
BEFORE DELETE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;
"""


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


class AuditStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._connection = None

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._connection is None:
            self._connection = sqlite3.connect(
                str(self.path), check_same_thread=False, isolation_level=None,
                timeout=15,
            )
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._connection.executescript(_SCHEMA)
        return self._connection

    def record_event(self, event_type, model_name=None, detail=None, request_id=None):
        with self._lock:
            connection = self._connect()
            connection.execute(
                "INSERT INTO audit_events(timestamp,event_type,model_name,detail,request_id) "
                "VALUES(?,?,?,?,?)",
                (
                    _now_iso(), event_type, model_name,
                    json.dumps(detail, sort_keys=True, default=str) if detail is not None else None,
                    request_id,
                ),
            )

    def list_events(self, limit=100):
        bounded_limit = max(1, min(int(limit), 1000))
        with self._lock:
            connection = self._connect()
            rows = connection.execute(
                "SELECT id,timestamp,event_type,model_name,detail,request_id "
                "FROM audit_events ORDER BY id DESC LIMIT ?",
                (bounded_limit,),
            ).fetchall()
        return [
            {
                "id": row[0],
                "timestamp": row[1],
                "event_type": row[2],
                "model_name": row[3],
                "detail": json.loads(row[4]) if row[4] else None,
                "request_id": row[5],
            }
            for row in rows
        ]

    def close(self):
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None


audit_store = AuditStore(settings.ROUTING_AUDIT_DB_PATH)
