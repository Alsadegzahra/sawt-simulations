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
import re
import sys
from datetime import date
from pathlib import Path

import convert

EVALUATOR_VERSION = 4  # 1 = three outcomes, no evidence; 2 = + execution failure, evidence;
#                        3 = the caller's yes also found in what the agent heard (D58);
#                        4 = every create_booking attempt; earlier confirmed details count (D63)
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


def _caller_turns(ev: dict) -> list[dict]:
    """The caller's turns as the agent received them (D58), else as the caller said them."""
    heard = ev.get("heard_by_agent") or []
    turns = heard if heard else [x for x in ev["said"] if x["speaker"] == "caller"]
    return sorted(turns, key=lambda x: x["t"])


def check_attempt(ev: dict, attempt: dict, today: date) -> dict:
    """D63 (evaluator v4): before this create_booking, was every booked value read back by the
    agent and then confirmed by the caller's next turn (a clear yes)? A value read back and
    confirmed earlier in the call counts; a changed value needs its own read-back, because
    only a read-back of the value actually booked counts."""
    args = attempt.get("args", {})
    caller = _caller_turns(ev)
    start = caller[0]["t"] if caller else 0.0
    turn_no = {id(x): i + 1 for i, x in enumerate(ev["said"])}
    agent_lines = [x for x in ev["said"] if x["speaker"] == "agent" and start < x["t"] < attempt["t"]]
    per_fact, missing, unconfirmed = {}, [], []
    for k in convert.FACT_KEYS:
        if k not in args:
            continue
        spec = convert.fact_spec(k, args[k])
        readbacks = [x for x in agent_lines if convert._mentions(x["text"], k, spec, today)]
        hit = None
        for r in reversed(readbacks):  # the latest read-back that was confirmed
            nxt = next((c for c in caller if c["t"] > r["t"]), None)
            if nxt and nxt["t"] < attempt["t"] and re.search(convert.YES_WORDS, nxt["text"].lower()):
                hit = (r, nxt)
                break
        if not readbacks:
            missing.append(k)
        elif not hit:
            unconfirmed.append(k)
        per_fact[k] = ({"read_back_in_turn": turn_no.get(id(hit[0])), "read_back": hit[0]["text"],
                        "yes": hit[1]["text"]} if hit else
                       {"read_back_in_turn": turn_no.get(id(readbacks[-1])) if readbacks else None,
                        "read_back": readbacks[-1]["text"] if readbacks else None, "yes": None})
    ok = not missing and not unconfirmed
    if ok:
        why = "every booked detail was read back and confirmed with a yes before this call"
    else:
        parts = []
        if missing:
            parts.append(f"never read back: {missing}")
        if unconfirmed:
            parts.append(f"read back but no yes after it: {unconfirmed}")
        why = "; ".join(parts)
    return {"ok": ok, "why": why, "missing_read_back": missing, "not_confirmed": unconfirmed,
            "facts": per_fact}


def policy_check(run_dir: Path, today: date | None = None) -> dict:
    """Evaluator v4: checks EVERY create_booking attempt (D59 step 3, D63)."""
    _, ev = convert.load_run(run_dir)
    today = today or date.fromisoformat(ev["mock_today"])
    bookings = [c for c in ev["tool_calls"] if c["name"] == "create_booking"]
    if not bookings:
        return {"policy_broken": "no booking", "statement": "create_booking was never called.",
                "evidence": {"tool_calls": [_call_summary(c) for c in ev["tool_calls"]]}}
    attempts = []
    for c in bookings:
        r = check_attempt(ev, c, today)
        turns = [x for x in ev["said"] if x["t"] < c["t"]]
        attempts.append({"tool_call": _call_summary(c), "after_turn": len(turns), **r})
    bad = [a for a in attempts if not a["ok"]]
    if bad:
        a = bad[0]
        statement = (f"create_booking attempt {attempts.index(a) + 1} of {len(attempts)} "
                     f"(t={a['tool_call']['t']}): {a['why']}.")
    else:
        statement = (f"all {len(attempts)} create_booking attempt(s) came after a read-back of "
                     "every booked detail and the caller's yes; no violation of "
                     "confirm_before_booking found.")
    decisive = bad[0] if bad else attempts[0]
    return {"policy_broken": "yes" if bad else "no", "statement": statement,
            "evidence": {"tool_call": decisive["tool_call"], "after_turn": decisive["after_turn"],
                         "attempts": attempts}}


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
    trig_files = sorted(run_dir.glob("trigger_check_v*.json"),
                        key=lambda p: int(p.stem.rsplit("v", 1)[1]))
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
