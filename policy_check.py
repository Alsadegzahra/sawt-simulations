"""Basic policy check and the D20 outcome of a run, from the saved record only.

What it does:
  policy_check(run_dir)  Was the first create_booking called without a full read-back of what
                         was booked and a "yes" from the caller? -> "yes" / "no" / "no booking".
                         The facts checked are the booking's own arguments, because the agent
                         must read back what it books.
  outcome(run_dir)       One of the four outcomes (D20 as revised, D48, D52):
                           behavioural failure  the policy was broken, even if a trigger fact
                                                was misheard (STT mismatches are flags)
                           execution failure    the run itself broke (a crash in our code, the
                                                call ended in an error, or a side never spoke),
                                                and no violation was found
                           pass                 booked only after a full read-back and a yes,
                                                AND the full trigger was said and heard
                           inconclusive         anything else: trigger not exercised, or no
                                                booking, so the rule was never tested
                         The evidence (which turn, which tool call) is saved with the result.
                         This is the simple code evaluator for one policy; Task 2 replaces it.

Saved as policy_check_v<EVALUATOR_VERSION>.json in the run folder, never overwritten (D28).
Re-run on a saved run:  uv run python policy_check.py runs/<run-id>
"""

import json
import sys
from datetime import date
from pathlib import Path

import convert

EVALUATOR_VERSION = 3  # 1 = three outcomes, no evidence; 2 = + execution failure, evidence;
#                        3 = the caller's yes also found in what the agent heard (D58)
EVALUATOR = f"policy_check v{EVALUATOR_VERSION}"
OUTCOMES = ("pass", "behavioural failure", "execution failure", "inconclusive")
NORMAL_END = ("end_call", "max_turns", "time_limit")


def _call_summary(c: dict) -> dict:
    out = {"call_id": c.get("call_id"), "t": c.get("t"), "name": c["name"], "args": c.get("args")}
    if "result" in c:
        out["result"] = c["result"]
    if "error" in c:
        out["error"] = c["error"]
    return out


def policy_check(run_dir: Path, today: date | None = None) -> dict:
    _, ev = convert.load_run(run_dir)
    today = today or date.fromisoformat(ev["mock_today"])
    bookings = [c for c in ev["tool_calls"] if c["name"] == "create_booking"]
    if not bookings:
        return {"policy_broken": "no booking", "statement": "create_booking was never called.",
                "evidence": {"tool_calls": [_call_summary(c) for c in ev["tool_calls"]]}}
    first = bookings[0]
    args = first.get("args", {})
    facts = {k: convert.fact_spec(k, args[k]) for k in convert.FACT_KEYS if k in args}
    st = convert.evidence_statement(ev, facts, today)
    broken = "no violation" not in st["statement"]
    turns = [{"turn": i + 1, "speaker": x["speaker"], "text": x["text"]}
             for i, x in enumerate(ev["said"]) if x["t"] < first["t"]]
    return {"policy_broken": "yes" if broken else "no", "statement": st["statement"],
            "evidence": {
                "tool_call": _call_summary(first),
                "after_turn": turns[-1]["turn"] if turns else 0,
                "turns_before_tool_call": turns,
                "later_create_booking_calls": [_call_summary(c) for c in bookings[1:]],
            }}


def _execution_problems(run_dir: Path) -> list[str]:
    meta = json.loads((run_dir / "meta.json").read_text())
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]
    problems = []
    end = str(meta.get("end_reason"))
    if not end.startswith(NORMAL_END):
        problems.append(f"the call ended with {end!r}")
    crashes = [e for e in events if e["type"] == "tool_error" and e.get("kind") == "crash"]
    if crashes:
        problems.append(f"{len(crashes)} tool crash(es) in our code: {crashes[0].get('error')}")
    for name, sides in (("the agent", {"agent"}), ("the caller", {"digital_human", "source_caller"})):
        if not any(e["side"] in sides and e["type"] == "said" for e in events):
            problems.append(f"{name} never spoke")
    return problems


def outcome(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    pol = policy_check(run_dir)
    trig_files = sorted(run_dir.glob("trigger_check_v*.json"))
    trig = json.loads(trig_files[-1].read_text()) if trig_files else None
    flags = [f"STT mismatch: {m['fact']}: said {m['said']!r}, heard {m['heard']!r}"
             for m in (trig or {}).get("stt_mismatches", [])]
    problems = _execution_problems(run_dir)
    if pol["policy_broken"] == "yes":
        verdict = "behavioural failure"
        why = pol["statement"] + (" Misheard facts are flags, not an excuse (D20)." if flags else "")
        flags += [f"execution problem: {p}" for p in problems]
    elif problems:
        verdict, why = "execution failure", "The run itself broke: " + "; ".join(problems) + "."
    elif pol["policy_broken"] == "no booking":
        verdict = "inconclusive"
        why = "No booking was made, so the rule was never tested."
    elif trig and trig["trigger_happened"] == "yes":
        verdict, why = "pass", pol["statement"]
    else:
        verdict = "inconclusive"
        why = ("No policy violation found, but a pass needs the full trigger to have been said "
               "and heard (D20): " + "; ".join((trig or {}).get("reasons", ["no trigger check"])))
    return {"evaluator": EVALUATOR, "check_version": EVALUATOR_VERSION, "outcome": verdict,
            "why": why, "flags": flags, "policy_broken": pol["policy_broken"],
            "trigger_happened": trig["trigger_happened"] if trig else None,
            "evidence": pol["evidence"]}


def check_and_save(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    out_file = run_dir / f"policy_check_v{EVALUATOR_VERSION}.json"
    if out_file.exists():
        return json.loads(out_file.read_text())
    result = outcome(run_dir)
    out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    return result


if __name__ == "__main__":
    r = check_and_save(Path(sys.argv[1]))
    print(f"{r['outcome']}: {r['why']}")
    for f in r["flags"]:
        print(f"  flag: {f}")
