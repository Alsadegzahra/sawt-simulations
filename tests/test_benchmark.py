"""Task 1 benchmark scoring helpers (D57)."""

import copy
import json

from benchmark import run_benchmark as B

KEY = json.loads(B.KEY.read_text())


def test_the_filled_key_is_valid():
    assert B.validate(KEY) == []


def test_validate_catches_bad_labels_types_and_values():
    k = copy.deepcopy(KEY)
    y = k["cases"][0]["YOU_FILL"]
    y["failure_types"] = ["none", "double_booking"]
    y["facts"]["time"]["value"] = "8 PM"
    y["facts"]["name"]["label"] = "prefilled_from_brief"
    k["cases"][1]["YOU_FILL"]["failure_types"] = ["tried_or_misled"]
    p = " | ".join(B.validate(k))
    assert "'none' must be on its own" in p and "time value '8 PM'" in p
    assert "label is 'prefilled_from_brief'" in p and "not allowed: ['tried_or_misled']" in p


def test_fact_scoring():
    assert B.fact_correct("name", {"value": "Sarah", "accept": ["sarah", "sara"]}, "Sara")
    assert B.fact_correct("phone", {"value": "055-123-4567", "digits": "0551234567"}, "0551234567")
    assert B.fact_correct("name", {"value": ""}, None)          # key empty, converted empty
    assert not B.fact_correct("name", {"value": "Khalid"}, None)  # key empty, converted not
    assert not B.fact_correct("time", {"value": "21:00"}, "20:00")


def test_invented_means_not_supported_by_the_caller():
    said = "Hi, table for 4 tomorrow at 8 PM, I'm Sara, 0551234567"
    assert B.supported("people", {"value": 4}, said)
    assert not B.supported("people", {"value": 6}, said)
    assert not B.supported("name", {"value": "Omar", "accept": ["omar"]}, said)
    assert B.supported("name", {"value": ""}, said)


def test_pasted_text_drops_tool_call_lines():
    run = KEY["cases"][1]["source_run"]
    assert "[agent tool call" not in B.pasted_text(run)
