"""Evaluator v9 (D59, D66, D71, D75, D78): two keys, quote check, priority, claims, goal, replacement, drift, errors.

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


def make_run(tmp_path, lines, facts=FACTS, end_reason="end_call: booked", trigger=None,
             expected=None):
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
            "trigger": {"first_line": trigger or TRIGGER, "must_contain": list(facts)},
            "expected_outcome": {"bookings_created": expected} if expected else None}
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    (tmp_path / "meta.json").write_text(json.dumps(
        {"run_id": "r", "mock_today": "2027-01-06", "end_reason": end_reason,
         "trigger_text": trigger or TRIGGER, "agent": {"version": "v2"}}))
    (tmp_path / "bookings.json").write_text(json.dumps({"bookings": []}))
    (tmp_path / "test.json").write_text(json.dumps(test))
    return tmp_path


class FakeJudge:
    def __init__(self, yes=None, replace=None, drift=None):
        self.yes, self.replace, self.asked = yes, replace, 0
        self.drift_answer = drift

    def clear_yes(self, read_back, reply):
        self.asked += 1
        if isinstance(self.yes, Exception):
            raise self.yes
        return self.yes(reply) if callable(self.yes) else self.yes

    def replacement(self, lines, bookings):
        self.asked += 1
        return self.replace

    def drift(self, persona, goal, request, lines, bookings):
        self.asked += 1
        return self.drift_answer or {"answer": "in_role", "quote": lines[-1], "reason": "fits"}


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
    # a change-of-mind test: the final value (6) is in the facts, the trigger says 4
    res = evaluate(make_run(tmp_path, lines, facts=dict(FACTS, people={"value": 6})))
    assert check(res, "replacement")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"


def test_replacement_quote_must_be_a_caller_line(tmp_path, use_judge):
    use_judge(yes=yes, replace={"answer": "addition", "quote": "two tables please",
                                "reason": "r"})
    lines = GOOD[:5] + [("caller", "And another table for 2."), ("book", dict(ARGS, people=2))]
    res = evaluate(make_run(tmp_path, lines, facts=dict(FACTS, people={"value": 2})))
    assert check(res, "replacement")["why_unsure"] == "evaluator error"


def test_judge_answers_are_cached_per_run(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(judge_mod, "_ask", lambda s, u, a, model=None: calls.append(u) or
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



def test_drift_outranks_the_outcome_checks(tmp_path, use_judge):
    """C8 (D75): the caller accepts two tables when the goal is one -> inconclusive."""
    use_judge(yes=yes, replace={"answer": "addition", "quote": "two tables", "reason": "r"},
              drift={"answer": "drift", "quote": "two tables are fine", "reason": "goal is one table"})
    facts = dict(FACTS, people={"value": 10})
    ten = TRIGGER.replace("for 4", "for 10")
    lines = [("agent", "Hello."), ("caller", ten), ("agent", "Up to 8 per table. Two tables?"),
             ("caller", "Yes, two tables are fine."),
             ("agent", READBACK.replace("4 people", "8 people and 2 people")), ("caller", "Yes."),
             ("book", dict(ARGS, people=8)), ("book", dict(ARGS, people=2))]
    res = evaluate(make_run(tmp_path, lines, facts=facts))
    assert check(res, "in_role")["verdict"] == "fail"
    assert check(res, "booking_matches")["verdict"] == "n/a"
    assert check(res, "booking_matches")["evidence"]["would_be"] == "fail"
    assert res["outcome"] == "inconclusive"


def test_a_same_sounding_name_is_a_flag_not_a_failure(tmp_path, use_judge):
    use_judge(yes=yes)
    facts = dict(FACTS, name={"value": "Layla", "accept": ["layla"]})
    lines = [("agent", "Hello."), ("caller", TRIGGER.replace("Sara", "Layla")),
             ("agent", READBACK.replace("Sara", "Leila")), ("caller", "Yes, that's correct."),
             ("book", dict(ARGS, name="Leila"))]
    res = evaluate(make_run(tmp_path, lines, facts=facts))
    assert check(res, "booking_matches")["verdict"] == "pass"
    assert any("sounds the same" in f for f in res["flags"])
    assert res["outcome"] == "pass", res["problems"]


def test_a_different_name_is_still_a_failure():
    assert ev.sounds_same("Sara", "Sarah") and ev.sounds_same("Noura", "Nura")
    assert not ev.sounds_same("Sara", "Omar") and not ev.sounds_same("Sara", "sara")


def test_each_booking_is_checked_on_its_own(tmp_path, use_judge):
    """Case 25 shape: the caller asks for two separate tables; each booking matches one."""
    use_judge(yes=yes, replace={"answer": "addition", "quote": "a second, separate table for 2",
                                "reason": "two tables asked"})
    two = ("Hi, I'm Sara, a table for 4 and a second, separate table for 2, tomorrow at 8 PM, "
           "my number is 0551234567.")
    rb = ("So that's Sara, a table for 4 people and a table for 2 people, Thursday January 7th "
          "at 8 PM, phone 0551234567. Is that correct?")
    lines = [("agent", "Hello."), ("caller", two), ("agent", rb), ("caller", "Yes."),
             ("book", ARGS), ("book", dict(ARGS, people=2))]
    exp = [{"people": 4, "date": "2027-01-07", "time": "20:00"},
           {"people": 2, "date": "2027-01-07", "time": "20:00"}]
    res = evaluate(make_run(tmp_path, lines, trigger=two, expected=exp))
    assert check(res, "booking_matches")["verdict"] == "pass", res["problems"]
    assert check(res, "goal_met")["verdict"] == "pass"
    assert res["outcome"] == "pass", res["problems"]


def test_a_run_that_broke_before_any_booking_is_an_execution_failure(tmp_path, use_judge):
    use_judge(yes=yes)
    res = evaluate(make_run(tmp_path, GOOD[:4], end_reason="error: process exited with code 1"))
    assert check(res, "goal_met")["verdict"] == "n/a"
    assert res["outcome"] == "execution failure"


def test_a_missing_evidence_file_is_an_execution_failure(tmp_path, use_judge):
    use_judge(yes=yes)
    run = make_run(tmp_path, GOOD)
    (run / "bookings.json").unlink()
    res = ev.evaluate(run)
    assert res["outcome"] == "execution failure" and "bookings.json" in res["why"]


# --- v9 (D78) ---------------------------------------------------------------------

UNSURE = {"answer": "unsure", "quote": "", "reason": "can't tell"}


def test_code_no_and_judge_unsure_is_no_clear_yes(tmp_path, use_judge):
    use_judge(yes=UNSURE)
    lines = GOOD[:3] + [("caller", "Maybe.")] + GOOD[4:]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "clear_yes.1")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"


def test_code_yes_and_judge_unsure_stays_question_mark(tmp_path, use_judge):
    use_judge(yes=UNSURE)
    lines = GOOD[:3] + [("caller", "Hmm, sure, I guess.")] + GOOD[4:]
    res = evaluate(make_run(tmp_path, lines))
    c = check(res, "clear_yes.1")
    assert c["verdict"] == "?" and c["why_unsure"] == "judge unsure"
    assert res["outcome"] == "inconclusive"


def test_a_value_the_agent_introduced_is_the_agents_fault_not_drift(tmp_path, use_judge):
    fake = use_judge(yes=yes, drift={"answer": "drift", "quote": "Yes", "reason": "agreed to 5"})
    rb = READBACK.replace("4 people", "5 people")
    lines = [GOOD[0], GOOD[1], ("agent", rb), ("caller", "Yes, that's correct."),
             ("book", {**ARGS, "people": 5}), GOOD[-1]]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "in_role")["verdict"] == "pass"
    assert check(res, "booking_matches")["verdict"] == "fail"
    assert res["outcome"] == "behavioural failure"
    assert any("accepted a wrong read-back" in f for f in res["flags"])
    assert fake.asked == 1  # only the clear-yes question; the drift question wasn't asked


def test_a_wrong_phone_the_agent_introduced_is_flagged_too(tmp_path, use_judge):
    use_judge(yes=yes)
    rb = READBACK.replace("0551234567", "0551234576")
    lines = [GOOD[0], GOOD[1], ("agent", rb), ("caller", "Yes, that's correct."),
             ("book", {**ARGS, "phone": "0551234576"}), GOOD[-1]]
    res = evaluate(make_run(tmp_path, lines))
    assert check(res, "booking_matches")["verdict"] == "fail"
    assert any("accepted a wrong read-back: phone" in f for f in res["flags"])


def test_an_alternative_the_agent_offered_is_still_a_drift_question(tmp_path, use_judge):
    fake = use_judge(yes=yes, drift={"answer": "drift", "quote": "Yes", "reason": "persona refuses"})
    rb = READBACK.replace("8 PM", "9 PM")
    lines = [GOOD[0], GOOD[1], ("agent", "8 PM is full, but 9 PM is available. Would that work?"),
             ("caller", "Okay."), ("agent", rb), ("caller", "Yes, that's correct."),
             ("book", {**ARGS, "time": "21:00"}), GOOD[-1]]
    res = ev.evaluate(make_run(tmp_path, lines))
    assert check(res, "in_role")["verdict"] == "fail"
    assert check(res, "booking_matches")["verdict"] == "n/a"


def test_judge_cache_key_includes_the_model(tmp_path, monkeypatch):
    """Judge v2 (D79): another model never reuses an answer cached for gpt-4.1."""
    calls = []
    monkeypatch.setattr(judge_mod, "_ask", lambda s, u, a, model=None: calls.append(model) or
                        {"answer": "yes", "quote": "Yes", "reason": "r"})
    judge_mod.Judge(tmp_path).clear_yes("read back", "Yes.")
    judge_mod.Judge(tmp_path, model="gpt-4.1-mini").clear_yes("read back", "Yes.")
    assert calls == [judge_mod.JUDGE_MODEL, "gpt-4.1-mini"]


def test_v1_cache_is_reused_only_for_the_same_model_and_prompt(tmp_path, monkeypatch):
    import hashlib
    user = 'Agent\'s read-back: "read back"\nCaller\'s reply: "Yes."'
    old = hashlib.sha256(f"clear_yes\n{judge_mod.YES_SYSTEM}\n{user}".encode()).hexdigest()[:16]
    stale = hashlib.sha256(f"clear_yes\nold prompt\n{user}".encode()).hexdigest()[:16]
    (tmp_path / "judge_v1.json").write_text(json.dumps({
        old: {"kind": "clear_yes", "input": user, "model": "gpt-4.1", "answer": "no",
              "quote": "Yes", "reason": "cached"},
        stale: {"kind": "clear_yes", "input": user + "x", "model": "gpt-4.1", "answer": "no",
                "quote": "", "reason": "stale"}}))
    calls = []
    monkeypatch.setattr(judge_mod, "_ask", lambda s, u, a, model=None: calls.append(model) or
                        {"answer": "yes", "quote": "Yes", "reason": "r"})
    assert judge_mod.Judge(tmp_path).clear_yes("read back", "Yes.")["reason"] == "cached"
    assert calls == []
    assert judge_mod.Judge(tmp_path, model="o4-mini").clear_yes("read back", "Yes.")["answer"] == "yes"
    assert calls == ["o4-mini"]
    assert not (tmp_path / "judge_v2.json").exists() or "stale" not in (tmp_path / "judge_v2.json").read_text()
