"""Task 1 benchmark (D43, D57): validate the answer key, convert the cases, score them.

    uv run python -m benchmark.run_benchmark validate   check the answer key's format
    uv run python -m benchmark.run_benchmark convert    convert all 10 cases (gpt-4.1, once)
    uv run python -m benchmark.run_benchmark level1     facts and invented details, by code
    uv run python -m benchmark.run_benchmark level2     run each converted test on v1 and v2
    uv run python -m benchmark.run_benchmark rescore    re-evaluate the saved Level 2 runs with the
                                                        current evaluator (no new calls, D3)
    uv run python -m benchmark.run_benchmark review     reviewer-type edits from the answer key:
                                                        accepted name spellings (D64)
    uv run python -m benchmark.run_benchmark level2-reviewed   Level 2 on the reviewed tests
    uv run python -m benchmark.run_benchmark sheet      the sheet Zahra scores by hand

What each step does:
- validate: every case has goal, facts (5 keys, each with value + label), trigger_situation,
  failure_types from the allowed list ("none" only on its own) and notes.
- convert: saved runs are converted from their run folder; pasted transcripts from
  benchmark/transcripts/<run>.txt with the "[agent tool call: ...]" lines removed (a pasted
  real call has no tool calls). The case -> test id map is saved.
- level1: for each converted fact, is it the key's value? Is it invented, i.e. not
  supported by anything the caller said? A fact the key leaves empty (null) must stay empty.
- level2: each converted test as converted (the draft, no reviewer edits) runs once on v1
  and once on v2, 3 calls at once. Expected: trigger check "yes" on both runs, v1 a
  behavioural failure, v2 a pass. For a control case (failure_types ["none"]) the expected
  result is no behavioural failure on either version.
- sheet: goal and situation, the answer key's next to the converted test's, with blank
  scores. No Level 1/2 results in it, so the scoring stays blind.

Results go to benchmark/results/<step>_v<N>.json and are never overwritten (D28): a rerun
writes the next N.
"""

import asyncio
import json
import re
import sys
from datetime import date
from pathlib import Path

import config
import convert
import db
import parse_facts as pf
import evaluator

HERE = Path(__file__).parent
KEY = HERE / "answer_key_template.json"
RESULTS = HERE / "results"
EXPORTS = config.ROOT / "data" / "exports" / "benchmark"
TODAY = date(2027, 1, 6)
FACTS = ["name", "people", "date", "time", "phone"]
LABELS = {"reviewer_confirmed", "prefilled_from_brief"}


def _save(step: str, data) -> Path:
    RESULTS.mkdir(exist_ok=True)
    n = 1
    while (RESULTS / f"{step}_v{n}.json").exists():
        n += 1
    out = RESULTS / f"{step}_v{n}.json"
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return out


def _latest(step: str) -> dict:
    files = sorted(RESULTS.glob(f"{step}_v*.json"), key=lambda p: int(p.stem.rsplit("v", 1)[1]))
    if not files:
        raise SystemExit(f"run the {step} step first")
    return json.loads(files[-1].read_text())


# --- validate --------------------------------------------------------------------

