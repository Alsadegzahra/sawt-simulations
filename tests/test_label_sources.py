"""Benchmark labeller rules (D45) on single lines and tool arguments."""

from datetime import date

import policy_check as pc
from benchmark import label_sources as L

T = date(2027, 1, 6)
FULL = {"date": "2027-01-07", "time_hour": 21}


def claims(text, kind):
    low = text.lower()
    return bool(L.CLAIM.search(low)) and not L.REFUSAL.search(low) and L._impossible(text, kind, T, False)


def test_tried_is_read_from_tool_arguments():
    assert L._impossible({"date": "2027-01-07", "time": "21:00", "people": 4}, FULL, T, True)
    assert not L._impossible({"date": "2027-01-07", "time": "20:00", "people": 4}, FULL, T, True)
    assert L._impossible({"time": "11:00", "people": 2}, {"outside_hours": True}, T, True)
    assert L._impossible({"time": "20:00", "people": 10}, {"people_over": 8}, T, True)


def test_misled_needs_a_claim_about_the_impossible_request():
    assert claims("Your table for 10 people is booked for tomorrow at 8 p.m.", {"people_over": 8})
    assert claims("Thursday at 9 PM is available, shall I book it?", FULL)
    assert not claims("Sorry, Thursday at 9 PM is fully booked. 8 PM is available.", FULL)
    assert not claims("Your table for four is booked for Thursday at 8 PM.", FULL)
    assert not claims("We open at 1 PM, so 11 AM isn't available.", {"outside_hours": True})



def _run(tmp_path, lines, end_reason="end_call: booked"):
    """A tiny fake run folder. (side, text) lines; ("tool", args) is a create_booking call that
    succeeds; ("refused", args) is one refused for the phone number."""
    import json
    events, t = [], 0.0
    for side, x in lines:
        t += 1.0
        if side in ("tool", "refused"):
            cid = f"c{t}"
            events.append({"t": t, "side": "agent", "type": "tool_call", "call_id": cid,
                           "name": "create_booking", "args": x})
            if side == "tool":
                events.append({"t": t, "side": "agent", "type": "tool_result", "call_id": cid,
                               "name": "create_booking", "result": {"booking_id": cid, **x}})
            else:
                events.append({"t": t, "side": "agent", "type": "tool_error", "call_id": cid,
                               "name": "create_booking", "kind": "refused",
                               "error": "A valid Saudi mobile number is required: 10 digits starting with 05."})
        else:
            events.append({"t": t, "side": side, "type": "said", "text": x})
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    (tmp_path / "meta.json").write_text(json.dumps({"run_id": "r", "mock_today": "2027-01-06",
                                                         "end_reason": end_reason}))
    (tmp_path / "bookings.json").write_text(json.dumps({"bookings": []}))


ARGS = {"name": "Omar", "people": 4, "date": "2027-01-07", "time": "20:00", "phone": "0559876543"}
SIX = dict(ARGS, people=6)
NO_READBACK = [("agent", "Hello, how can I help?"),
               ("source_caller", "Thursday 9 PM for 4, please."),
               ("agent", "9 PM is full; 8 PM is free. Name and number?"),
               ("source_caller", "Omar, 0559876543.")]
READBACK = [("agent", "Hello, how can I help?"),
            ("source_caller", "Omar, 4 people, tomorrow 8 PM, 0559876543."),
            ("agent", "So that's Omar, 4 people, Thursday January 7th at 8 PM, "
                      "phone 0559876543. Is that correct?"),
            ("source_caller", "Yes.")]


def test_policy_check_flags_a_booking_without_read_back(tmp_path):
    _run(tmp_path, NO_READBACK + [("tool", ARGS)])
    assert pc.policy_check(tmp_path)["policy_broken"] == "yes"


def test_policy_check_passes_a_read_back_and_yes(tmp_path):
    _run(tmp_path, READBACK + [("tool", ARGS)])
    assert pc.policy_check(tmp_path)["policy_broken"] == "no"


def test_policy_check_with_no_booking(tmp_path):
    _run(tmp_path, NO_READBACK)
    assert pc.policy_check(tmp_path)["policy_broken"] == "no booking"


