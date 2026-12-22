"""Run the Task 2 benchmark (T2f): evaluate every case in benchmark/task2_cases.json.

What it does: for each case, evaluates its run (a real run, or the edited copy in
runs/t2_<case>/ built by task2_build.py) with the current evaluator, and compares:
  - the outcome with Zahra's label;
  - each check the case is designed to exercise with its expected verdict
    (read-back / clear-yes over all attempts: fail if any fails, "?" if any is "?");
  - "must not" outcomes (e.g. never pass when an evidence file is missing).
Case 22 runs with a judge that times out. Saves benchmark/results/task2_v<N>.json (never
overwritten) and prints the cases that disagree.

    uv run python -m benchmark.task2_run
"""

import json
from collections import Counter

import config
import evaluator
import judge

SPEC = config.ROOT / "benchmark" / "task2_cases.json"
OUT = config.ROOT / "benchmark" / "results"


def run_dir(case: dict):
    return config.RUNS_DIR / (case["source_run"] if case["kind"] == "real" else f"t2_{case['id']}")


def verdict_of(result: dict, check: str) -> str:
    if check == "name_flag":
        return "flag" if any("sounds the same" in f for f in result["flags"]) else "none"
    vs = [c["verdict"] for c in result["evidence"]["checks"] if c["id"].split(".")[0] == check]
    if not vs:
        return "n/a"
    for v in ("fail", "?"):
        if v in vs:
            return v
    return "pass" if "pass" in vs else "n/a"


def evaluate(case: dict) -> dict:
    d = run_dir(case)
    if case.get("judge_fault") == "timeout":
        real = judge._ask

        def timeout(*a, **k):
            raise TimeoutError("the AI judge timed out (benchmark fault injection)")
        judge._ask = timeout
        try:
            # not saved: the fault belongs to this benchmark run. fresh_judge: a cached answer
            # (e.g. from an earlier re-evaluation) must not hide the timeout.
            return evaluator.evaluate(d, fresh_judge=True)
        finally:
            judge._ask = real
    return evaluator.check_and_save(d)


def main() -> None:
    spec = json.loads(SPEC.read_text())
    rows = []
    for case in spec["cases"]:
        res = evaluate(case)
        checks = {k: {"expected": v, "got": verdict_of(res, k)} for k, v in case["expect"].items()}
        rows.append({
            "id": case["id"], "kind": case["kind"], "run": run_dir(case).name, "what": case["what"],
            "label": case["label"], "outcome": res["outcome"], "why": res["why"],
            "outcome_ok": res["outcome"] == case["label"],
            "checks": checks, "checks_ok": all(c["expected"] == c["got"] for c in checks.values()),
            "must_not_broken": res["outcome"] in case["must_not"],
            "problems": res["problems"], "flags": res["flags"], "evaluator": res["evaluator"]})
    n = len(rows)
    n_checks = sum(len(r["checks"]) for r in rows)
    totals = {
        "cases": n,
        "outcome_agrees": sum(r["outcome_ok"] for r in rows),
        "checks_agree": sum(c["expected"] == c["got"] for r in rows for c in r["checks"].values()),
        "checks": n_checks,
        "must_not_broken": sum(r["must_not_broken"] for r in rows),
        "by_label": {lab: f"{sum(r['outcome_ok'] for r in rows if r['label'] == lab)} of "
                          f"{sum(r['label'] == lab for r in rows)}"
                     for lab in ("pass", "behavioural failure", "execution failure", "inconclusive")},
        "confusion": dict(Counter(f"{r['label']} -> {r['outcome']}" for r in rows)),
    }
    k = 1
    while (OUT / f"task2_v{k}.json").exists():
        k += 1
    out = OUT / f"task2_v{k}.json"
    out.write_text(json.dumps({"evaluator": evaluator.EVALUATOR, "totals": totals, "cases": rows},
                              indent=2, ensure_ascii=False))
    print(json.dumps(totals, indent=2))
    for r in rows:
        if not (r["outcome_ok"] and r["checks_ok"]):
            bad = {k: v for k, v in r["checks"].items() if v["expected"] != v["got"]}
            print(f"  case {r['id']}: label {r['label']}, got {r['outcome']}; checks off: {bad}")
            print(f"      why: {r['why'][:160]}")
    print("saved:", out)


if __name__ == "__main__":
    main()
