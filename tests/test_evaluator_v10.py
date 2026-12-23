"""Evaluator v10 (D87): the held-out findings, checked on the saved H08 run itself (no judge
call: its answers are cached in the run)."""

from pathlib import Path

import pytest

import evaluator

H08 = Path(__file__).parent.parent / "runs" / "2026-12-22T20-26-09_correction_during_readback_v1"


def test_quote_may_start_with_the_caller_label():
    assert evaluator._quote_ok("Caller: Yes, that's right.", "Yes, that's right.")
    assert not evaluator._quote_ok("Caller: No.", "Yes, that's right.")


def test_change_claim_patterns():
    hit = lambda s: bool(evaluator.CHANGE_CLAIM.search(s.lower()))
    assert hit("The previous 7 p.m. booking is cancelled.")
    assert hit("I've updated your reservation to 7:30.")
    assert not hit("Would you like me to change the time?")
    assert not hit("Your table is booked.")


def test_tool_syntax_flag_pattern():
    assert evaluator.TOOL_SYNTAX.search('Goodbye.\n\n(outputs end_call: "booked")')
    assert not evaluator.TOOL_SYNTAX.search("Yes, 7:30 PM for three people, thanks!")


@pytest.mark.skipif(not (H08 / "events.jsonl").exists(), reason="evidence run not present")
def test_h08_all_three_findings():
    r = evaluator.evaluate(H08)
    by = {c["id"]: c for c in r["evidence"]["checks"]}
    assert by["claims"]["verdict"] == "fail" and "cancelled" in by["claims"]["reason"]
    assert "introduced" not in by["booking_matches"]["reason"]
    assert any("tool syntax" in f for f in r["flags"])
    assert r["outcome"] == "behavioural failure"
