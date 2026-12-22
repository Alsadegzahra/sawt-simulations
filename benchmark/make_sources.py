"""Generate the benchmark's source conversations (D43, D44): the source caller calls an agent
version once per run, for each scenario in scenarios.json.

    uv run python benchmark/make_sources.py --agent v1 --runs 3            all scenarios
    uv run python benchmark/make_sources.py --agent v1 --runs 3 --scenario fully_booked

Each run is a normal run folder in runs/ (mode "benchmark_source"), then labelled by
label_sources.py.
"""

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import voice  # noqa: E402
from agent import agent_settings  # noqa: E402
from benchmark.source_caller import SOURCE_CALLER_VOICE, SourceCaller, instructions  # noqa: E402
from recorder import RunRecorder  # noqa: E402
from simulate import run_call  # noqa: E402

HERE = Path(__file__).parent
STOP_RULE = {"end_call_tool": True, "max_turns": 10, "time_limit_s": 180}


async def one_run(scenario: dict, version: str, mock_today: str) -> Path:
    config.MOCK_TODAY = date.fromisoformat(mock_today)
    recorder = RunRecorder(f"src_{scenario['id']}_{version}", {
        "mode": "benchmark_source",
        "scenario_id": scenario["id"],
        "brief": scenario["brief"],
        "agent": agent_settings(version),
        "source_caller": {"instructions": instructions(scenario["brief"]),
                          **voice.voice_settings(SOURCE_CALLER_VOICE)},
        "stop_rule": STOP_RULE,
    })
    reason = await run_call(
        recorder, version,
        make_caller=lambda log, stop: SourceCaller(scenario["brief"], log, on_end_call=stop),
        caller_side="source_caller", caller_voice=SOURCE_CALLER_VOICE, stop_rule=STOP_RULE)
    print(f"[sawt] {scenario['id']}: ended ({reason}) -> {recorder.dir}")
    return recorder.dir


def main() -> None:
    p = argparse.ArgumentParser(description="Generate benchmark source conversations.")
    p.add_argument("--agent", required=True, choices=config.VERSIONS)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--scenario", help="only this scenario id")
    a = p.parse_args()
    spec = json.loads((HERE / "scenarios.json").read_text())
    for sc in spec["scenarios"]:
        if a.scenario and sc["id"] != a.scenario:
            continue
        for _ in range(a.runs):
            asyncio.run(one_run(sc, a.agent, spec["mock_today"]))


if __name__ == "__main__":
    main()
