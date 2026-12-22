"""Website pages (D46, D48) on a temporary database."""

import pytest
from fastapi.testclient import TestClient

import config
import db
import example
from web.app import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "web.db")
    return TestClient(app)


def test_empty_tests_page_offers_new_test_and_the_example(client):
    html = client.get("/").text
    assert "No tests yet. Turn a failed call into a test" in html
    assert "Load the example" in html and "New test from a conversation" in html


@pytest.mark.skipif(not example.EXAMPLE_RUN.exists(), reason="needs the example run in runs/")
def test_example_loads_ready_and_shows_review_and_run(client):
    r = client.post("/example", follow_redirects=False)
    assert r.status_code == 303
    page = client.get(r.headers["location"]).text
    assert "All checks pass." in page and "reviewer_confirmed" in page
    assert "What does this mean?" in page  # the "?" help next to field labels
    assert "Start" in client.get("/tests/1/run").text


@pytest.mark.skipif(not example.EXAMPLE_RUN.exists(), reason="needs the example run in runs/")
def test_mark_ready_is_disabled_while_checks_are_left(client):
    client.post("/example")
    client.post("/tests/1/edit", data={"field": "fact.phone", "value_json": '{"value": "12"}'})
    page = client.get("/tests/1").text
    assert "trigger line check fails on: phone" in page
    assert '<button disabled>Mark ready</button>' in page.replace("\n", "").replace("  ", "")
    assert client.post("/tests/1/ready", follow_redirects=False).headers["location"].startswith(
        "/tests/1?error=")
    assert db.latest_version(db.connect(), 1)["status"] == "draft"


def test_outcome_help_texts_exist():
    from web.app import HELP
    for o in ("pass", "behavioural failure", "execution failure", "inconclusive"):
        assert HELP[o]


def test_tests_page_shows_history_and_flaky_only_for_mixed_results(client):
    conn = db.connect()
    sid = db.add_source(conn, "pasted_transcript", [{"speaker": "caller", "text": "hi"}], raw_text="hi")
    db.create_test(conn, "mixed", sid, {}, "ready", {}, created_by="test")
    for i, (agent, out) in enumerate([("v1", "behavioural failure"), ("v1", "behavioural failure"),
                                      ("v2", "pass"), ("v2", "behavioural failure"), ("v2", "pass")]):
        db.add_run(conn, {"run_id": f"r{i}", "db_test_id": 1, "test_version": 1,
                          "agent": {"version": agent}, "trigger_mode": "exact"})
        db.add_result(conn, f"r{i}", {"evaluator": "policy_check v2", "outcome": out, "why": "w",
                                      "flags": [], "evidence": {}})
    html = client.get("/").text
    assert "fail, fail: 0 of 2 passed" in html
    assert "pass, fail, pass: 2 of 3 passed" in html
    assert html.count("flaky: mixed results") == 1