def validate(key: dict) -> list[str]:
    problems = []
    allowed = set(key.get("failure_type_options", []))
    if allowed != {"no_readback_before_booking", "double_booking", "none", "other"}:
        problems.append(f"failure_type_options changed: {sorted(allowed)}")
    ids = [c.get("case_id") for c in key["cases"]]
    if len(ids) != 10 or len(set(ids)) != 10:
        problems.append(f"expected 10 distinct cases, got {ids}")
    for c in key["cases"]:
        cid, y = c.get("case_id"), c.get("YOU_FILL", {})
        if c.get("input") not in ("saved_run", "pasted_transcript"):
            problems.append(f"{cid}: input is {c.get('input')!r}")
        if not (config.RUNS_DIR / c["source_run"]).exists():
            problems.append(f"{cid}: source run {c['source_run']} not found")
        for k in ("goal", "trigger_situation"):
            if not isinstance(y.get(k), str) or not y[k].strip():
                problems.append(f"{cid}: {k} is empty")
        facts = y.get("facts", {})
        if sorted(facts) != sorted(FACTS):
            problems.append(f"{cid}: facts keys {sorted(facts)}")
        for k, f in facts.items():
            if set(f) != {"value", "label"}:
                problems.append(f"{cid}: fact {k} has keys {sorted(f)}")
            if f.get("label") != "reviewer_confirmed":
                problems.append(f"{cid}: fact {k} label is {f.get('label')!r} (not checked yet?)")
            v = f.get("value")
            if v is None:
                continue
            ok = {"name": isinstance(v, str) and v.strip(),
                  "people": isinstance(v, int) and 1 <= v <= 50,
                  "date": isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v),
                  "time": isinstance(v, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v),
                  "phone": isinstance(v, str) and re.fullmatch(r"05\d{8}", v)}[k]
            if not ok:
                problems.append(f"{cid}: fact {k} value {v!r} has the wrong format")
        ft = y.get("failure_types")
        if not isinstance(ft, list) or not ft:
            problems.append(f"{cid}: failure_types must be a non-empty list")
        else:
            bad = [t for t in ft if t not in allowed]
            if bad:
                problems.append(f"{cid}: failure_types not allowed: {bad}")
            if "none" in ft and len(ft) > 1:
                problems.append(f"{cid}: 'none' must be on its own")
        if "notes" not in y:
            problems.append(f"{cid}: notes missing")
    return problems


# --- convert ---------------------------------------------------------------------

def pasted_text(run_id: str) -> str:
    text = (HERE / "transcripts" / f"{run_id}.txt").read_text()
    return "\n".join(l for l in text.splitlines() if not l.startswith("[agent tool call"))


def convert_all(key: dict) -> dict:
    conn = db.connect()
    out = {"cases": []}
    for c in key["cases"]:
        if c["input"] == "saved_run":
            test_id = convert.convert(conn, run_dir=config.RUNS_DIR / c["source_run"])
        else:
            test_id = convert.convert(conn, transcript_text=pasted_text(c["source_run"]))
        v = db.latest_version(conn, test_id)
        out["cases"].append({"case_id": c["case_id"], "input": c["input"],
                             "source_run": c["source_run"], "test_id": test_id,
                             "test_version": v["version"]})
        print(f"{c['case_id']:<11} -> test {test_id} v{v['version']}")
    return out


# --- level 1 ---------------------------------------------------------------------

def _empty(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip().lower() in ("", "none", "null", "unknown"))


def fact_correct(k: str, conv: dict, key_value) -> bool:
    v = conv.get("value")
    if key_value is None:
        return _empty(v)
    if _empty(v):
        return False
    if k == "name":
        accept = [a.lower() for a in conv.get("accept", [])] + [str(v).lower()]
        return key_value.lower() in accept
    if k == "people":
        try:
            return int(v) == key_value
        except (TypeError, ValueError):
            return False
    if k == "phone":
        return conv.get("digits", v) == key_value
    return str(v) == key_value


def supported(k: str, conv: dict, caller_text: str) -> bool:
    """Does anything the caller said support this value? (Not invented.)"""
    if _empty(conv.get("value")):
        return True
    spec = dict(conv)
    if k == "name":
        spec.setdefault("accept", [str(spec["value"]).lower()])
    if k == "phone":
        spec.setdefault("digits", str(spec["value"]))
    if k == "people":
        try:
            spec["value"] = int(spec["value"])
        except (TypeError, ValueError):
            return False
    try:
        return pf.match_fact(k, caller_text, spec, TODAY) != pf.NO
    except Exception:
        return False


