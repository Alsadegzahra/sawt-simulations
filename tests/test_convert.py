"""Conversion and storage without calling the LLM (a fake draft stands in for it)."""

import copy
import json
import sqlite3

import pytest

import convert
import db

TRIGGER = "Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567."
PASTED = f"""Agent: Hello, thank you for calling Najd Terrace. How can I help you today?
Caller: {TRIGGER}
Agent: Sarah, your table for four is booked for tomorrow at 8 p.m.
  Your booking reference is B2D8B180.
Caller: Great, thank you! Goodbye."""


def fake_draft() -> dict:
    q = lambda v, quote: {"value": v, "quote": quote}
    return {"goal": q("Get a table booked.", "table for 4 tomorrow at 8 PM"),
            "persona": q("Sara, brief and friendly.", "Hi, I'm Sara"),
            "facts": {k: q("x", "") for k in convert.FACT_KEYS}}


def ev(t, side, type_, **f):
    return {"t": t, "side": side, "type": type_, **f}


def make_run(tmp_path, events):
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    (tmp_path / "meta.json").write_text(json.dumps(
        {"run_id": "r1", "mock_today": "2027-01-06", "agent": {"version": "v1"}}))
    (tmp_path / "bookings.json").write_text(json.dumps(
        {"bookings": [{"booking_id": "OLD"}, {"booking_id": "NEW1"}]}))
    return tmp_path


def booking(t, phone="0551234567", name="Sarah"):
    return [ev(t, "agent", "tool_call", name="create_booking", call_id=f"b{t}",
               args={"name": name, "date": "2027-01-07", "time": "20:00", "people": 4, "phone": phone}),
            ev(t + 0.1, "agent", "tool_result", name="create_booking", call_id=f"b{t}",
               result={"booking_id": "NEW1"})]


V1_EVENTS = [ev(1, "agent", "said", text="Hello?"), ev(5, "digital_human", "said", text=TRIGGER),
             ev(6, "agent", "tool_call", name="check_availability", call_id="a", args={}),
             *booking(7, phone="055-123-567"), ev(9, "agent", "said", text="Booked, Sarah.")]
V2_EVENTS = [ev(1, "agent", "said", text="Hello?"), ev(5, "digital_human", "said", text=TRIGGER),
             ev(8, "agent", "said", text="Sarah, a table for four tomorrow at 8 p.m., phone "
                                         "055-123-4567. Is that right?"),
             ev(10, "digital_human", "said", text="Yes, that's all correct."), *booking(11)]


def test_parse_transcript_joins_continuation_lines():
    t = convert.parse_transcript(PASTED)
    assert [x["speaker"] for x in t] == ["agent", "caller", "agent", "caller"]
    assert t[2]["text"].endswith("Your booking reference is B2D8B180.")


def test_facts_come_from_the_caller_not_the_tool_call(tmp_path):
    transcript, evidence = convert.load_run(make_run(tmp_path, V1_EVENTS))
    f = convert.build_fields(transcript, evidence, fake_draft(), None)
    assert f["fact.name"]["value"] == {"value": "Sara", "accept": ["sara"]}
    assert f["fact.phone"]["value"]["digits"] == "0551234567"
    assert f["fact.date"]["value"] == {"value": "2027-01-07", "said": "tomorrow"}
    assert all(f[f"fact.{k}"]["label"] == "from_evidence" for k in convert.FACT_KEYS)
    flags = f["observed_tool_calls"]["value"]["agent_vs_caller"]
    assert any("different phone" in x for x in flags)
    assert any("spelling only" in x for x in flags)
    assert evidence["seed_bookings"] == [{"booking_id": "OLD"}]


def test_what_went_wrong_is_stated_by_code_for_runs(tmp_path):
    t1, e1 = convert.load_run(make_run(tmp_path, V1_EVENTS))
    f1 = convert.build_fields(t1, e1, fake_draft(), None)
    assert f1["what_went_wrong"]["value"].startswith("create_booking called with no agent turn")
    assert f1["what_went_wrong"]["label"] == "from_evidence"
    assert f1["what_went_wrong"]["ai_note"] is None  # drafted only after a policy is picked
    t2, e2 = convert.load_run(make_run(tmp_path, V2_EVENTS))
    f2 = convert.build_fields(t2, e2, fake_draft(), None)
    assert "no violation" in f2["what_went_wrong"]["value"]


def test_policy_is_not_inferred_and_has_no_quote():
    f = convert.build_fields(convert.parse_transcript(PASTED), None, fake_draft(), None)
    for k in ["policy", "expected_behaviour"]:
        assert f[k]["value"] is None and f[k]["label"] == "not_set" and "quote_status" not in f[k]
    assert f["mock_today"]["label"] == "default"  # reviewer must confirm (D41)
    assert f["what_went_wrong"]["label"] == "not_set"  # waits for the policy (D42)


