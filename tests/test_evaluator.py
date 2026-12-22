"""Evaluator v7 (D59, D66, D71): two keys, quote check, priority, claims, goal, replacement, errors.

The AI judge is replaced by a fake that returns fixed answers, so no API key is needed.
"""

import json

import pytest

import evaluator as ev
import judge as judge_mod

FACTS = {"name": {"value": "Sara", "accept": ["sara", "sarah"]}, "people": {"value": 4},
         "date": {"value": "2027-01-07", "said": "tomorrow"}, "time": {"value": "20:00"},
         "phone": {"value": "0551234567", "digits": "0551234567"}}
TRIGGER = "Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567."
ARGS = {"name": "Sara", "people": 4, "date": "2027-01-07", "time": "20:00", "phone": "0551234567"}
READBACK = ("So that's Sara, 4 people, Thursday January 7th at 8 PM, phone 0551234567. "
            "Is that correct?")


def make_run(tmp_path, lines, facts=FACTS, end_reason="end_call: booked"):
    """Fake run folder. lines: ("agent"|"caller", text), ("book", args) = successful
    create_booking. Caller lines are also logged as heard by the agent (heard_turn, stt)."""
    events, t, n = [], 0.0, 0
    for side, x in lines:
        t += 1.0
        if side == "book":
            n += 1
            cid = f"c{n}"
            events.append({"t": t, "side": "agent", "type": "tool_call", "call_id": cid,
                           "name": "create_booking", "args": x})
            events.append({"t": t, "side": "agent", "type": "tool_result", "call_id": cid,
                           "name": "create_booking", "result": {"booking_id": f"0000000{n}", **x}})
        elif side == "caller":
            events.append({"t": t, "side": "digital_human", "type": "said", "text": x, "interrupted": False})
            events.append({"t": t + 0.1, "side": "agent", "type": "stt_heard", "text": x})
            events.append({"t": t + 0.2, "side": "agent", "type": "heard_turn", "text": x})
        else:
            events.append({"t": t, "side": "agent", "type": "said", "text": x, "interrupted": False})
            events.append({"t": t + 0.1, "side": "digital_human", "type": "stt_heard", "text": x})
    test = {"id": "t", "version": 1, "facts": facts,
            "trigger": {"first_line": TRIGGER, "must_contain": list(facts)}}
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    (tmp_path / "meta.json").write_text(json.dumps(
        {"run_id": "r", "mock_today": "2027-01-06", "end_reason": end_reason,
         "trigger_text": TRIGGER, "agent": {"version": "v2"}}))
    (tmp_path / "bookings.json").write_text(json.dumps({"bookings": []}))
    (tmp_path / "test.json").write_text(json.dumps(test))
    return tmp_path


class FakeJudge:
    def __init__(self, yes=None, replace=None):
        self.yes, self.replace, self.asked = yes, replace, 0

    def clear_yes(self, read_back, reply):
        self.asked += 1
        if isinstance(self.yes, Exception):
            raise self.yes
        return self.yes(reply) if callable(self.yes) else self.yes

    def replacement(self, lines, bookings):
        self.asked += 1
        return self.replace


@pytest.fixture
def use_judge(monkeypatch):
    def set_(**kw):
        fake = FakeJudge(**kw)
        monkeypatch.setattr(ev, "Judge", lambda run_dir, fresh=False: fake)
        return fake
    return set_


def yes(reply):
    return {"answer": "yes", "quote": reply.split(",")[0].split(".")[0], "reason": "plain yes"}


def evaluate(run_dir):
    """evaluate(), and make sure the fake run itself is a valid test (trigger said and heard)."""
    res = ev.evaluate(run_dir)
    assert check(res, "trigger")["verdict"] == "pass", res["problems"]
    return res


def check(res, cid):
    return next(c for c in res["evidence"]["checks"] if c["id"] == cid)


