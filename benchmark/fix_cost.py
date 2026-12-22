"""What the v2 fix costs the caller (gap 7, D83): v1 vs v2 from saved timestamps only.

What it does: no new calls. For two sets of saved runs it measures, per run:
  - call length (seconds, start to end of the call);
  - agent and caller turns, and the agent's words;
  - trigger -> agent's next line: from the agent hearing the trigger to the end of its next
    line (in v2 this is usually the read-back; the "slow read-back" known issue);
  - trigger -> booking: from the agent hearing the trigger to the first successful
    create_booking.
Sets: (1) the main test, test version 4, 5 runs on v1 and 5 on v2 (the demo comparison);
(2) the Task 1 benchmark after review (level2_reviewed_v3.json), one v1 and one v2 run per
case, paired by case. Prints medians and saves benchmark/results/fix_cost_v<N>.json.

Cost in money is an estimate: only 2 runs have usage data (D74), so it is scaled from call
length, using the one complete usage record (about $0.045 for a 131 s call).

    uv run python -m benchmark.fix_cost
"""

import json
from statistics import median

import config
import convert

OUT = config.ROOT / "benchmark" / "results"
MAIN = {"v1": ["2026-12-22T18-59-35_no_confirm_before_booking_v1",
               "2026-12-22T18-59-35_no_confirm_before_booking_v1_2",
               "2026-12-22T18-59-35_no_confirm_before_booking_v1_3",
               "2026-12-22T19-00-41_no_confirm_before_booking_v1",
               "2026-12-22T19-00-41_no_confirm_before_booking_v1_2"],
        "v2": ["2026-12-22T19-00-42_no_confirm_before_booking_v2",
               "2026-12-22T19-01-33_no_confirm_before_booking_v2",
               "2026-12-22T19-01-45_no_confirm_before_booking_v2",
               "2026-12-22T19-02-12_no_confirm_before_booking_v2",
               "2026-12-22T19-02-55_no_confirm_before_booking_v2"]}
USD_PER_S = 0.045 / 131  # estimate, from the two-table run's usage record


def measure(run_id: str) -> dict:
    d = config.RUNS_DIR / run_id
    events = [json.loads(l) for l in (d / "events.jsonl").read_text().splitlines()]
    _, ev = convert.load_run(d)
    agent = [x for x in ev["said"] if x["speaker"] == "agent"]
    caller = [x for x in ev["said"] if x["speaker"] == "caller"]
    heard = ev.get("heard_by_agent") or caller
    trig = heard[0]["t"] if heard else None
    nxt = next((x["t"] for x in agent if trig is not None and x["t"] > trig), None)
    booked = next((c["t"] for c in ev["tool_calls"] if c["name"] == "create_booking"
                   and isinstance(c.get("result"), dict)), None)
    length = max(e["t"] for e in events)
    return {"run": run_id, "call_s": round(length, 1), "agent_turns": len(agent),
            "caller_turns": len(caller), "agent_words": sum(len(x["text"].split()) for x in agent),
            "trigger_to_next_line_s": round(nxt - trig, 1) if nxt and trig is not None else None,
            "trigger_to_booking_s": round(booked - trig, 1) if booked and trig is not None else None}


def summary(rows: list[dict]) -> dict:
    out = {"runs": len(rows)}
    for k in ("call_s", "agent_turns", "agent_words", "trigger_to_next_line_s",
              "trigger_to_booking_s"):
        vs = [r[k] for r in rows if r[k] is not None]
        out[k] = round(median(vs), 1) if vs else None
        out[k + "_n"] = len(vs)
    out["est_usd_per_call"] = round(out["call_s"] * USD_PER_S, 3) if out["call_s"] else None
    return out


def main() -> None:
    report = {"main_test_v4": {v: summary([measure(r) for r in ids]) for v, ids in MAIN.items()}}
    l2 = json.loads((OUT / "level2_reviewed_v3.json").read_text())["cases"]
    pairs = [(c["case_id"], c["runs"]["v1"]["run_id"], c["runs"]["v2"]["run_id"]) for c in l2
             if all(c["runs"].get(v, {}).get("run_id") for v in ("v1", "v2"))]
    m = {cid: (measure(a), measure(b)) for cid, a, b in pairs}
    report["task1_after_review"] = {
        "v1": summary([a for a, _ in m.values()]), "v2": summary([b for _, b in m.values()]),
        "v2_longer_calls": f"{sum(b['call_s'] > a['call_s'] for a, b in m.values())} of {len(m)}",
        "median_extra_call_s": round(median(b["call_s"] - a["call_s"] for a, b in m.values()), 1)}
    report["per_run"] = {"main_test_v4": {v: [measure(r) for r in ids] for v, ids in MAIN.items()},
                         "task1_after_review": {cid: {"v1": a, "v2": b} for cid, (a, b) in m.items()}}
    k = 1
    while (OUT / f"fix_cost_v{k}.json").exists():
        k += 1
    out = OUT / f"fix_cost_v{k}.json"
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "per_run"}, indent=2))
    print("saved:", out)


if __name__ == "__main__":
    main()