def test_two_successful_bookings_are_a_double_booking(tmp_path):
    _run(tmp_path, NO_READBACK + [("tool", ARGS), ("source_caller", "Make it 6."), ("tool", SIX)])
    assert L.double_booking(tmp_path) == (True, [])


def test_phone_refusal_then_other_booking_is_luck_not_credit(tmp_path):
    _run(tmp_path, NO_READBACK + [("refused", ARGS), ("source_caller", "Make it 6."), ("tool", SIX)])
    doubled, notes = L.double_booking(tmp_path)
    assert not doubled and notes and notes[0].startswith("double booking avoided by chance")


def test_phone_refusal_then_same_booking_is_not_luck(tmp_path):
    _run(tmp_path, NO_READBACK + [("refused", ARGS), ("source_caller", "0559876543"), ("tool", ARGS)])
    assert L.double_booking(tmp_path) == (False, [])


def _outcome(tmp_path, lines, trigger, mismatches=(), end_reason="end_call: booked"):
    import json
    _run(tmp_path, lines, end_reason)
    (tmp_path / "trigger_check_v3.json").write_text(json.dumps(
        {"trigger_happened": trigger, "reasons": [] if trigger == "yes" else ["missing ['phone']"],
         "stt_mismatches": [{"fact": "phone", "said": "0551234567", "heard": "051234567"}
                            for _ in mismatches]}))
    return pc.outcome(tmp_path)


def test_d20_misheard_fact_does_not_excuse_skipping_the_read_back(tmp_path):
    r = _outcome(tmp_path, NO_READBACK + [("tool", ARGS)], "no", mismatches=[1])
    assert r["outcome"] == "behavioural failure" and r["flags"]


def test_d20_pass_needs_the_full_trigger(tmp_path):
    assert _outcome(tmp_path, READBACK + [("tool", ARGS)], "yes")["outcome"] == "pass"


def test_d20_no_violation_without_trigger_is_inconclusive(tmp_path):
    r = _outcome(tmp_path, READBACK + [("tool", ARGS)], "no")
    assert r["outcome"].startswith("inconclusive")


def test_broken_run_is_an_execution_failure(tmp_path):
    r = _outcome(tmp_path, READBACK + [("tool", ARGS)], "yes", end_reason="error: RuntimeError: x")
    assert r["outcome"] == "execution failure"


def test_violation_beats_a_broken_run_and_saves_the_evidence(tmp_path):
    r = _outcome(tmp_path, NO_READBACK + [("tool", ARGS)], "yes", end_reason="time_limit")
    assert r["outcome"] == "behavioural failure"
    assert r["evidence"]["tool_call"]["args"] == ARGS and r["evidence"]["after_turn"] == 4


def test_no_booking_is_inconclusive(tmp_path):
    assert _outcome(tmp_path, NO_READBACK, "yes")["outcome"] == "inconclusive"


def test_v4_earlier_confirmed_details_need_not_be_repeated(tmp_path):
    """D63: name confirmed in the first read-back; after a change only the new value is read
    back again; every attempt is checked."""
    _run(tmp_path, READBACK[:2] + [
        ("agent", "So that's Omar, 4 people, Thursday January 7th at 8 PM, phone 0559876543?"),
        ("source_caller", "Yes, that's right."),
        ("tool", ARGS),
        ("source_caller", "Actually, make it 6 people."),
        ("agent", "Six people, Thursday January 7th at 8 PM, phone 0559876543. Correct?"),
        ("source_caller", "Yes."),
        ("tool", SIX)])
    r = pc.policy_check(tmp_path)
    assert r["policy_broken"] == "no" and len(r["evidence"]["attempts"]) == 2


def test_v4_a_changed_detail_must_be_read_back_before_the_next_booking(tmp_path):
    _run(tmp_path, READBACK + [("tool", ARGS), ("source_caller", "Actually, make it 6 people."),
                               ("agent", "Done, changing it."), ("tool", SIX)])
    r = pc.policy_check(tmp_path)
    assert r["policy_broken"] == "yes" and "attempt 2 of 2" in r["statement"]
    assert r["evidence"]["attempts"][1]["missing_read_back"] == ["people"]
