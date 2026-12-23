"""Reviewer verdicts (D85): agree or override with a one-line reason, append-only, shown on the
result page and counted on /quality. The evaluator's result is never changed."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import config
import db
from web.app import app

CHECKS = [{"id": "read_back.1", "label": "Read-back", "verdict": "fail", "reason": "never read back",
           "decided_by": "code", "why_unsure": None, "evidence": {}}]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "web.db")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    conn = db.connect()
    sid = db.add_source(conn, "pasted_transcript", [{"speaker": "caller", "text": "hi"}], raw_text="hi")
    db.create_test(conn, "t", sid, {}, "ready", {}, created_by="test")
    for i, (agent, outcome) in enumerate([("v1", "behavioural failure"), ("v2", "pass")]):
        rid = f"run{i}"
        d = config.RUNS_DIR / rid
        d.mkdir(parents=True)
        meta = {"run_id": rid, "db_test_id": 1, "test_id": "t", "test_version": 1,
                "agent": {"version": agent}, "trigger_mode": "exact"}
        (d / "meta.json").write_text(json.dumps(meta))
        (d / "events.jsonl").write_text("")
        db.add_run(conn, meta)
        db.add_result(conn, rid, {"evaluator": "evaluator v9", "outcome": outcome, "why": "w",
                                  "flags": [], "evidence": {"checks": CHECKS}})
    return conn, TestClient(app)


def test_agree_and_override_are_stored_beside_the_result(env):
    conn, _ = env
    db.add_review(conn, "run0", "evaluator v9", "behavioural failure", "agree", "clear", "Zahra")
    db.add_review(conn, "run0", "evaluator v9", "behavioural failure", "inconclusive",
                  "the trigger was\nnever heard", "Zahra")
    rows = db.reviews_for_run(conn, "run0")
    assert [r["verdict"] for r in rows] == ["agree", "override"]
    assert rows[1]["outcome"] == "inconclusive" and rows[1]["reason"] == "the trigger was never heard"
    assert rows[1]["reviewer"] == "Zahra" and rows[1]["created_at"]
    result = conn.execute("SELECT outcome FROM results WHERE run_id = 'run0'").fetchone()
    assert result["outcome"] == "behavioural failure"  # the evaluator's result is unchanged


def test_a_reason_and_a_name_are_required_and_override_must_differ(env):
    conn, _ = env
    for choice, reason, who in [("agree", "  ", "Zahra"), ("agree", "ok", ""),
                                ("behavioural failure", "same as evaluator", "Zahra"),
                                ("made up", "x", "Zahra")]:
        with pytest.raises(ValueError):
            db.add_review(conn, "run0", "evaluator v9", "behavioural failure", choice, reason, who)
    assert db.reviews_for_run(conn, "run0") == []


def test_reviews_are_append_only(env):
    conn, _ = env
    db.add_review(conn, "run0", "evaluator v9", "behavioural failure", "agree", "clear", "Zahra")
    for sql in ("UPDATE reviews SET outcome = 'pass'", "DELETE FROM reviews"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql)


def test_result_page_form_saves_and_shows_the_verdict(env):
    _, client = env
    page = client.get("/runs/run0").text
    assert "Not reviewed yet" in page and "Override to pass" in page
    assert "Override to behavioural failure" not in page  # can't override to the same outcome
    r = client.post("/runs/run0/review", data={"choice": "pass", "reason": "the yes was clear",
                                                "reviewer": "Zahra"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/runs/run0").text
    assert "Overridden to <strong>pass</strong>" in page and "the yes was clear" in page
    assert "Zahra" in page


def test_result_page_rejects_a_verdict_without_a_reason(env):
    _, client = env
    r = client.post("/runs/run0/review", data={"choice": "agree", "reason": "", "reviewer": "Z"},
                    follow_redirects=False)
    assert "error=" in r.headers["location"]
    assert db.reviews_for_run(db.connect(), "run0") == []


def test_quality_card_counts_overridden_reviewed_results(env):
    conn, client = env
    db.add_review(conn, "run0", "evaluator v9", "behavioural failure", "inconclusive", "r", "Z")
    db.add_review(conn, "run1", "evaluator v9", "pass", "agree", "r", "Z")
    import dashboards
    b = dashboards.Board(conn, {})
    q = dashboards.quality(b, None)
    assert (q["cards"]["v1"]["overridden"].x, q["cards"]["v1"]["overridden"].n) == (1, 1)
    assert (q["cards"]["v2"]["overridden"].x, q["cards"]["v2"]["overridden"].n) == (0, 1)
    assert "Reviewed results overridden" in client.get("/quality").text


def test_a_review_of_an_older_evaluator_result_does_not_count_for_the_newer_one(env):
    conn, _ = env
    db.add_review(conn, "run0", "evaluator v8", "behavioural failure", "inconclusive", "r", "Z")
    import dashboards
    q = dashboards.quality(dashboards.Board(conn, {}), None)
    assert q["cards"]["v1"]["overridden"].n == 0
