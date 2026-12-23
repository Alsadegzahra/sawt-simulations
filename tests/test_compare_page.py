"""The comparison page (D86): "no clear difference" with its lean, and a notice when draft
tests are included."""

import json

import pytest
from fastapi.testclient import TestClient

import config
import db
from web.app import app


def _setup(tmp_path, monkeypatch, status):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "web.db")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    conn = db.connect()
    sid = db.add_source(conn, "pasted_transcript", [{"speaker": "caller", "text": "hi"}], raw_text="hi")
    db.create_test(conn, "t", sid, {}, status, {}, created_by="test")
    # v1: 1 of 2 passed, v2: 2 of 2 -> different rates, overlapping intervals.
    for i, (agent, outcome) in enumerate([("v1", "pass"), ("v1", "behavioural failure"),
                                          ("v2", "pass"), ("v2", "pass")]):
        rid = f"run{i}"
        meta = {"run_id": rid, "db_test_id": 1, "test_id": "t", "test_version": 1,
                "agent": {"version": agent}, "trigger_mode": "exact"}
        db.add_run(conn, meta)
        db.add_result(conn, rid, {"evaluator": "evaluator v9", "outcome": outcome, "why": "w",
                                  "flags": [], "evidence": {"checks": []}})
    return TestClient(app).get("/compare?target=1").text


@pytest.mark.parametrize("status", ["draft", "ready"])
def test_compare_page_says_no_clear_difference_and_flags_drafts(tmp_path, monkeypatch, status):
    html = _setup(tmp_path, monkeypatch, status)
    assert "no clear difference (leans better)" in html
    assert ("Includes draft tests" in html) == (status == "draft")
