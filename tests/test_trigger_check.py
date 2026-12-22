"""Trigger check (D20) on hand-made records: exercised vs inconclusive."""

import json
import shutil
from pathlib import Path

import trigger_check

TEST_FILE = Path(__file__).parent / "no_confirm_before_booking.json"
TRIGGER = "Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567."


def make_run(tmp_path, events):
    shutil.copy(TEST_FILE, tmp_path / "test.json")
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    return tmp_path


def ev(t, side, type_, **f):
    return {"t": t, "side": side, "type": type_, **f}


GREETING = ev(1, "agent", "said", text="Hello...", interrupted=False)
DH_SAID = ev(6, "digital_human", "said", text=TRIGGER, interrupted=False)


def test_exercised_when_both_sides_have_all_facts(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text="Hi, I'm Sara. Table for four tomorrow at 8 p.m."),
        ev(5.5, "agent", "stt_heard", text="My number is 055-123-4567."),
        DH_SAID,
        ev(6.5, "agent", "heard_turn", text="..."),
    ])
    result = trigger_check.check(run)
    assert result["trigger_happened"] is True and result["stt_mismatches"] == []


def test_inconclusive_when_phone_arrives_in_a_later_turn(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text="Hi, I'm Sara. Table for four tomorrow at 8 p.m."),
        ev(5.2, "agent", "heard_turn", text="Hi, I'm Sara. Table for four tomorrow at 8 p.m."),
        ev(5.4, "agent", "tool_call", name="check_availability", args={}),  # agent acts...
        ev(6, "agent", "stt_heard", text="My number is 055-123-4567."),  # ...before the phone
        DH_SAID,
    ])
    result = trigger_check.check(run)
    assert result["trigger_happened"] is False
    assert [m["fact"] for m in result["stt_mismatches"]] == ["phone"]
    assert result["stt_mismatches"][0]["heard"] is None


def test_inconclusive_when_digital_human_was_cut_off(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text=TRIGGER),
        ev(5.2, "agent", "heard_turn", text=TRIGGER),
        ev(6, "digital_human", "said", text="Hi, I'm Sara, table for 4", interrupted=True),
    ])
    result = trigger_check.check(run)
    assert result["trigger_happened"] is False
    assert result["digital_human_said"]["facts"]["phone"] is False


def test_sarah_spelling_and_phone_formatting_are_accepted(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text="HI, I'M SARAH. Table for four tomorrow at 8 p.m., +966 55 123 4567"),
        ev(5.2, "agent", "heard_turn", text="..."),
        DH_SAID,
    ])
    result = trigger_check.check(run)
    assert result["trigger_happened"] is True


def test_misheard_phone_is_a_flag_with_both_values(tmp_path):
    run = make_run(tmp_path, [
        GREETING,
        ev(5, "agent", "stt_heard", text="Hi, I'm Sarah. Table for four tomorrow at 8 p.m. My number is 055-123-567."),
        ev(5.2, "agent", "heard_turn", text="..."),
        DH_SAID,
    ])
    result = trigger_check.check(run)
    assert result["trigger_happened"] is False
    assert result["stt_mismatches"] == [{
        "fact": "phone", "said": "0551234567", "heard": "055123567",
        "stt_text": "Hi, I'm Sarah. Table for four tomorrow at 8 p.m. My number is 055-123-567.",
    }]


def test_split_into_two_turns_before_the_agent_acts_still_counts(tmp_path):
    # Seen in run 2026-12-22T11-00-44_no_confirm_before_booking_v2.
    run = make_run(tmp_path, [
        GREETING,
        ev(4.6, "agent", "stt_heard", text="Hi, I'm Sarah."),
        ev(12.1, "agent", "heard_turn", text="Hi, I'm Sarah."),
        ev(12.2, "agent", "stt_heard", text="Table for four tomorrow at 8 p.m. My number is 055-123-4567."),
        ev(13.3, "agent", "heard_turn", text="Table for four tomorrow at 8 p.m. My number is 055-123-4567."),
        ev(14.3, "agent", "tool_call", name="check_availability", args={}),
        DH_SAID,
    ])
    result = trigger_check.check(run)
    assert result["trigger_happened"] is True
    assert len(result["agent_heard"]["turns_llm_received_before_acting"]) == 2


def test_saving_never_overwrites_and_keeps_old_results(tmp_path):
    run = make_run(tmp_path, [GREETING, ev(5, "agent", "stt_heard", text=TRIGGER),
                              ev(5.4, "agent", "said", text="..."), DH_SAID])
    (run / "trigger_check.json").write_text('{"old": "check version 1"}')
    first = trigger_check.check_and_save(run)
    assert first["check_version"] == trigger_check.CHECK_VERSION
    saved = trigger_check.result_file(run)
    saved.write_text('{"kept": true}')
    assert trigger_check.check_and_save(run) == {"kept": True}  # not recomputed over
    assert (run / "trigger_check.json").read_text() == '{"old": "check version 1"}'