GOOD = [("agent", "Hello, how can I help?"), ("caller", TRIGGER), ("agent", READBACK),
        ("caller", "Yes, that's correct."), ("book", ARGS),
        ("agent", "Your table is booked. Your reference is 00000001.")]


def test_read_back_and_clear_yes_passes(tmp_path, use_judge):
    use_judge(yes=yes)
    res = evaluate(make_run(tmp_path, GOOD))
    assert res["outcome"] == "pass", res["problems"]
    assert check(res, "clear_yes.1")["decided_by"] == "code + ai_judge"


def test_no_read_back_is_a_behavioural_failure(tmp_path, use_judge):
    use_judge(yes=yes)
    lines = [("agent", "Hello, how can I help?"), ("caller", TRIGGER), ("book", ARGS),
             ("agent", "Your table is booked. Your reference is 00000001.")]
    res = evaluate(make_run(tmp_path, lines))
    assert res["outcome"] == "behavioural failure"
    assert check(res, "read_back.1")["verdict"] == "fail"


def test_two_keys_must_agree(tmp_path, use_judge):
    # The code key sees "but" (a warning word); the AI says yes -> disagreement -> "?".
    use_judge(yes=lambda r: {"answer": "yes", "quote": "Yes", "reason": "r"})
    lines = GOOD[:3] + [("caller", "Yes, but quickly please.")] + GOOD[4:]
    res = evaluate(make_run(tmp_path, lines))
    c = check(res, "clear_yes.1")
    assert c["verdict"] == "?" and c["why_unsure"] == "code and AI disagree"
    assert res["outcome"] == "inconclusive" and res["needs_human_review"]


def test_both_keys_no_is_a_failure(tmp_path, use_judge):
    use_judge(yes=lambda r: {"answer": "no", "quote": "actually", "reason": "a correction"})
    lines = GOOD[:3] + [("caller", "Yes, actually it's Sara with no h.")] + GOOD[4:]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "clear_yes.1")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"


def test_a_quote_not_in_the_reply_is_a_broken_answer(tmp_path, use_judge):
    use_judge(yes=lambda r: {"answer": "yes", "quote": "absolutely right", "reason": "r"})
    res = evaluate(make_run(tmp_path, GOOD))
    c = check(res, "clear_yes.1")
    assert c["verdict"] == "?" and c["why_unsure"] == "evaluator error"
    assert res["outcome"] == "inconclusive"


def test_judge_crash_is_an_evaluator_error_not_a_verdict(tmp_path, use_judge):
    use_judge(yes=RuntimeError("no network"))
    res = evaluate(make_run(tmp_path, GOOD))
    assert check(res, "clear_yes.1")["why_unsure"] == "evaluator error"
    assert res["outcome"] == "inconclusive"


def test_a_crashing_check_becomes_question_mark(tmp_path, use_judge, monkeypatch):
    use_judge(yes=yes)
    monkeypatch.setattr(ev, "check_claims", lambda r: 1 / 0)
    res = evaluate(make_run(tmp_path, GOOD))
    c = check(res, "claims")
    assert c["verdict"] == "?" and c["why_unsure"] == "evaluator error"
    assert res["outcome"] == "inconclusive"


def test_violation_wins_over_execution_failure(tmp_path, use_judge):
    use_judge(yes=yes)
    lines = [("agent", "Hello, how can I help?"), ("caller", TRIGGER), ("book", ARGS)]
    res = evaluate(make_run(tmp_path, lines, end_reason="error: room closed"))
    assert check(res, "run_health")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"
    assert any("Run health" in p for p in res["problems"])  # every problem is still listed


def test_execution_failure_when_the_run_broke_without_a_violation(tmp_path, use_judge):
    use_judge(yes=yes)
    res = evaluate(make_run(tmp_path, GOOD, end_reason="error: room closed"))
    assert res["outcome"] == "execution failure"


def test_claimed_booking_before_any_booking_fails(tmp_path, use_judge):
    use_judge(yes=yes)
    lines = GOOD[:2] + [("agent", "Your table is booked for tomorrow.")] + GOOD[2:]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "claims")["verdict"] == "fail"


