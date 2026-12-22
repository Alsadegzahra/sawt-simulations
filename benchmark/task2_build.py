"""Build the Task 2 benchmark cases (T2f) from benchmark/task2_cases.json. Evaluates nothing.

What it does: a "real" case points at a saved run as it is. An "edited" case copies a real run
to runs/t2_<case>/ and changes it only by code:
  - text edits: on a given events.jsonl line, replace an exact piece of text with another
    (the build stops if that text isn't on that line). One spoken turn is stored in 2-4
    lines (what was said, what the other side's speech-to-text heard, the turn it received),
    so an utterance edit lists each of those lines;
  - fault injections: keep only lines 1..N, replace a line with another event, insert copies
    of existing lines (an extra create_booking), change a meta field, empty or delete a file,
    plant a judge answer in the copy's judge cache.
Evaluation files of the original are not copied, so the copy is evaluated fresh.

    uv run python -m benchmark.task2_build          build every decided case
"""

import hashlib
import json
import shutil
import sys

import config
import judge

SPEC = config.ROOT / "benchmark" / "task2_cases.json"
SKIP = ("evaluation_", "policy_check_", "trigger_check_", "judge_", "process.log")


def _replace_in(event: dict, old: str, new: str) -> bool:
    for field in ("text", "args", "result"):
        if field not in event:
            continue
        v = event[field]
        if isinstance(v, str) and old in v:
            event[field] = v.replace(old, new)
            return True
        if isinstance(v, dict):
            raw = json.dumps(v, ensure_ascii=False)
            if old in raw:
                event[field] = json.loads(raw.replace(old, new))
                return True
    return False


def build(case: dict) -> str:
    src = config.RUNS_DIR / case["source_run"]
    dst = config.RUNS_DIR / f"t2_{case['id']}"
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir()
    for f in src.iterdir():
        if f.is_file() and not f.name.startswith(SKIP):
            shutil.copy(f, dst / f.name)
    lines = (dst / "events.jsonl").read_text().splitlines()
    events = [json.loads(l) for l in lines]
    for e in case.get("edits", []):
        ev = events[e["line"] - 1]
        if not _replace_in(ev, e["old"], e["new"]):
            raise SystemExit(f"case {case['id']}: line {e['line']} has no {e['old']!r}")
    inj = case.get("inject", {})
    if "replace_event" in inj:
        for n, new in inj["replace_event"].items():
            old = events[int(n) - 1]
            events[int(n) - 1] = {**{k: old[k] for k in ("t", "at", "side", "name", "call_id")
                                     if k in old}, **new}
    if "insert_after" in inj:  # copies of existing lines, e.g. an extra create_booking (case 34)
        for n, specs in sorted(inj["insert_after"].items(), key=lambda kv: -int(kv[0])):
            new_events = []
            for k, sp in enumerate(specs, 1):
                e = json.loads(json.dumps(events[sp["copy_line"] - 1]))
                e.update(sp.get("set", {}), t=events[int(n) - 1]["t"] + 0.01 * k)
                if isinstance(e.get("result"), dict):
                    e["result"].update(sp.get("result_set", {}))
                new_events.append(e)
            events[int(n):int(n)] = new_events
    if "keep_lines" in inj:
        events = events[:inj["keep_lines"]]
    for k, extra in enumerate(inj.get("append_events", []), 1):
        last = events[-1]
        events.append({"t": last["t"] + 0.5, "at": last["at"], **extra})
    (dst / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    meta = json.loads((dst / "meta.json").read_text())
    meta.update(run_id=dst.name, t2_case=case["id"], t2_source_run=case["source_run"],
                **inj.get("meta", {}))
    (dst / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    if "insert_after" in inj:  # inserted bookings are in the final bookings too
        b = json.loads((dst / "bookings.json").read_text())
        ids = {x["booking_id"] for x in b["bookings"]}
        b["bookings"] += [dict(e["result"]) for e in events if e["type"] == "tool_result"
                          and e.get("name") == "create_booking" and isinstance(e.get("result"), dict)
                          and e["result"].get("booking_id") not in ids]
        (dst / "bookings.json").write_text(json.dumps(b, indent=2))
    if inj.get("empty_bookings"):
        (dst / "bookings.json").write_text(json.dumps({"bookings": []}))
    for f in inj.get("delete_files", []):
        (dst / f).unlink()
    if "judge_cache" in inj:  # plant a broken judge answer for the first clear-yes question
        q = inj["judge_cache"]
        rb, reply = events[q["read_back_line"] - 1]["text"], events[q["reply_line"] - 1]["text"]
        user = f'Agent\'s read-back: "{rb}"\nCaller\'s reply: "{reply}"'
        key = hashlib.sha256(f"clear_yes\n{judge.YES_SYSTEM}\n{user}".encode()).hexdigest()[:16]
        (dst / f"judge_v{judge.JUDGE_VERSION}.json").write_text(json.dumps(
            {key: {"kind": "clear_yes", "input": user, "model": "planted", **q["answer"]}}, indent=2))
    return dst.name


def main() -> None:
    spec = json.loads(SPEC.read_text())
    built = []
    for case in spec["cases"]:
        if case["kind"] == "edited" and case.get("status") != "proposed":
            built.append(build(case))
        elif case["kind"] == "real" and not (config.RUNS_DIR / case["source_run"]).exists():
            raise SystemExit(f"case {case['id']}: run {case['source_run']} is missing")
    print(f"built {len(built)} edited cases: {', '.join(built)}")


if __name__ == "__main__":
    sys.exit(main())
