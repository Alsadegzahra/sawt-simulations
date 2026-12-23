"""Re-evaluate saved simulation runs with the current trigger check and evaluator (D3).

What it does: for every runs/<id>/ that has a test.json (a simulation), runs the current
trigger check and evaluator (v5 since D66) from the saved record only, saves their versioned files next
to the older ones (never overwritten, D28), and appends the new result to SQLite when the run
is linked there. Prints every run whose outcome changed.

    uv run python -m scripts.reevaluate
"""

import json

import config
import db
import evaluator
import trigger_check


def _versions(run_dir, stem):
    files = sorted(run_dir.glob(f"{stem}_v*.json"), key=lambda p: int(p.stem.rsplit("v", 1)[1]))
    return [json.loads(f.read_text()) for f in files]


def main() -> None:
    conn = db.connect()
    changed, total = [], 0
    for run_dir in sorted(config.RUNS_DIR.glob("*")):
        if not (run_dir / "test.json").exists() or not (run_dir / "events.jsonl").exists():
            continue
        if run_dir.name.startswith("t2_"):
            continue  # Task 2 benchmark copies: only benchmark/task2_run.py evaluates them
        meta = json.loads((run_dir / "meta.json").read_text())
        if meta.get("end_reason") is None:
            continue
        total += 1
        before = _versions(run_dir, "policy_check") + _versions(run_dir, "evaluation")
        trigger_check.check_and_save(run_dir)
        result = evaluator.check_and_save(run_dir)
        if db.has_run(conn, meta["run_id"]) and not conn.execute(
                "SELECT 1 FROM results WHERE run_id = ? AND evaluator_version = ?",
                (meta["run_id"], result["evaluator"])).fetchone():
            db.add_result(conn, meta["run_id"], result)
        earlier = [b for b in before if b.get("evaluator") != result["evaluator"]]
        old = earlier[-1]["outcome"] if earlier else None
        if old and old != result["outcome"]:
            changed.append((meta["run_id"], meta["agent"]["version"], old, result["outcome"]))
    print(f"re-evaluated {total} simulation runs with {evaluator.EVALUATOR}")
    for c in changed:
        print(f"  changed: {c[0]} ({c[1]}): {c[2]} -> {c[3]}")


if __name__ == "__main__":
    main()
