"""The dashboards (D70, D74) on a temporary database: numbers, their drill-down, filters."""

import pytest
from fastapi.testclient import TestClient

import config
import dashboards as D
import db
from web.app import app


def chk(cid, verdict, why_unsure=None, reason="r", decided_by="code"):
    return {"id": cid, "label": cid, "verdict": verdict, "reason": reason,
            "decided_by": decided_by, "why_unsure": why_unsure, "evidence": {}}


GOOD = [chk("run_health", "pass"), chk("trigger", "pass"), chk("on_script", "pass"),
        chk("read_back.1", "pass"), chk("clear_yes.1", "pass", decided_by="code + ai_judge"),
        chk("booking_matches", "pass"), chk("goal_met", "pass")]
BAD = [chk("run_health", "pass"), chk("trigger", "pass"), chk("on_script", "pass"),
       chk("read_back.1", "fail"), chk("clear_yes.1", "fail"),
       chk("booking_matches", "fail", reason="name: booked 'Sarah', caller asked 'Sara'"),
       chk("goal_met", "pass")]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    conn = db.connect()
    sid = db.add_source(conn, "pasted_transcript", [{"speaker": "caller", "text": "hi"}], raw_text="hi")
    db.create_test(conn, "main", sid, {}, "ready", {}, created_by="test")
    for i, (agent, out, checks, flags) in enumerate(
            [("v1", "behavioural failure", BAD, ["STT mismatch: name: said 'Sara', heard 'Sarah'"]),
             ("v1", "behavioural failure", BAD, []),
             ("v2", "pass", GOOD, []), ("v2", "pass", GOOD, [])]):
        db.add_run(conn, {"run_id": f"r{i}", "db_test_id": 1, "test_version": 1,
                          "agent": {"version": agent}, "trigger_mode": "exact"})
        db.add_result(conn, f"r{i}", {"evaluator": "evaluator v7", "outcome": out, "why": "w",
                                      "flags": flags, "evidence": {"checks": checks}})
    return TestClient(app)


def test_quality_numbers_and_their_runs(client):
    b = D.board({})
    q = D.quality(b, 1)
    assert (q["cards"]["v1"]["policy"].x, q["cards"]["v1"]["policy"].n) == (0, 2)
    assert (q["cards"]["v2"]["policy"].x, q["cards"]["v2"]["policy"].n) == (2, 2)
    assert q["facts"]["v1"]["name"].x == 0 and q["facts"]["v1"]["people"].x == 2
    assert [r["run_id"] for r in D.runs_for(D.board({}), "fails:read_back:v1")] == ["r0", "r1"]


def test_filters_narrow_every_number(client):
    b = D.board({"agent": "v2"})
    assert [r["run_id"] for r in b.runs] == ["r2", "r3"]
    assert D.health(b)["cards"]["stt"].n == 2


def test_health_counts_stt_mismatches_by_field(client):
    h = D.health(D.board({}))
    assert h["cards"]["stt"].x == 1 and h["stt"][0]["field"] == "name"


def test_pages_render_and_numbers_link_to_runs(client):
    for url in ("/quality", "/health", "/quality?agent=v1", "/health?outcome=pass"):
        assert client.get(url).status_code == 200
    page = client.get("/quality").text
    assert "/numbers/fails%3Aread_back%3Av1" in page
    listed = client.get("/numbers/fails:read_back:v1").text
    assert "/runs/r0#check-read_back.1" in listed and "r2" not in listed


def test_percentiles():
    assert D.pct([1.0, 2.0, 3.0, 4.0], 50) == 2.5 and D.pct([], 50) is None
