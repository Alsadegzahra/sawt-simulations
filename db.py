"""SQLite storage for source conversations and versioned tests (schema in schema.sql).

Editing a test never changes a row: it adds a new version (DECISIONS.md D33).
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import config


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((config.ROOT / "schema.sql").read_text())
    return conn


def add_source(conn, kind: str, transcript: list[dict], *, run_id=None, raw_text=None,
               evidence=None) -> int:
    cur = conn.execute(
        "INSERT INTO source_conversations (kind, run_id, raw_text, transcript_json, "
        "evidence_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (kind, run_id, raw_text, json.dumps(transcript, ensure_ascii=False),
         json.dumps(evidence, ensure_ascii=False) if evidence is not None else None, _now()),
    )
    conn.commit()
    return cur.lastrowid


def create_test(conn, slug: str, source_id: int, fields: dict, status: str, checks: dict,
                created_by: str, note: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO tests (slug, source_conversation_id, created_at) VALUES (?, ?, ?)",
        (slug, source_id, _now()),
    )
    test_id = cur.lastrowid
    _insert_version(conn, test_id, 1, fields, status, checks, created_by, note)
    return test_id


def add_version(conn, test_id: int, fields: dict, status: str, checks: dict,
                created_by: str, note: str | None = None) -> int:
    latest = latest_version(conn, test_id)
    version = latest["version"] + 1
    _insert_version(conn, test_id, version, fields, status, checks, created_by, note)
    return version


def _insert_version(conn, test_id, version, fields, status, checks, created_by, note) -> None:
    conn.execute(
        "INSERT INTO test_versions (test_id, version, status, fields_json, checks_json, "
        "created_at, created_by, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (test_id, version, status, json.dumps(fields, ensure_ascii=False),
         json.dumps(checks, ensure_ascii=False), _now(), created_by, note),
    )
    conn.commit()


def _version_row(row) -> dict:
    d = dict(row)
    d["fields"] = json.loads(d.pop("fields_json"))
    d["checks"] = json.loads(d.pop("checks_json"))
    return d


def latest_version(conn, test_id: int) -> dict:
    row = conn.execute(
        "SELECT * FROM test_versions WHERE test_id = ? ORDER BY version DESC LIMIT 1", (test_id,)
    ).fetchone()
    if row is None:
        raise KeyError(f"no test with id {test_id}")
    return _version_row(row)


def get_version(conn, test_id: int, version: int) -> dict:
    row = conn.execute(
        "SELECT * FROM test_versions WHERE test_id = ? AND version = ?", (test_id, version)
    ).fetchone()
    if row is None:
        raise KeyError(f"test {test_id} has no version {version}")
    return _version_row(row)


def list_versions(conn, test_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT version, status, created_at, created_by, note FROM test_versions "
        "WHERE test_id = ? ORDER BY version", (test_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_test(conn, test_id: int) -> dict:
    return dict(conn.execute("SELECT * FROM tests WHERE id = ?", (test_id,)).fetchone())


def get_source(conn, source_id: int) -> dict:
    d = dict(conn.execute("SELECT * FROM source_conversations WHERE id = ?",
                          (source_id,)).fetchone())
    d["transcript"] = json.loads(d.pop("transcript_json"))
    raw_evidence = d.pop("evidence_json")
    d["evidence"] = json.loads(raw_evidence) if raw_evidence else None
    return d