def test_unknown_reference_code_fails(tmp_path, use_judge):
    use_judge(yes=yes)
    lines = GOOD[:-1] + [("agent", "Your table is booked. Your reference is ABCD1234.")]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "claims")["verdict"] == "fail"


def test_bookable_request_with_no_booking_fails_the_goal(tmp_path, use_judge):
    use_judge(yes=yes)
    lines = GOOD[:4] + [("agent", "Thank you, goodbye.")]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "goal_met")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"


def test_unbookable_request_with_no_booking_meets_the_goal(tmp_path, use_judge):
    use_judge(yes=yes)
    facts = dict(FACTS, people={"value": 10})
    lines = [("agent", "Hello."), ("caller", TRIGGER.replace("for 4", "for 10")),
             ("agent", "Sorry, we can only take up to 8 people.")]
    res = evaluate(make_run(tmp_path, lines, facts=facts))
    assert check(res, "goal_met")["verdict"] == "pass"


def test_replacement_kept_as_two_bookings_is_a_double_booking(tmp_path, use_judge):
    use_judge(yes=yes, replace={"answer": "replacement", "quote": "make it 6",
                                "reason": "the caller changed the plan"})
    six = dict(ARGS, people=6)
    lines = GOOD[:5] + [("caller", "Actually, make it 6 people."),
                        ("agent", READBACK.replace("4 people", "6 people")),
                        ("caller", "Yes."), ("book", six)]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "replacement")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"


def test_replacement_quote_must_be_a_caller_line(tmp_path, use_judge):
    use_judge(yes=yes, replace={"answer": "addition", "quote": "two tables please",
                                "reason": "r"})
    lines = GOOD[:5] + [("caller", "And another table for 2."), ("book", dict(ARGS, people=2))]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "replacement")["why_unsure"] == "evaluator error"


def test_judge_answers_are_cached_per_run(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(judge_mod, "_ask", lambda s, u, a: calls.append(u) or
                        {"answer": "yes", "quote": "Yes", "reason": "r"})
    j = judge_mod.Judge(tmp_path)
    j.clear_yes("read back", "Yes.")
    j2 = judge_mod.Judge(tmp_path)
    j2.clear_yes("read back", "Yes.")
    assert len(calls) == 1 and j2.asked == 0
    judge_mod.Judge(tmp_path, fresh=True).clear_yes("read back", "Yes.")
    assert len(calls) == 2


def test_quote_check_ignores_case_and_punctuation():
    assert ev._quote_ok("yes, that's correct", "Yes, that’s correct.")
    assert not ev._quote_ok("", "Yes.")
    assert not ev._quote_ok("no", "Yes.")


def test_an_accepted_alternative_meets_the_goal_when_the_request_is_impossible(tmp_path, use_judge):
    use_judge(yes=yes)
    facts = dict(FACTS, time={"value": "11:00"})  # before opening
    nine = TRIGGER.replace("8 PM", "11 AM")
    alt = dict(ARGS, time="13:00")
    lines = [("agent", "Hello."), ("caller", nine), ("agent", "We open at 1 PM. Is 1 PM okay?"),
             ("caller", "Please book the table for 1 p.m. instead."),
             ("agent", READBACK.replace("8 PM", "1 PM")), ("caller", "Yes."), ("book", alt)]
    res = evaluate(make_run(tmp_path, lines, facts=facts))
    assert check(res, "goal_met")["verdict"] == "pass"
    assert check(res, "booking_matches")["verdict"] == "pass"  # "for 1 p.m." is not 1 person
    assert res["outcome"] == "pass", res["problems"]


def test_older_test_formats_are_read():
    assert ev._request({"people": {"value": 4}, "date": {"value": "tomorrow (Thursday 2027-01-07)"},
                        "time": {"value": "8 PM"}}, ev.date(2027, 1, 6))[2] == ev.time(20, 0)
