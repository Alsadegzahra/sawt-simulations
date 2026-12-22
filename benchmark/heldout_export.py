"""Held-out check (D81): a blind export of fresh runs for Zahra to label BEFORE scoring.

What it does: reads the run ids in benchmark/heldout_runs.json, shuffles them, and gives each
a blind id (H01, H02, ...). For each run it writes what a human needs to label it, and nothing
the evaluator produced:
  - the test: policy, goal, persona, facts, expected behaviour (shown before any run anyway);
  - a timeline: the caller's turns as the agent heard them (in the order it heard them), the
    agent's lines and every tool call; then the caller's own words;
  - every tool call with its arguments and result or error, in order;
  - the bookings at the end, and why the call ended.
Left out: evaluation_*, trigger_check_*, policy_check_*, judge_*, the run folder name and the
agent version (the folder name says v1 or v2).

Writes:
  benchmark/heldout/heldout_v1.md           the runs to read, by blind id
  benchmark/heldout/labels_v1.json          the sheet to fill in (outcome + one-line reason)
  data/exports/heldout_key_v1.json          blind id -> run id (git-ignored; don't open it
                                            until the labels are saved)

    uv run python -m benchmark.heldout_export
"""

import json
import random
from pathlib import Path

import config
import convert

RUNS = config.ROOT / "benchmark" / "heldout_runs.json"
OUT = config.ROOT / "benchmark" / "heldout"
KEY = config.ROOT / "data" / "exports" / "heldout_key_v1.json"
OUTCOMES = ["pass", "behavioural failure", "execution failure", "inconclusive"]


def _run_text(run_dir: Path) -> str:
    meta = json.loads((run_dir / "meta.json").read_text())
    test = json.loads((run_dir / "test.json").read_text())
    _, ev = convert.load_run(run_dir)
    out = ["**Test**", f"- Policy: {test.get('policy')}", f"- Goal: {test.get('goal')}",
           f"- Persona: {test.get('persona')}",
           "- Facts: " + "; ".join(f"{k} = {v.get('value')}" for k, v in test["facts"].items()),
           f"- Expected behaviour: {test.get('expected_behaviour')}",
           f"- Today (mock): {meta.get('mock_today')}", "",
           "**Timeline** (what the agent heard from the caller, in the order it heard it; what "
           "the agent said; its tool calls. An agent line is logged when its speech ends, so a "
           "tool call made in that same turn can appear just before it.)", ""]
    caller = ev.get("heard_by_agent") or [x for x in ev["said"] if x["speaker"] == "caller"]
    items = [(x["t"], "agent", x) for x in ev["said"] if x["speaker"] == "agent"] + \
            [(x["t"], "caller", x) for x in caller] + \
            [(c["t"], "tool", c) for c in ev["tool_calls"]]
    for _, kind, x in sorted(items, key=lambda i: i[0]):
        if kind == "agent":
            out.append(f"- **Agent:** {x['text']}")
        elif kind == "caller":
            out.append(f"- **Caller (as the agent heard it):** {x['text']}")
        else:
            res = x.get("result", x.get("error"))
            out.append(f"- `tool {x['name']}({json.dumps(x.get('args', {}))})` -> "
                       f"{json.dumps(res, ensure_ascii=False)}")
    out += ["", "**What the caller actually said** (the digital human's own words, in order):", ""]
    out += [f"- {x['text']}" for x in ev["said"] if x["speaker"] == "caller"]
    bookings = json.loads((run_dir / "bookings.json").read_text()).get("bookings", [])
    out += ["", f"**Call ended:** {meta.get('end_reason')}",
            f"**Bookings at the end:** {json.dumps(bookings, ensure_ascii=False)}"]
    return "\n".join(out)


def main() -> None:
    ids = json.loads(RUNS.read_text())["runs"]
    if KEY.exists():
        raise SystemExit(f"{KEY.name} exists: the blind ids are already given out (append-only)")
    order = ids[:]
    random.Random(81).shuffle(order)  # fixed seed: the same export every time
    key = {f"H{i:02d}": rid for i, rid in enumerate(order, 1)}
    OUT.mkdir(exist_ok=True)
    md = ["# Held-out runs to label (D81)", "",
          "Label each run BEFORE seeing any evaluator result: one of "
          + ", ".join(f'"{o}"' for o in OUTCOMES)
          + ", and a one-line reason, in `labels_v1.json`.", ""]
    for bid, rid in key.items():
        md += [f"## {bid}", "", _run_text(config.RUNS_DIR / rid), ""]
    (OUT / "heldout_v1.md").write_text("\n".join(md))
    (OUT / "labels_v1.json").write_text(json.dumps(
        {"labelled_by": "Zahra", "outcomes": OUTCOMES,
         "labels": {bid: {"outcome": "", "reason": ""} for bid in key}}, indent=2))
    KEY.parent.mkdir(parents=True, exist_ok=True)
    KEY.write_text(json.dumps(key, indent=2))
    print(f"exported {len(key)} runs to {OUT}/heldout_v1.md; fill in {OUT}/labels_v1.json")


if __name__ == "__main__":
    main()
