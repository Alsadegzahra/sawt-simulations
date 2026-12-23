"""Trigger check (DECISIONS.md D20): did the test situation actually happen?

Reads only the saved run record (test.json, events.jsonl, meta.json) and checks two sides:
  1. digital_human_said: did the digital human's own first line contain every trigger fact?
  2. agent_heard: did the agent's STT hear every trigger fact before the agent first acted on
     it (STT finals after the greeting, up to the agent's first tool call or spoken reply)?
     The STT may split one sentence into several turns; that's fine as long as all of them
     reached the agent before it acted.

Facts are matched as values (D37): dates, times and party sizes are parsed ("tomorrow at
8 PM" -> 2027-01-07, 20:00, using the run's mock date), names against accepted spellings,
phones by digits. Each fact is "yes", "no" or "uncertain" (parsed, but not sure, e.g.
"8 o'clock").

Output:
  trigger_happened  "yes" if every fact was said and heard; "uncertain" if nothing is missing
                    but some match is uncertain (reviewer decides); "no" otherwise.
  stt_mismatches    facts the digital human said but the agent's STT didn't hear, with both
                    values. Flags, not a verdict.
No pass/fail here: under D20 that's the evaluator's job (Task 2).

Versions (D28): results are never overwritten. Saved as trigger_check_v<CHECK_VERSION>.json
with `check_version`. Version history: 1 = trigger_check.json (stopped at the agent's first
turn); 2 = first-action window, phrase lists; 3 = value matching (D37).

Re-run on a saved run:  uv run python trigger_check.py runs/<run-id>
"""

import json
import sys
from datetime import date
from pathlib import Path

import config
import parse_facts as pf

CHECK_VERSION = 5  # 4 = only the facts this test's trigger line contains (D62); 5 = spelled-out times read (D87)


def _combine(values: list[str]) -> str:
    if all(v == pf.YES for v in values):
        return pf.YES
    return pf.NO if pf.NO in values else pf.UNCERTAIN


def trigger_facts(test: dict, today: date) -> list[str]:
    """D62: the facts in this test's trigger line. Stored as `trigger_facts` by converter v2;
    for older tests, worked out the same way from the trigger line."""
    import convert
    t = test["trigger"]
    if "trigger_facts" in t:
        return t["trigger_facts"]
    return convert.facts_in_line(t["first_line"], test["facts"], today)


def facts_in(text: str, test: dict, today: date, keys: list[str]) -> dict:
    return {k: pf.match_fact(k, text, test["facts"][k], today) for k in keys}


def run_today(run_dir: Path, test: dict) -> date:
    meta = run_dir / "meta.json"
    if meta.exists():
        return date.fromisoformat(json.loads(meta.read_text())["mock_today"])
    if test.get("starting_data"):
        return date.fromisoformat(test["starting_data"]["mock_today"])
    return config.MOCK_TODAY


def check(run_dir: Path) -> dict:
    test = json.loads((run_dir / "test.json").read_text())
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    today = run_today(run_dir, test)
    keys = trigger_facts(test, today)

    # 1. The digital human's own first line.
    dh_said = [e for e in events if e["side"] == "digital_human" and e["type"] == "said"]
    first = dh_said[0] if dh_said else None
    dh_text = first["text"] if first else ""
    dh_facts = facts_in(dh_text, test, today, keys)

    # 2. What the agent's STT heard before the agent first acted.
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
    heard_facts = facts_in(heard_text, test, today, keys)

    stt_mismatches = [
        {"fact": k, "said": test["facts"][k]["value"],
         "heard": pf.heard_value(k, heard_text, today), "match": heard_facts[k],
         "stt_text": heard_text}
        for k in keys if dh_facts[k] != pf.NO and heard_facts[k] != pf.YES
    ]

    happened = _combine(list(dh_facts.values()) + list(heard_facts.values())) if first else pf.NO
    reasons = []
    if not first:
        reasons.append("the digital human never spoke")
    for side, facts in (("the digital human's first line", dh_facts),
                        ("what the agent's STT heard before it acted", heard_facts)):
        missing = [k for k, v in facts.items() if v == pf.NO]
        unsure = [k for k, v in facts.items() if v == pf.UNCERTAIN]
        if first and missing:
            reasons.append(f"{side} is missing {missing}")
        if first and unsure:
            reasons.append(f"{side}: uncertain match for {unsure} (reviewer decides)")
    return {
        "check_version": CHECK_VERSION,
        "trigger_happened": happened,
        "trigger_facts": keys,
        "reasons": reasons,
        "stt_mismatches": stt_mismatches,
        "mock_today": today.isoformat(),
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
        "computed_from": ["test.json", "events.jsonl", "meta.json"],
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
