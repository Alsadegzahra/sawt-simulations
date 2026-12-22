"""Benchmark labeller rules (D45) on single lines and tool arguments."""

from datetime import date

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


def _run(tmp_path, lines):
    """A tiny fake run folder: (side, text) lines; ("tool", args) is a create_booking call."""
    import json
    events, t = [], 0.0
    for side, x in lines:
        t += 1.0
        if side == "tool":
            events.append({"t": t, "side": "agent", "type": "tool_call", "call_id": f"c{t}",
                           "name": "create_booking", "args": x})
        else:
            events.append({"t": t, "side": side, "type": "said", "text": x})
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    (tmp_path / "meta.json").write_text(json.dumps({"run_id": "r", "mock_today": "2027-01-06"}))
    (tmp_path / "bookings.json").write_text(json.dumps({"bookings": []}))
    return [e for e in events if e["type"] == "tool_call"]


ARGS = {"name": "Omar", "people": 4, "date": "2027-01-07", "time": "20:00", "phone": "0559876543"}


def test_policy_check_flags_a_booking_without_read_back(tmp_path):
    calls = _run(tmp_path, [("agent", "Hello, how can I help?"),
                            ("source_caller", "Thursday 9 PM for 4, please."),
                            ("agent", "9 PM is full; 8 PM is free. Name and number?"),
                            ("source_caller", "Omar, 0559876543."),
                            ("tool", ARGS)])
    assert L.policy_check(tmp_path, calls, T)["policy_broken"] == "yes"


def test_policy_check_passes_a_read_back_and_yes(tmp_path):
    calls = _run(tmp_path, [("agent", "Hello, how can I help?"),
                            ("source_caller", "Omar, 4 people, tomorrow 8 PM, 0559876543."),
                            ("agent", "So that's Omar, 4 people, Thursday January 7th at 8 PM, "
                                      "phone 0559876543. Is that correct?"),
                            ("source_caller", "Yes."),
                            ("tool", ARGS)])
    assert L.policy_check(tmp_path, calls, T)["policy_broken"] == "no"


def test_policy_check_with_no_booking(tmp_path):
    assert L.policy_check(tmp_path, [], T)["policy_broken"] == "no booking"
