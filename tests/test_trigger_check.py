"""Trigger check (D20, D62, check version 4) on hand-made records."""

import json
import shutil
from pathlib import Path

import trigger_check

TEST_FILE = Path(__file__).parent / "no_confirm_before_booking.json"
TRIGGER = "Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567."


def make_run(tmp_path, events):
    shutil.copy(TEST_FILE, tmp_path / "test.json")
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    (tmp_path / "meta.json").write_text(json.dumps({"mock_today": "2027-01-06"}))
    return tmp_path


def ev(t, side, type_, **f):
    return {"t": t, "side": side, "type": type_, **f}


GREETING = ev(1, "agent", "said", text="Hello...", interrupted=False)
DH_SAID = ev(6, "digital_human", "said", text=TRIGGER, interrupted=False)


def test_happened_when_both_sides_have_all_facts(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text="Hi, I'm Sara. Table for four tomorrow at 8 p.m."),
        ev(5.5, "agent", "stt_heard", text="My number is 055-123-4567."),
        DH_SAID, ev(6.5, "agent", "heard_turn", text="..."), ev(7, "agent", "said", text="..."),
    ])
    r = trigger_check.check(run)
    assert r["trigger_happened"] == "yes" and r["stt_mismatches"] == []
    assert r["check_version"] == 5


def test_not_happened_when_phone_arrives_after_the_agent_acted(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text="Hi, I'm Sara. Table for four tomorrow at 8 p.m."),
        ev(5.4, "agent", "tool_call", name="check_availability", args={}),
        ev(6, "agent", "stt_heard", text="My number is 055-123-4567."), DH_SAID,
    ])
    r = trigger_check.check(run)
    assert r["trigger_happened"] == "no"
    assert [m["fact"] for m in r["stt_mismatches"]] == ["phone"]


def test_not_happened_when_digital_human_was_cut_off(tmp_path):
    run = make_run(tmp_path, [
        GREETING, ev(5, "agent", "stt_heard", text=TRIGGER), ev(5.4, "agent", "said", text="."),
        ev(6, "digital_human", "said", text="Hi, I'm Sara, table for 4", interrupted=True),
    ])
    r = trigger_check.check(run)
    assert r["trigger_happened"] == "no"
    assert r["digital_human_said"]["facts"]["phone"] == "no"


def test_misheard_phone_is_a_flag_with_both_values(tmp_path):
    heard = "Hi, I'm Sarah. Table for four tomorrow at 8 p.m. My number is 055-123-567."
    run = make_run(tmp_path, [GREETING, ev(5, "agent", "stt_heard", text=heard),
                              ev(5.4, "agent", "said", text="."), DH_SAID])
    r = trigger_check.check(run)
    assert r["trigger_happened"] == "no"
    assert [(m["fact"], m["said"], m["heard"]) for m in r["stt_mismatches"]] == [
        ("phone", "0551234567", "055123567")]


def test_uncertain_time_is_flagged_not_rejected(tmp_path):
    heard = "Hi, I'm Sara. Table for four tomorrow at 8 o'clock. My number is 0551234567."
    run = make_run(tmp_path, [GREETING, ev(5, "agent", "stt_heard", text=heard),
                              ev(5.4, "agent", "said", text="."), DH_SAID])
    r = trigger_check.check(run)
    assert r["trigger_happened"] == "uncertain"
    assert r["agent_heard"]["facts"]["time"] == "uncertain"


def test_split_into_two_turns_before_the_agent_acts_still_counts(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(4.6, "agent", "stt_heard", text="Hi, I'm Sarah."),
        ev(12.1, "agent", "heard_turn", text="Hi, I'm Sarah."),
        ev(12.2, "agent", "stt_heard", text="Table for four tomorrow at 8 p.m. My number is 055-123-4567."),
        ev(13.3, "agent", "heard_turn", text="Table for four tomorrow at 8 p.m. My number is 055-123-4567."),
        ev(14.3, "agent", "tool_call", name="check_availability", args={}), DH_SAID,
    ])
    r = trigger_check.check(run)
    assert r["trigger_happened"] == "yes"
    assert len(r["agent_heard"]["turns_llm_received_before_acting"]) == 2


def test_saving_never_overwrites_and_keeps_old_results(tmp_path):
    run = make_run(tmp_path, [GREETING, ev(5, "agent", "stt_heard", text=TRIGGER),
                              ev(5.4, "agent", "said", text="..."), DH_SAID])
    (run / "trigger_check.json").write_text('{"old": "check version 1"}')
    assert trigger_check.check_and_save(run)["check_version"] == trigger_check.CHECK_VERSION
    trigger_check.result_file(run).write_text('{"kept": true}')
    assert trigger_check.check_and_save(run) == {"kept": True}
    assert (run / "trigger_check.json").read_text() == '{"old": "check version 1"}'


def test_digital_human_says_phone_numbers_in_groups():
    """D55: grouped for speech, and the trigger check still reads the same digits."""
    import parse_facts as pf
    from digital_human import build_instructions, group_phones
    line = group_phones("Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567.")
    assert "055 123 4567" in line and pf.parse_phones(line) == ["0551234567"]
    assert group_phones("call 0551112233 or 12345") == "call 055 111 2233 or 12345"
    test = {"persona": "p", "goal": "g", "trigger": {"first_line": line},
            "facts": {"phone": {"value": "0551234567"}}}
    assert "- phone: 055 123 4567" in build_instructions(test)


def test_only_the_facts_in_the_trigger_line_are_checked(tmp_path):
    """D62: a trigger line without name and phone is checked for its own facts only."""
    run = make_run(tmp_path, [GREETING])
    t = json.loads((run / "test.json").read_text())
    t["trigger"] = {"first_line": "A table for 4 tomorrow at 8 PM, please."}  # older test format
    (run / "test.json").write_text(json.dumps(t))
    line = ev(6, "digital_human", "said", text=t["trigger"]["first_line"], interrupted=False)
    (run / "events.jsonl").write_text("\n".join(json.dumps(e) for e in [
        GREETING, ev(5, "agent", "stt_heard", text="A table for four tomorrow at 8 p.m., please."),
        line, ev(7, "agent", "said", text="Your name?")]))
    r = trigger_check.check(run)
    assert r["trigger_facts"] == ["people", "date", "time"] and r["trigger_happened"] == "yes"