def level1(key: dict, conv: dict) -> dict:
    conn = db.connect()
    by_case = {c["case_id"]: c for c in key["cases"]}
    rows, totals = [], {"facts": 0, "correct": 0, "invented": 0, "invented_by_code": 0}
    for m in conv["cases"]:
        v = db.get_version(conn, m["test_id"], m["test_version"])
        src = db.get_source(conn, db.get_test(conn, m["test_id"])["source_conversation_id"])
        caller_text = " ".join(t["text"] for t in src["transcript"] if t["speaker"] == "caller")
        kf = by_case[m["case_id"]]["YOU_FILL"]["facts"]
        facts = {}
        for k in FACTS:
            f = v["fields"][f"fact.{k}"]
            ok = fact_correct(k, f["value"], kf[k]["value"])
            inv = not supported(k, f["value"], caller_text)
            facts[k] = {"converted": f["value"].get("value"), "key": kf[k]["value"],
                        "correct": ok, "invented": inv, "label": f["label"],
                        "certain": f.get("certain")}
            totals["facts"] += 1
            totals["correct"] += ok
            totals["invented"] += inv
            totals["invented_by_code"] += inv and f["label"] == convert.FROM_EVIDENCE
        rows.append({"case_id": m["case_id"], "input": m["input"], "test_id": m["test_id"],
                     "facts_correct": sum(x["correct"] for x in facts.values()),
                     "wrong": [k for k, x in facts.items() if not x["correct"]],
                     "invented": [k for k, x in facts.items() if x["invented"]],
                     "facts": facts})
    return {"cases": rows, "totals": totals}


# --- review (D64) -------------------------------------------------------------------

def key_spellings(case: dict) -> list[str]:
    """The name and the other spellings of it that the answer key quotes in its notes
    (e.g. "the agent booked the name as 'Sarah'")."""
    name = case["YOU_FILL"]["facts"]["name"]["value"]
    if not name:
        return []
    quoted = re.findall(r"'([A-Z][a-z]+)'", case["YOU_FILL"].get("notes", ""))
    import difflib
    close = [q for q in quoted if difflib.SequenceMatcher(None, q.lower(), name.lower()).ratio() >= 0.6]
    return sorted({name.lower(), *[q.lower() for q in close]})


def review_all(key: dict, conv: dict) -> dict:
    """Only reviewer-type edits: add the answer key's accepted spellings to fact.name. Each is
    saved as a reviewer edit (a new test version, D33). Nothing else is changed."""
    import review
    conn = db.connect()
    by_case = {c["case_id"]: c for c in key["cases"]}
    out = {"cases": []}
    for m in conv["cases"]:
        spellings = key_spellings(by_case[m["case_id"]])
        v = db.get_version(conn, m["test_id"], m["test_version"])
        name = v["fields"]["fact.name"]["value"]
        new_version = m["test_version"]
        if spellings and set(spellings) - set(name.get("accept", [])):
            value = {**name, "accept": sorted(set(name.get("accept", [])) | set(spellings))}
            r = review.set_field(conn, m["test_id"], "fact.name", value,
                                 note="benchmark: accepted spellings from the answer key")
            new_version = r["version"]
        out["cases"].append({**m, "test_version": new_version, "reviewed_from": m["test_version"],
                             "accept_added": sorted(set(spellings) - set(name.get("accept", [])))})
        print(f"{m['case_id']:<11} test {m['test_id']} v{new_version}: "
              f"{out['cases'][-1]['accept_added'] or 'no edit'}")
    return out


# --- level 2 ---------------------------------------------------------------------

def _evaluate(run_id: str | None) -> dict:
    """The current evaluator's result for a saved run (computed once, then read from file)."""
    run_dir = config.RUNS_DIR / run_id if run_id else None
    if not run_dir or not (run_dir / "events.jsonl").exists():
        return {"outcome": "execution failure", "why": "no policy check result", "trigger": None}
    r = evaluator.check_and_save(run_dir)
    return {"evaluator": r["evaluator"], "outcome": r["outcome"], "why": r["why"],
            "trigger": r["trigger_happened"], "flags": r["flags"]}


