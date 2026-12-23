"""SQLite storage: source conversations, versioned tests, runs and results (schema.sql).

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


# --- Runs and results (D35, D53) ---------------------------------------------------

def add_run(conn, meta: dict) -> None:
    """One row per finished run, from its meta.json. The test version must exist."""
    conn.execute(
        "INSERT INTO runs (run_id, test_id, test_version, agent_version, trigger_mode, "
        "variant_id, settings_json, end_reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (meta["run_id"], meta["db_test_id"], meta["test_version"], meta["agent"]["version"],
         meta["trigger_mode"], meta.get("trigger_variant_id"),
         json.dumps(meta, ensure_ascii=False), meta.get("end_reason"), _now()),
    )
    conn.commit()


def add_result(conn, run_id: str, result: dict) -> None:
    conn.execute(
        "INSERT INTO results (run_id, evaluator_version, outcome, why, flags_json, "
        "evidence_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, result["evaluator"], result["outcome"], result["why"],
         json.dumps(result["flags"], ensure_ascii=False),
         json.dumps(result["evidence"], ensure_ascii=False), _now()),
    )
    conn.commit()


def has_run(conn, run_id: str) -> bool:
    return conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone() is not None


def runs_for_test(conn, test_id: int) -> list[dict]:
    """Every run of a test, oldest first, each with its latest result (or None)."""
    rows = conn.execute(
        "SELECT r.run_id, r.test_version, r.agent_version, r.trigger_mode, r.variant_id, "
        "r.end_reason, r.created_at, res.outcome, res.why, res.evaluator_version, "
        "res.flags_json FROM runs r LEFT JOIN results res ON res.id = ("
        "  SELECT id FROM results WHERE run_id = r.run_id ORDER BY id DESC LIMIT 1) "
        "WHERE r.test_id = ? ORDER BY r.id", (test_id,)).fetchall()
    out = []
    for row in rows:
        d = dict(row)
        d["flags"] = json.loads(d.pop("flags_json") or "[]")
        out.append(d)
    return out


def list_tests(conn) -> list[dict]:
    rows = conn.execute("SELECT t.*, s.kind AS source_kind, s.run_id AS source_run_id "
                        "FROM tests t JOIN source_conversations s "
                        "ON s.id = t.source_conversation_id ORDER BY t.id").fetchall()
    return [dict(r) for r in rows]


# --- Reviewer verdicts (D85) -------------------------------------------------------

OUTCOMES = ("pass", "behavioural failure", "execution failure", "inconclusive")


def add_review(conn, run_id: str, evaluator_version: str, evaluator_outcome: str,
               choice: str, reason: str, reviewer: str) -> None:
    """choice: "agree", or the outcome the reviewer overrides to. reason: one line."""
    reason = " ".join((reason or "").split())
    reviewer = " ".join((reviewer or "").split())
    if not reason or not reviewer:
        raise ValueError("a reason and the reviewer's name are both required")
    if choice == "agree":
        verdict, outcome = "agree", evaluator_outcome
    elif choice in OUTCOMES and choice != evaluator_outcome:
        verdict, outcome = "override", choice
    else:
        raise ValueError(f"choose 'agree' or an outcome other than {evaluator_outcome!r}")
    conn.execute(
        "INSERT INTO reviews (run_id, evaluator_version, evaluator_outcome, verdict, outcome, "
        "reason, reviewer, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, evaluator_version, evaluator_outcome, verdict, outcome, reason, reviewer, _now()))
    conn.commit()


def reviews_for_run(conn, run_id: str) -> list[dict]:
    """Every review of a run, oldest first."""
    return [dict(r) for r in conn.execute(
        "SELECT * FROM reviews WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()]


def latest_reviews(conn) -> dict[tuple[str, str], dict]:
    """The newest review of each (run, evaluator version)."""
    out = {}
    for r in conn.execute("SELECT * FROM reviews ORDER BY id").fetchall():
        out[(r["run_id"], r["evaluator_version"])] = dict(r)
    return out
