"""Score the held-out runs (D81) with the frozen evaluator, after Zahra's blind labels.

What it does:
  1. checks that the evaluator files are exactly the frozen ones (sha256 recorded in D81) and
     stops if any differs;
  2. checks that every run is labelled in benchmark/heldout/labels_v1.json;
  3. only then opens the key (data/exports/heldout_key_v1.json), runs the trigger check and
     evaluator v9 on each run (saved next to the run, as for any run), and compares the outcome
     with the label;
  4. saves benchmark/results/heldout_v<N>.json: x of 12 with a Wilson 95% interval, every
     disagreement with the evaluator's reasons, and the key (the blind ids can now be revealed).

    uv run python -m benchmark.heldout_score
"""

import hashlib
import json

import compare
import config
import evaluator
import trigger_check

FROZEN = {"evaluator.py": "f6d8078ca154836a", "judge.py": "b4c1902b221f5959",
          "parse_facts.py": "e494ff02b9e17c13", "trigger_check.py": "060035af22d9ed36",
          "convert.py": "fb0470c960ae09d4"}
LABELS = config.ROOT / "benchmark" / "heldout" / "labels_v1.json"
KEY = config.ROOT / "data" / "exports" / "heldout_key_v1.json"
OUT = config.ROOT / "benchmark" / "results"


def main() -> None:
    for f, want in FROZEN.items():
        got = hashlib.sha256((config.ROOT / f).read_bytes()).hexdigest()[:16]
        if got != want:
            raise SystemExit(f"{f} changed since the freeze (D81): {got} != {want}; not scoring")
    labels = json.loads(LABELS.read_text())["labels"]
    if any(not l["outcome"] for l in labels.values()):
        raise SystemExit("not every run is labelled yet")
    key = json.loads(KEY.read_text())
    rows = []
    for bid, lab in labels.items():
        run_dir = config.RUNS_DIR / key[bid]
        trigger_check.check_and_save(run_dir)
        res = evaluator.check_and_save(run_dir)
        rows.append({"id": bid, "run": key[bid], "agent": key[bid].rsplit("_", 1)[-1],
                     "label": lab["outcome"], "label_reason": lab["reason"],
                     "outcome": res["outcome"], "agrees": res["outcome"] == lab["outcome"],
                     "why": res["why"], "problems": res["problems"], "flags": res["flags"],
                     "evaluator": res["evaluator"], "judge_version": res.get("judge_version")})
    x, n = sum(r["agrees"] for r in rows), len(rows)
    lo, hi = compare.wilson(x, n)
    totals = {"agree": f"{x} of {n}", "wilson_95": [round(lo, 3), round(hi, 3)],
              "labels": {o: sum(r["label"] == o for r in rows) for o in
                         ("pass", "behavioural failure", "execution failure", "inconclusive")},
              "outcomes": {o: sum(r["outcome"] == o for r in rows) for o in
                           ("pass", "behavioural failure", "execution failure", "inconclusive")}}
    k = 1
    while (OUT / f"heldout_v{k}.json").exists():
        k += 1
    out = OUT / f"heldout_v{k}.json"
    out.write_text(json.dumps({"evaluator": evaluator.EVALUATOR, "frozen": FROZEN, "totals": totals,
                               "key": key, "runs": rows}, indent=2, ensure_ascii=False))
    print(json.dumps(totals, indent=2))
    for r in rows:
        if not r["agrees"]:
            print(f"  {r['id']} ({r['agent']}): label {r['label']}, evaluator {r['outcome']}: {r['why'][:200]}")
    print("saved:", out)


if __name__ == "__main__":
    main()