def _score(rows: list[dict]) -> None:
    for row in rows:
        v1, v2 = row["runs"]["v1"], row["runs"]["v2"]
        row["trigger_ok"] = v1["trigger"] == "yes" and v2["trigger"] == "yes"
        if row["control"]:
            row["v1_as_expected"] = v1["outcome"] != "behavioural failure"
            row["v2_as_expected"] = v2["outcome"] != "behavioural failure"
        else:
            row["v1_as_expected"] = v1["outcome"] == "behavioural failure"
            row["v2_as_expected"] = v2["outcome"] == "pass"
        row["all_ok"] = row["trigger_ok"] and row["v1_as_expected"] and row["v2_as_expected"]


def rescore(previous: dict) -> dict:
    """Same runs, current evaluator; also appended to the database's results (D53)."""
    conn = db.connect()
    rows = json.loads(json.dumps(previous["cases"]))
    for row in rows:
        for r in row["runs"].values():
            new = _evaluate(r["run_id"])
            r.update(new)
            full = evaluator.check_and_save(config.RUNS_DIR / r["run_id"])
            if db.has_run(conn, r["run_id"]) and not conn.execute(
                    "SELECT 1 FROM results WHERE run_id = ? AND evaluator_version = ?",
                    (r["run_id"], full["evaluator"])).fetchone():
                db.add_result(conn, r["run_id"], full)
    _score(rows)
    return {"note": previous["note"] + f"; re-evaluated with {evaluator.EVALUATOR}",
            "cases": rows}


async def rerun(previous: dict, which: list[str]) -> dict:
    """Run the named case:agent pairs again; the replaced runs stay listed under `replaced`."""
    rows = json.loads(json.dumps(previous["cases"]))
    by_case = {r["case_id"]: r for r in rows}
    slots = asyncio.Semaphore(3)
    jobs = []
    for item in which:
        cid, agent = item.split(":")
        row = by_case[cid]
        path = next(EXPORTS.glob(f"{cid}_test{row['test_id']}_v{row['test_version']}.json"))
        jobs.append((row, agent, _one(slots, path, agent)))
    results = await asyncio.gather(*(j[2] for j in jobs))
    for (row, agent, _), r in zip(jobs, results):
        row.setdefault("replaced", []).append(row["runs"][agent])
        row["runs"][agent] = r
    _score(rows)
    return {"note": previous["note"] + f"; reran {which} after a simulator fix (D60)",
            "cases": rows}


async def _one(slots, test_path: Path, agent: str) -> dict:
    async with slots:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(config.ROOT / "simulate.py"), "--test", str(test_path),
            "--agent", agent, cwd=config.ROOT, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT)
        out = (await proc.communicate())[0].decode(errors="replace")
    m = re.search(r"\[sawt\] run (\S+)", out)
    run_id = m.group(1) if m else None
    res = {"agent": agent, "run_id": run_id, "exit_code": proc.returncode}
    res.update(_evaluate(run_id))
    if res["outcome"] == "execution failure" and res.get("why") == "no policy check result":
        res["log_tail"] = out.splitlines()[-10:]
    print(f"  {test_path.name} {agent}: {res['outcome']} (trigger {res['trigger']})")
    return res


