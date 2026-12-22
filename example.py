""""Load the example" (D48): put the main test into the database as a ready test.

What it does: stores the v1 no-confirmation run (runs/2026-12-22T11-05-20_..._v1) as the
source conversation, and the hand-written, already reviewed main test
(tests/no_confirm_before_booking.json) as test version 1. Every field is labelled
reviewer_confirmed (policy fields: from_policy), because the user wrote and reviewed that
file. It is stored as "ready" so it can be run straight away (assumed, D54).

    uv run python example.py
"""

import json
from datetime import date

import config
import convert
import db

EXAMPLE_RUN = config.RUNS_DIR / "2026-12-22T11-05-20_no_confirm_before_booking_v1"
MAIN_TEST = config.ROOT / "tests" / "no_confirm_before_booking.json"
SLUG = "no_confirm_before_booking"
SOURCE = "hand-written main test (tests/no_confirm_before_booking.json), reviewed by the user"


def existing(conn) -> int | None:
    row = conn.execute("SELECT id FROM tests WHERE slug = ? ORDER BY id LIMIT 1", (SLUG,)).fetchone()
    return row["id"] if row else None


def load_example(conn) -> int:
    if (test_id := existing(conn)) is not None:
        return test_id
    t = json.loads(MAIN_TEST.read_text())
    transcript, evidence = convert.load_run(EXAMPLE_RUN)
    source_id = db.add_source(conn, "saved_run", transcript, run_id=evidence["run_id"],
                              evidence=evidence)
    ok = convert.REVIEWER_CONFIRMED
    f = {"trigger": convert._field(t["trigger"], ok, SOURCE)}
    for k, spec in t["facts"].items():
        f[f"fact.{k}"] = convert._field(spec, ok, SOURCE)
    f["goal"] = convert._field(t["goal"], ok, SOURCE)
    f["persona"] = convert._field(t["persona"], ok, SOURCE)
    today = date.fromisoformat(t["starting_data"]["mock_today"])
    ev = convert.evidence_statement(evidence, t["facts"], today)
    f["what_went_wrong"] = convert._field(ev["statement"], ok,
                                          f"stated by code from run {evidence['run_id']}")
    f["observed_tool_calls"] = convert._field(
        {k: v for k, v in ev.items() if k != "statement"}, ok,
        f"tool calls and spoken lines in run {evidence['run_id']} events.jsonl")
    pol = config.POLICIES[t["policy_id"]]
    f["policy"] = convert._field({"id": t["policy_id"], "text": pol["policy"]},
                                 convert.FROM_POLICY, "picked by the user")
    f["expected_behaviour"] = convert._field(pol["expected_behaviour"], convert.FROM_POLICY,
                                             f"policy {t['policy_id']}")
    f["mock_today"] = convert._field(t["starting_data"]["mock_today"], ok, SOURCE)
    f["seed_bookings"] = convert._field(t["starting_data"]["seed_bookings"], ok, SOURCE)
    f["stop_rule"] = convert._field(t["stop_rule"], ok, SOURCE)
    checks_pass, checks = convert.assess(f)
    checks["can_mark_ready"] = checks_pass == "ready"
    status = "ready" if checks_pass == "ready" else "draft"
    return db.create_test(conn, SLUG, source_id, f, status, checks, created_by="example loader",
                          note=f"imported {MAIN_TEST.name} (main test file version {t['version']})")


if __name__ == "__main__":
    conn = db.connect()
    test_id = load_example(conn)
    v = db.latest_version(conn, test_id)
    print(f"test {test_id} ({SLUG}) v{v['version']}: {v['status']}")
