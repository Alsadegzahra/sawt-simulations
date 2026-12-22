"""Does every concerning result lead to its evidence? (gap 9, D84)

What it does: for every simulation run in benchmark/evidence_runs.txt plus the Task 2
benchmark's edited copies (runs/t2_*), takes the newest saved evaluation and, if it isn't a
pass, opens the run's result page (/runs/<id>) through the website's own code, and checks:
  1. the page loads;
  2. the main check (the one that decided the outcome) points at a moment: a quote, a tool
     call or a turn;
  3. that moment is on the page: the timeline has a row with that anchor, the main check
     links to it, and the row is highlighted for that check;
  4. a quote, if any, is in the transcript (what was said or heard).
Some main checks have no moment by design (e.g. a missing evidence file, or "no booking was
made"); they are counted apart, not as passes or misses.
Saves benchmark/results/evidence_links_v<N>.json.

    uv run python -m benchmark.evidence_links
"""

import json
import re

from fastapi.testclient import TestClient

import config
from web import app as webapp

OUT = config.ROOT / "benchmark" / "results"


def _runs() -> list[str]:
    names = [l for l in (config.ROOT / "benchmark" / "evidence_runs.txt").read_text().splitlines()
             if l and not l.startswith("#")]
    names += sorted(p.name for p in config.RUNS_DIR.glob("t2_*"))
    return [n for n in names if (config.RUNS_DIR / n / "test.json").exists()]


def _newest(run_dir):
    saved = sorted(run_dir.glob("evaluation_v*.json"), key=lambda p: int(p.stem.rsplit("v", 1)[1]))
    return json.loads(saved[-1].read_text()) if saved else None


def main() -> None:
    client = TestClient(webapp.app)
    rows = []
    for name in _runs():
        d = config.RUNS_DIR / name
        res = _newest(d)
        if not res or res["outcome"] == "pass":
            continue
        row = {"run": name, "outcome": res["outcome"], "main_check": res["evidence"]["main_check"]}
        page = client.get(f"/runs/{name}")
        row["page_loads"] = page.status_code == 200
        main = next((c for c in res["evidence"]["checks"] if c["id"] == row["main_check"]), None)
        ev = (main or {}).get("evidence", {})
        row["has_moment"] = bool(ev.get("quote") or ev.get("tool_call") or ev.get("turn"))
        if row["page_loads"] and main and row["has_moment"]:
            events = [json.loads(l) for l in (d / "events.jsonl").read_text().splitlines()]
            checks = json.loads(json.dumps(res["evidence"]["checks"]))
            webapp._timeline(events, checks)
            anchor = next((c.get("anchor") for c in checks if c["id"] == main["id"]), None)
            html = page.text
            row["anchor"] = anchor
            row["on_page"] = bool(anchor) and f'id="{anchor}"' in html and f'href="#{anchor}"' in html
            row["highlighted"] = bool(anchor) and re.search(
                rf'<tr id="{re.escape(anchor)}" class="used', html) is not None
            if ev.get("quote"):
                said = " ".join(e.get("text", "") for e in events if e["type"] in ("said", "stt_heard", "heard_turn"))
                norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
                row["quote_in_transcript"] = norm(ev["quote"]) in norm(said)
        rows.append(row)
    with_moment = [r for r in rows if r["has_moment"]]
    totals = {
        "results_checked": len(rows),
        "pages_load": f"{sum(r['page_loads'] for r in rows)} of {len(rows)}",
        "main_check_points_at_a_moment": f"{len(with_moment)} of {len(rows)}",
        "moment_on_page_and_linked": f"{sum(bool(r.get('on_page')) for r in with_moment)} of {len(with_moment)}",
        "moment_highlighted": f"{sum(bool(r.get('highlighted')) for r in with_moment)} of {len(with_moment)}",
        "quotes_in_transcript": f"{sum(bool(r.get('quote_in_transcript')) for r in with_moment if 'quote_in_transcript' in r)}"
                                f" of {sum('quote_in_transcript' in r for r in with_moment)}",
        "no_moment_by_main_check": dict(sorted(
            {c: sum(1 for r in rows if not r["has_moment"] and r["main_check"] == c)
             for c in {r["main_check"] for r in rows if not r["has_moment"]}}.items())),
    }
    k = 1
    while (OUT / f"evidence_links_v{k}.json").exists():
        k += 1
    out = OUT / f"evidence_links_v{k}.json"
    out.write_text(json.dumps({"totals": totals, "rows": rows}, indent=2))
    print(json.dumps(totals, indent=2))
    for r in rows:
        if not r["page_loads"] or (r["has_moment"] and not (r.get("on_page") and r.get("highlighted"))):
            print("  miss:", r)
    print("saved:", out)


if __name__ == "__main__":
    main()
