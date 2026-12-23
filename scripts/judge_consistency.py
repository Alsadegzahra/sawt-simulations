"""Judge consistency (T2e evaluator health, D74): ask the AI judge every saved question again.

What it does: for every run folder with cached judge answers (runs/<id>/judge_v<N>.json, this judge's model only), asks
the same questions again with fresh=True (nothing is overwritten), and counts how often the
answer is the same. Saves data/judge_consistency.json for the dashboards.

    uv run python -m scripts.judge_consistency
"""

import json
from datetime import datetime, timezone

import config
import judge


def main() -> None:
    same, differ, n = 0, [], 0
    for f in sorted(config.RUNS_DIR.glob("*/judge_v[0-9]*.json")):
        for key, old in json.loads(f.read_text()).items():
            if old.get("model", judge.JUDGE_MODEL) != judge.JUDGE_MODEL:
                continue  # planted or another model's answer: not this judge's consistency
            system, answers = {
                "clear_yes": (judge.YES_SYSTEM, ["yes", "no", "unsure"]),
                "replacement": (judge.REPLACE_SYSTEM, ["replacement", "addition", "unsure"]),
                "drift": (judge.DRIFT_SYSTEM, ["drift", "in_role", "unsure"]),
            }[old["kind"]]
            new = judge._ask(system, old["input"], answers)
            n += 1
            if new["answer"] == old["answer"]:
                same += 1
            else:
                differ.append({"run_id": f.parent.name, "kind": old["kind"], "input": old["input"],
                               "first": old["answer"], "again": new["answer"]})
    out = {"n": n, "same": same, "differ": differ, "model": judge.JUDGE_MODEL,
           "temperature": judge.JUDGE_TEMPERATURE,
           "when": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    (config.ROOT / "data" / "judge_consistency.json").write_text(json.dumps(out, indent=2))
    print(f"{same} of {n} judge answers the same when asked again")
    for d in differ:
        print(f"  {d['run_id']} {d['kind']}: {d['first']} -> {d['again']}")


if __name__ == "__main__":
    main()
