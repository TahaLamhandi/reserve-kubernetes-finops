"""Transactional local recommendation and audit history."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


@contextmanager
def database():
    path = Path(os.environ.get("FINOPS_DB_PATH", ".local/finops.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS recommendations (id TEXT PRIMARY KEY, created_at TEXT, status TEXT, input TEXT, result TEXT, validation TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS events (sequence INTEGER PRIMARY KEY AUTOINCREMENT, recommendation_id TEXT, at TEXT, actor TEXT, action TEXT, details TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at TEXT, recommendation_id TEXT, report TEXT)")
        with db:
            yield db
    finally:
        db.close()


def event(db, identity, actor, action, details):
    db.execute("INSERT INTO events(recommendation_id, at, actor, action, details) VALUES (?, ?, ?, ?, ?)",
               (identity, datetime.now(timezone.utc).isoformat(), actor, action, json.dumps(details)))


def create(data, result, actor):
    identity = str(uuid4())
    status = "proposed" if result["approved_for_test"] else "blocked"
    with database() as db:
        db.execute("INSERT INTO recommendations VALUES (?, ?, ?, ?, ?, NULL)",
                   (identity, datetime.now(timezone.utc).isoformat(), status, data.model_dump_json(), json.dumps(result)))
        event(db, identity, actor, "created", {"status": status})
    return identity


def decode(row):
    result = dict(row)
    for key in ("input", "result", "validation"):
        result[key] = json.loads(result[key]) if result[key] else None
    return result


def get(identity):
    with database() as db:
        row = db.execute("SELECT * FROM recommendations WHERE id=?", (identity,)).fetchone()
        return decode(row) if row else None


def listing():
    with database() as db:
        return [decode(row) for row in db.execute("SELECT * FROM recommendations ORDER BY created_at DESC LIMIT 100")]


def transition(identity, expected, status, actor, details, validation=None):
    with database() as db:
        # Conditional update prevents concurrent review from overwriting another reviewer.
        cursor = db.execute("UPDATE recommendations SET status=?, validation=COALESCE(?, validation) WHERE id=? AND status=?",
                            (status, json.dumps(validation) if validation else None, identity, expected))
        if cursor.rowcount != 1:
            raise ValueError("Recommendation state changed; refresh before retrying")
        event(db, identity, actor, status, details)


def events(identity):
    with database() as db:
        return [dict(row) for row in db.execute("SELECT sequence, at, actor, action, details FROM events WHERE recommendation_id=? ORDER BY sequence", (identity,))]


def save_run(identity, report, actor):
    run_id = str(uuid4())
    with database() as db:
        db.execute("INSERT INTO runs VALUES (?, ?, ?, ?)", (run_id, datetime.now(timezone.utc).isoformat(), identity, json.dumps(report)))
        event(db, identity, actor, "deployment_verified", {"run_id": run_id, "delivery": report.get("delivery")})
    return run_id


def runs():
    with database() as db:
        return [{**dict(row), "report": json.loads(row["report"])} for row in db.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT 10")]