def test_picking_a_policy_drafts_what_went_wrong_against_it(tmp_path):
    seen = {}

    def fake_judge(transcript, policy_text, today):
        seen["policy"] = policy_text
        return {"value": "Booked without reading back.", "quote": "your table for four is booked"}

    t = convert.parse_transcript(PASTED)
    f = convert.apply_policy(convert.build_fields(t, None, fake_draft(), None),
                             "confirm_before_booking", t, judge=fake_judge)
    assert "read back" in seen["policy"]
    assert f["policy"]["label"] == f["expected_behaviour"]["label"] == "from_policy"
    w = f["what_went_wrong"]
    assert (w["label"], w["quote_status"], w["against_policy"]) == (
        "ai_inferred", "supported", "confirm_before_booking")
    # For a saved run the code statement stays; the judgement becomes the note.
    t1, e1 = convert.load_run(make_run(tmp_path, V1_EVENTS))
    f1 = convert.apply_policy(convert.build_fields(t1, e1, fake_draft(), None),
                              "confirm_before_booking", t1, judge=fake_judge)
    assert f1["what_went_wrong"]["label"] == "from_evidence"
    assert f1["what_went_wrong"]["ai_note"]["value"] == "Booked without reading back."


def test_variants_keep_tomorrow_and_the_callers_spelling():
    f = convert.build_fields(convert.parse_transcript(PASTED), None, fake_draft(), [
        "Sara here, table for four tomorrow at 8 o'clock, number 0551234567.",  # uncertain: ok
        "Sara here, table for four on January 7th at 8 PM, number 0551234567.",  # no "tomorrow"
        "Sarah here, table for four tomorrow at 8 PM, number 0551234567.",       # spelling
        "Sara here, table for four tomorrow, number 0551234567.",                # lost time
    ])
    _, checks = convert.assess(f)
    ok = {v["id"]: (v["ok"], v["problems"]) for v in checks["variants"]}
    assert ok["var1"] == (True, [])
    assert ok["var2"] == (False, ["dropped the caller's 'tomorrow'"])
    assert ok["var3"][0] is False and "spelling" in ok["var3"][1][0]
    assert ok["var4"] == (False, ["lost time"])


def test_ready_needs_confirmation_policy_and_trigger_line():
    f = convert.build_fields(convert.parse_transcript(PASTED), None, fake_draft(), None)
    for name in convert.REQUIRED:
        if name not in ("policy", "expected_behaviour"):
            f[name]["label"] = "reviewer_confirmed"
    f["what_went_wrong"]["value"] = "Booked without reading back."
    assert convert.assess(f)[0] == "draft"  # no policy yet
    f["policy"] = {"value": {"id": "confirm_before_booking", "text": "..."}, "label": "from_policy"}
    f["expected_behaviour"] = {"value": "...", "label": "from_policy"}
    status, checks = convert.assess(f)
    assert status == "ready" and checks["expected_outcome"]["bookings_created"][0]["name"] == "Sara"
    broken = copy.deepcopy(f)
    broken["fact.phone"]["value"]["digits"] = "0559999999"
    assert convert.assess(broken)[0] == "draft"


def test_versions_are_append_only(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    src = db.add_source(conn, "pasted_transcript", [{"speaker": "caller", "text": "hi"}], raw_text="Caller: hi")
    run_src = db.add_source(conn, "saved_run", [], run_id="r1", evidence={"tool_calls": []})
    assert db.get_source(conn, run_src)["evidence"] == {"tool_calls": []}
    assert db.get_source(conn, src)["evidence"] is None
    tid = db.create_test(conn, "t", src, {"a": 1}, "draft", {}, "test")
    assert db.add_version(conn, tid, {"a": 2}, "draft", {}, "reviewer") == 2
    assert db.get_version(conn, tid, 1)["fields"] == {"a": 1}
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE test_versions SET status = 'ready' WHERE test_id = ?", (tid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM source_conversations")


def test_converter_v2_keeps_the_callers_final_values():
    from datetime import date
    import convert
    t = [{"speaker": "caller", "text": "Hi, I'm Noura, table for 4 tomorrow at 9 PM, 0557778899."},
         {"speaker": "agent", "text": "9 PM is full; 8 PM is free."},
         {"speaker": "caller", "text": "Actually, make it 6 people at 8 PM then."}]
    f = convert.caller_facts(t, date(2027, 1, 6))
    assert f["people"][0]["value"] == 6 and f["time"][0]["value"] == "20:00"
    assert f["name"][0]["value"] == "Noura"
    facts = {k: v[0] for k, v in f.items()}
    assert convert.facts_in_line(t[0]["text"], facts, date(2027, 1, 6)) == ["name", "date", "phone"]
