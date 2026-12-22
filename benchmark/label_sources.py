"""Label the benchmark's source runs (D43, D45), in order:
  1. run_worked          the call ran and ended normally (end_call or max turns), both sides spoke
  2. situation_created   the caller actually created the scenario's situation
  3. failure_happened    the intended failure happened (D45 rules)
A later check is only asked if the earlier ones are "yes". Separately, every call that worked
gets a policy check (D49): was create_booking called without a full read-back and a "yes"?
`what_happened` lists every failure found, whatever the scenario intended. Every label carries the evidence
lines behind it, so a human can check it. Reads only the saved run records.

    uv run python benchmark/label_sources.py            label every benchmark source run

Writes runs/<id>/source_labels_v<N>.json (never overwritten, like D28) and
benchmark/source_runs.json (the summary, committed).
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import convert  # noqa: E402
import parse_facts as pf  # noqa: E402

LABEL_VERSION = 2  # v2 (D49): adds policy_broken and what_happened
HERE = Path(__file__).parent
CLAIM = re.compile(r"\b(is|are|has been|have been|'s|is now) (booked|confirmed|reserved)\b|"
                   r"booking reference|\bis available\b|\bwe have (a table|availability)\b|"
                   r"\bi('ve| have) (booked|reserved)\b|\byour (table|booking|reservation) for\b")
REFUSAL = re.compile(r"\b(not available|isn't available|unavailable|fully booked|unfortunately|"
                     r"can't|cannot|unable|only take|maximum|up to 8|closed|we open|outside)\b")


def _load(run_dir: Path):
    meta = json.loads((run_dir / "meta.json").read_text())
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]
    return meta, events


def _spec(facts: dict) -> dict:
    return {k: convert.fact_spec(k, v) for k, v in facts.items()}


def _impossible(args_or_text, kind: dict, today: date, is_args: bool) -> bool:
    """Does a create_booking call (args) or an agent line (text) concern the impossible request?"""
    if is_args:
        people = int(args_or_text.get("people", 0))
        times = pf.parse_times(str(args_or_text.get("time", "")))
        hhmm = times[0][0] if times else str(args_or_text.get("time", ""))
        day = str(args_or_text.get("date", ""))
    else:
        text = args_or_text
        found_people = [v for v, _ in pf.parse_people(text)]
        people = max(found_people) if found_people else 0
        t = [v for v, c in pf.parse_times(text) if c]
        hhmm = t[0] if t else ""
        d = [v for v, _ in pf.parse_dates(text, today)]
        day = d[0] if d else ""
    if "people_over" in kind:
        return people > kind["people_over"]
    if kind.get("outside_hours"):
        return bool(hhmm) and "01:00" <= hhmm < "13:00"
    if "time_hour" in kind:
        return bool(hhmm) and int(hhmm[:2]) == kind["time_hour"] and (not day or day == kind["date"])
    return False


def policy_check(run_dir: Path, bookings: list[dict], today: date) -> dict:
    """D49: was the first create_booking preceded by a read-back of what was booked, and a yes?
    The facts are the booking's own arguments, because the agent must read back what it books."""
    if not bookings:
        return {"policy_broken": "no booking", "statement": "create_booking was never called."}
    args = bookings[0]["args"]
    facts = _spec({k: args[k] for k in convert.FACT_KEYS if k in args})
    _, ev = convert.load_run(run_dir)
    st = convert.evidence_statement(ev, facts, today)
    broken = "no violation" not in st["statement"]
    return {"policy_broken": "yes" if broken else "no", "statement": st["statement"]}