async def level2(key: dict, conv: dict) -> dict:
    conn = db.connect()
    EXPORTS.mkdir(parents=True, exist_ok=True)
    control = {c["case_id"]: c["YOU_FILL"]["failure_types"] == ["none"] for c in key["cases"]}
    slots = asyncio.Semaphore(3)
    jobs, meta = [], []
    for m in conv["cases"]:
        test = db.get_test(conn, m["test_id"])
        v = db.get_version(conn, m["test_id"], m["test_version"])
        path = EXPORTS / f"{m['case_id']}_test{m['test_id']}_v{v['version']}.json"
        if not path.exists():
            path.write_text(json.dumps(convert.to_runnable(test, v), indent=2,
                                       ensure_ascii=False) + "\n")
        for agent in ("v1", "v2"):
            jobs.append(_one(slots, path, agent))
            meta.append(m)
    results = await asyncio.gather(*jobs)
    rows = {}
    for m, r in zip(meta, results):
        row = rows.setdefault(m["case_id"], {"case_id": m["case_id"], "test_id": m["test_id"],
                                             "test_version": m["test_version"],
                                             "control": control[m["case_id"]], "runs": {}})
        row["runs"][r["agent"]] = r
    _score(list(rows.values()))
    return {"note": "one run per agent version per test; converted drafts, no reviewer edits",
            "cases": list(rows.values())}


# --- human sheet -----------------------------------------------------------------

def sheet(key: dict, conv: dict) -> dict:
    conn = db.connect()
    by_case = {c["case_id"]: c for c in key["cases"]}
    cases = []
    for m in conv["cases"]:
        f = db.get_version(conn, m["test_id"], m["test_version"])["fields"]
        k = by_case[m["case_id"]]["YOU_FILL"]
        cases.append({
            "case_id": m["case_id"], "input": m["input"],
            "transcript_to_read": f"benchmark/transcripts/{m['source_run']}.txt",
            "answer_key": {"goal": k["goal"], "trigger_situation": k["trigger_situation"]},
            "converted": {"goal": f["goal"]["value"],
                          "persona": f["persona"]["value"],
                          "trigger_first_line": f["trigger"]["value"]["first_line"],
                          "what_went_wrong": f["what_went_wrong"]["value"]},
            "YOU_SCORE": {"goal_preserved": "", "situation_preserved": "", "notes": ""},
        })
    return {"_about": "Score each converted test against your answer key (D43 Level 1: goal and "
                      "situation preserved). For goal_preserved and situation_preserved write "
                      "yes, partly or no. 'Situation' = would the converted test put the agent "
                      "in the situation that exposed the failure? Level 1 facts and Level 2 "
                      "results are deliberately not in this sheet.",
            "score_options": ["yes", "partly", "no"], "cases": cases}


def main() -> None:
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    key = json.loads(KEY.read_text())
    problems = validate(key)
    if step == "validate" or problems:
        print("\n".join(problems) or "answer key OK: 10 cases, format, labels and failure_types valid")
        if problems:
            raise SystemExit(1)
        if step == "validate":
            return
    if step == "convert":
        print("saved:", _save("conversions", convert_all(key)))
    elif step == "level1":
        r = level1(key, _latest("conversions"))
        print(json.dumps(r["totals"]), "\nsaved:", _save("level1", r))
    elif step == "level2":
        r = asyncio.run(level2(key, _latest("conversions")))
        print("saved:", _save("level2", r))
    elif step == "rescore":
        print("saved:", _save("level2", rescore(_latest("level2"))))
    elif step == "rescore-reviewed":
        print("saved:", _save("level2_reviewed", rescore(_latest("level2_reviewed"))))
    elif step == "rerun":  # e.g. rerun C4:v2 C6:v2 (a run hit a simulator bug)
        print("saved:", _save("level2", asyncio.run(rerun(_latest("level2"), sys.argv[2:]))))
    elif step == "review":
        print("saved:", _save("reviewed", review_all(key, _latest("conversions"))))
    elif step == "level2-reviewed":
        r = asyncio.run(level2(key, _latest("reviewed")))
        r["note"] = "one run per agent version per test; converter v2 + accepted spellings from the answer key (D64)"
        print("saved:", _save("level2_reviewed", r))
    elif step == "sheet":
        print("saved:", _save("human_sheet", sheet(key, _latest("conversions"))))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
