"""Trigger check (DECISIONS.md D20): did the test situation actually happen?

Reads only the saved run record (test.json + events.jsonl) and checks two sides:
  1. digital_human_said: did the digital human's own first line contain every trigger fact?
  2. agent_heard: did the agent's STT hear every trigger fact before the agent first acted on
     it (STT finals after the greeting, up to the agent's first tool call or spoken reply)?
     The STT may split one sentence into several turns; that's fine as long as all of them
     reached the agent before it acted.

Output:
  trigger_happened  true only if every fact was both said and heard.
  stt_mismatches    one flag per fact the digital human said but the agent's STT didn't
                    hear as accepted, with both values. These are flags, not a verdict.

This file gives no pass/fail. Under D20 the verdict (evaluator, Task 2) is: a policy violation
in the evidence is a failure even with mismatches; a pass needs trigger_happened; otherwise
the run is inconclusive.

Matching ignores case and extra spaces; phone numbers ignore formatting
(055-123-4567 = 0551234567, +966 55 123 4567 = 0551234567). Accepted spellings are the
editable `accept` list of each fact in the test file.

Versions (DECISIONS.md D28): results are never overwritten. Each result is saved as
trigger_check_v<CHECK_VERSION>.json and tagged with `check_version`. Runs from before
versioning have trigger_check.json, which is check version 1 (it stopped at the agent's
first turn instead of its first action) and is kept as history.

Re-run on a saved run:  uv run python trigger_check.py runs/<run-id>
"""

import json
import re
import sys
from pathlib import Path

CHECK_VERSION = 2


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _phone_numbers(text: str) -> list[str]:
    """Every phone-like number in the text, as digits only, with +966 turned into 0."""
    found = []
    for run in re.findall(r"\+?\d[\d\s\-().]*\d", text):
        digits = re.sub(r"\D", "", run)
        if digits.startswith("966"):
            digits = "0" + digits[3:]
        found.append(digits)
    return found


def _find(text: str, fact: dict) -> str | None:
    """The value of this fact found in the text (normalised), or None."""
    if "digits" in fact:
        numbers = _phone_numbers(text)
        if fact["digits"] in numbers:
            return fact["digits"]
        return max(numbers, key=len) if numbers else None  # what was heard instead
    norm = _norm_text(text)
    for variant in fact["accept"]:
        if re.search(r"(?<![a-z0-9])" + re.escape(variant.lower()) + r"(?![a-z0-9])", norm):
            return variant.lower()
    return None


def _matches(text: str, fact: dict) -> bool:
    found = _find(text, fact)
    if "digits" in fact:
        return found == fact["digits"]
    return found is not None


def check(run_dir: Path) -> dict:
    test = json.loads((run_dir / "test.json").read_text())
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    keys = test["trigger"]["must_contain"]

    # 1. The digital human's own first line.
    dh_said = [e for e in events if e["side"] == "digital_human" and e["type"] == "said"]
    first = dh_said[0] if dh_said else None
    dh_text = first["text"] if first else ""
    dh_facts = {k: _matches(dh_text, test["facts"][k]) for k in keys}

    # 2. What the agent's STT heard of the caller's first turn.
    agent = [e for e in events if e["side"] == "agent"]
    greeting = next((e for e in agent if e["type"] == "said"), None)
    start = greeting["t"] if greeting else 0.0
    first_action = next(
        (e for e in agent if e["type"] in ("tool_call", "said") and e["t"] > start), None
    )
    end = first_action["t"] if first_action else float("inf")
    heard_text = " ".join(
        e["text"] for e in agent if e["type"] == "stt_heard" and start < e["t"] < end
    )
    turns_received = [
        e["text"] for e in agent if e["type"] == "heard_turn" and start < e["t"] < end
    ]
    heard_facts = {k: _matches(heard_text, test["facts"][k]) for k in keys}

    stt_mismatches = [
        {
            "fact": k,
            "said": test["facts"][k]["value"],
            "heard": _find(heard_text, test["facts"][k]),
            "stt_text": heard_text,
        }
        for k in keys
        if dh_facts[k] and not heard_facts[k]
    ]

    trigger_happened = bool(first) and all(dh_facts.values()) and all(heard_facts.values())
    reasons = []
    if not first:
        reasons.append("the digital human never spoke")
    elif not all(dh_facts.values()):
        reasons.append(f"the digital human's first line is missing "
                       f"{[k for k, v in dh_facts.items() if not v]}")
    if not all(heard_facts.values()):
        reasons.append(f"the agent's STT didn't hear {[k for k, v in heard_facts.items() if not v]} "
                       f"before it first acted")
    return {
        "check_version": CHECK_VERSION,
        "trigger_happened": trigger_happened,
        "reasons": reasons,
        "stt_mismatches": stt_mismatches,
        "digital_human_said": {
            "text": dh_text,
            "interrupted": first["interrupted"] if first else None,
            "facts": dh_facts,
        },
        "agent_heard": {
            "stt_text": heard_text,
            "turns_llm_received_before_acting": turns_received,
            "agent_first_action": (
                {"type": first_action["type"], "t": first_action["t"]} if first_action else None
            ),
            "facts": heard_facts,
        },
        "computed_from": ["test.json", "events.jsonl"],
    }


def result_file(run_dir: Path) -> Path:
    return run_dir / f"trigger_check_v{CHECK_VERSION}.json"


def check_and_save(run_dir: Path) -> dict:
    """Compute and save this version's result. Never overwrites an existing result file."""
    out = result_file(run_dir)
    if out.exists():
        return json.loads(out.read_text())
    result = check(run_dir)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    return result


if __name__ == "__main__":
    print(json.dumps(check_and_save(Path(sys.argv[1])), indent=2, ensure_ascii=False))