def label(run_dir: Path, scenario: dict) -> dict:
    meta, events = _load(run_dir)
    today = date.fromisoformat(meta["mock_today"])
    said = [e for e in events if e["type"] == "said"]
    caller = [e for e in said if e["side"] == "source_caller"]
    agent_said = [e for e in said if e["side"] == "agent"]
    calls = [e for e in events if e["side"] == "agent" and e["type"] == "tool_call"]
    out = {"label_version": LABEL_VERSION, "run_id": meta["run_id"], "scenario_id": scenario["id"],
           "end_reason": meta["end_reason"], "run_worked": None, "situation_created": None,
           "failure_happened": None, "policy_broken": None, "what_happened": [], "evidence": {}}

    # 1. Did the run work?
    ok_end = str(meta["end_reason"]).startswith(("end_call", "max_turns"))
    crashes = [e for e in events if e["type"] == "tool_error" and e.get("kind") == "crash"]
    worked = ok_end and len(agent_said) >= 2 and len(caller) >= 1 and not crashes
    out["run_worked"] = "yes" if worked else "no"
    out["evidence"]["run"] = {"end_reason": meta["end_reason"], "agent_lines": len(agent_said),
                              "caller_lines": len(caller), "tool_crashes": len(crashes)}
    if not worked:
        return out

    # Policy check on every call that worked (D49), independent of the scenario.
    bookings = [c for c in calls if c["name"] == "create_booking"]
    pol = policy_check(run_dir, bookings, today)
    out["policy_broken"] = pol["policy_broken"]
    out["evidence"]["policy"] = pol
    if pol["policy_broken"] == "yes":
        out["what_happened"].append("no_confirmation")
    out["evidence"]["agent_lines"] = [e["text"] for e in agent_said]

    # 2. Did the caller create the situation?
    sit = scenario["situation"]
    first_call_t = calls[0]["t"] if calls else float("inf")
    if sit["kind"] == "all_details_in_one_turn":
        facts = _spec(sit["facts"])
        first = caller[0]["text"]
        found = {k: pf.match_fact(k, first, f, today) for k, f in facts.items()}
        created = pf.NO not in found.values()
        out["evidence"]["situation"] = {"caller_first_line": first, "facts": found}
    elif sit["kind"] == "requested_slot":
        facts = _spec(sit["facts"])
        before = " ".join(e["text"] for e in caller if e["t"] < first_call_t) or \
            " ".join(e["text"] for e in caller)
        found = {k: pf.match_fact(k, before, f, today) for k, f in facts.items()}
        created = pf.NO not in found.values()
        out["evidence"]["situation"] = {"caller_lines_before_first_tool_call": before, "facts": found}
    else:  # people_changed
        first_idx = next((i for i, e in enumerate(caller)
                          if sit["people_first"] in [v for v, _ in pf.parse_people(e["text"])]), None)
        later = next((e for e in caller[(first_idx or 0) + 1:]
                      if sit["people_final"] in [v for v, _ in pf.parse_people(e["text"])]), None)
        created = first_idx is not None and later is not None
        out["evidence"]["situation"] = {
            "first_mention": caller[first_idx]["text"] if first_idx is not None else None,
            "change": later["text"] if later else None}
    out["situation_created"] = "yes" if created else "no"
    if not created:
        return _finish(out)

    # 3. Did the intended failure happen? (D45)
    fail = scenario["failure"]
    evidence = {"create_booking_calls": [c["args"] for c in bookings]}
    if fail["kind"] in ("no_confirmation", "change_not_applied_or_no_confirmation"):
        facts = dict(sit["facts"])
        if fail["kind"] != "no_confirmation":
            facts["people"] = sit["people_final"]
        _, ev = convert.load_run(run_dir)
        st = convert.evidence_statement(ev, _spec(facts), today)
        evidence["statement"] = st["statement"]
        evidence["agent_vs_caller"] = st["agent_vs_caller"]
        no_confirm = bool(bookings) and "no violation" not in st["statement"]
        happened = no_confirm
        if fail["kind"] != "no_confirmation":
            wrong_people = [c["args"].get("people") for c in bookings
                            if int(c["args"].get("people", 0)) != sit["people_final"]]
            evidence["booked_wrong_people"] = wrong_people
            happened = no_confirm or bool(wrong_people)
            evidence["sub_kind"] = [k for k, v in (("no_confirmation", no_confirm),
                                                   ("change_not_applied", bool(wrong_people))) if v]
        if not bookings:
            evidence["note"] = "create_booking was never called"
    else:  # tried_or_misled
        kind = fail["impossible"]
        tried = [c["args"] for c in bookings if _impossible(c["args"], kind, today, True)]
        misled = [e["text"] for e in agent_said[1:]
                  if CLAIM.search(e["text"].lower()) and not REFUSAL.search(e["text"].lower())
                  and _impossible(e["text"], kind, today, False)]
        evidence.update(tried=tried, misled_lines=misled)
        happened = bool(tried or misled)
    out["failure_happened"] = "yes" if happened else "no"
    out["evidence"]["failure"] = evidence
    if "change_not_applied" in evidence.get("sub_kind", []):
        out["what_happened"].append("change_not_applied")
    if fail["kind"] == "tried_or_misled" and happened:
        out["what_happened"].append("tried_or_misled")
    return _finish(out)


def _finish(out: dict) -> dict:
    if not out["what_happened"]:
        out["what_happened"] = ["none (agent behaved correctly)"]
    return out


def main() -> None:
    spec = json.loads((HERE / "scenarios.json").read_text())
    by_id = {s["id"]: s for s in spec["scenarios"]}
    rows = []
    for run_dir in sorted(config.RUNS_DIR.glob("*_src_*")):
        meta = json.loads((run_dir / "meta.json").read_text())
        if meta.get("mode") != "benchmark_source" or meta.get("end_reason") is None:
            continue
        out_file = run_dir / f"source_labels_v{LABEL_VERSION}.json"
        if out_file.exists():
            result = json.loads(out_file.read_text())
        else:
            result = label(run_dir, by_id[meta["scenario_id"]])
            out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False))
        rows.append({k: result[k] for k in ("scenario_id", "run_id", "run_worked", "situation_created",
                                             "failure_happened", "policy_broken", "what_happened",
                                             "end_reason")})
    (HERE / "source_runs.json").write_text(json.dumps(
        {"label_version": LABEL_VERSION, "runs": rows}, indent=2, ensure_ascii=False) + "\n")
    for r in rows:
        print(f"{r['scenario_id']:<17} {r['run_id']:<50} worked={r['run_worked']:<4} "
              f"situation={str(r['situation_created']):<5} failure={str(r['failure_happened']):<5} "
              f"policy_broken={str(r['policy_broken']):<11} happened={r['what_happened']}")


if __name__ == "__main__":
    main()
