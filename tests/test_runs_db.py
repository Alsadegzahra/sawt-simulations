"""Runs and results in SQLite (D53) and the per-agent history with the flaky flag (D35)."""

import sqlite3

import pytest

import db
import history

FIELDS = {"x": {"value": 1, "label": "reviewer_confirmed"}}


def _meta(run_id, agent, version=1):
    return {"run_id": run_id, "db_test_id": 1, "test_version": version, "agent": {"version": agent},
            "trigger_mode": "exact", "trigger_variant_id": None, "end_reason": "end_call: booked"}


def _result(outcome):
    return {"evaluator": "policy_check v2", "outcome": outcome, "why": "w", "flags": [],
            "evidence": {"tool_call": None}}


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    sid = db.add_source(c, "pasted_transcript", [{"speaker": "caller", "text": "hi"}], raw_text="hi")
    db.create_test(c, "t", sid, FIELDS, "ready", {}, created_by="test")
    return c


def test_runs_and_results_are_linked_and_append_only(conn):
    db.add_run(conn, _meta("r1", "v1"))
    db.add_result(conn, "r1", _result("behavioural failure"))
    [r] = db.runs_for_test(conn, 1)
    assert (r["test_version"], r["agent_version"], r["outcome"], r["evaluator_version"]) == \
        (1, "v1", "behavioural failure", "policy_check v2")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE results SET outcome = 'pass'")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM runs")


def test_a_run_must_point_at_an_existing_test_version(conn):
    with pytest.raises(sqlite3.IntegrityError):
        db.add_run(conn, _meta("r9", "v1", version=7))


def test_history_per_agent_with_flaky_flag_and_older_versions(conn):
    db.add_version(conn, 1, FIELDS, "ready", {}, created_by="test")
    for i, (agent, out, ver) in enumerate([("v1", "pass", 1), ("v2", "pass", 2),
                                           ("v2", "behavioural failure", 2), ("v2", "pass", 2),
                                           ("v1", "behavioural failure", 2)]):
        db.add_run(conn, _meta(f"r{i}", agent, ver))
        db.add_result(conn, f"r{i}", _result(out))
    h = history.summarise(db.runs_for_test(conn, 1), latest_version=2)
    assert h["agents"]["v2"]["sequence"] == "pass, fail, pass" and h["agents"]["v2"]["flaky"]
    assert h["agents"]["v2"]["passed"] == 2 and h["agents"]["v2"]["counted"] == 3
    assert not h["agents"]["v1"]["flaky"]
    assert [r["run_id"] for r in h["older_runs"]] == ["r0"]
