"""Write each benchmark source run as a plain, readable transcript.

What it does: reads runs/<id>/events.jsonl and writes benchmark/transcripts/<id>.txt with
what each side *said* (not what the other side's STT heard) plus the agent's tool calls.
These are for the user to read while filling the answer key, and are the input text for
the "pasted transcript" cases. Nothing is converted. Existing files are never overwritten.

Run:  uv run python -m benchmark.write_transcripts
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
OUT = Path(__file__).resolve().parent / "transcripts"
SPEAKER = {"agent": "Agent", "source_caller": "Caller"}


def transcript(run_dir: Path) -> str:
    lines = []
    for raw in (run_dir / "events.jsonl").read_text().splitlines():
        e = json.loads(raw)
        if e["type"] == "said" and e["side"] in SPEAKER:
            lines.append(f"{SPEAKER[e['side']]}: {e['text']}")
        elif e["type"] == "tool_call" and e["side"] == "agent":
            args = e.get("args") or e.get("arguments") or {}
            lines.append(f"[agent tool call: {e.get('name')}({json.dumps(args)})]")
    return "\n".join(lines) + "\n"


def main():
    OUT.mkdir(exist_ok=True)
    for run_dir in sorted(RUNS.glob("*_src_*")):
        out = OUT / f"{run_dir.name}.txt"
        if out.exists():
            print("exists, kept:", out.name)
            continue
        out.write_text(transcript(run_dir))
        print("wrote:", out.name)


if __name__ == "__main__":
    main()
