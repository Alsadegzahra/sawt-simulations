"""Run engine for the website (D47): one simulate.py subprocess per run, up to 3 at once.

What it does: start_batch() exports the test version to data/exports/ and queues one job per
(agent version x repeat). Each job runs `simulate.py` as its own process, so a crashed call
can't take the website down and each run gets its own mock date. simulate.py saves the run
record and links the run and its result in SQLite. If the process dies before that, the
engine records the run here with an "execution failure" result. The process output is saved
next to the evidence as runs/<run_id>/process.log.

Job status: queued -> in call -> done / failed. Batches live in memory: after a restart the
runs and results are still in SQLite and runs/, only the live view is gone.
"""

import asyncio
import json
import os
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import config
import convert
import db
import policy_check

MAX_PARALLEL = 3
EXPORTS = config.ROOT / "data" / "exports"
_slots: asyncio.Semaphore | None = None
BATCHES: dict[str, "Batch"] = {}


@dataclass
class Job:
    agent: str
    mode: str
    variant_id: str | None
    status: str = "queued"
    run_id: str | None = None
    outcome: str | None = None
    why: str | None = None
    error: str | None = None


@dataclass
class Batch:
    id: str
    test_id: int
    test_version: int
    jobs: list[Job] = field(default_factory=list)
    tasks: list = field(default_factory=list)

    @property
    def finished(self) -> bool:
        return all(j.status in ("done", "failed") for j in self.jobs)


def export(conn, test_id: int) -> tuple[Path, dict]:
    test, version = db.get_test(conn, test_id), db.latest_version(conn, test_id)
    if version["status"] != "ready":
        raise ValueError(f"test {test_id} v{version['version']} is a draft; mark it ready first")
    runnable = convert.to_runnable(test, version)
    EXPORTS.mkdir(parents=True, exist_ok=True)
    path = EXPORTS / f"test{test_id}_v{version['version']}.json"
    if not path.exists():  # the same test version always exports the same file
        path.write_text(json.dumps(runnable, indent=2, ensure_ascii=False) + "\n")
    return path, version


def start_batch(conn, test_id: int, agents: list[str], mode: str, variant_id: str | None,
                repeats: int) -> Batch:
    global _slots
    if _slots is None:
        _slots = asyncio.Semaphore(MAX_PARALLEL)
    path, version = export(conn, test_id)
    batch = Batch(uuid.uuid4().hex[:8], test_id, version["version"])
    for agent in agents:
        for _ in range(repeats):
            batch.jobs.append(Job(agent, mode, variant_id))
    BATCHES[batch.id] = batch
    batch.tasks = [asyncio.create_task(_run_job(j, path)) for j in batch.jobs]
    return batch


async def _run_job(job: Job, test_path: Path) -> None:
    async with _slots:
        job.status = "in call"
        cmd = [sys.executable, str(config.ROOT / "simulate.py"), "--test", str(test_path),
               "--agent", job.agent, "--mode", job.mode]
        if job.variant_id:
            cmd += ["--variant", job.variant_id]
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=config.ROOT, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, env={**os.environ, "PYTHONUNBUFFERED": "1"})
        lines = []
        async for raw in proc.stdout:
            line = raw.decode(errors="replace").rstrip()
            lines.append(line)
            m = re.match(r"\[sawt\] run (\S+)", line)
            if m and not job.run_id:
                job.run_id = m.group(1)
        code = await proc.wait()
        _finish(job, code, lines)


def _finish(job: Job, code: int, lines: list[str]) -> None:
    run_dir = config.RUNS_DIR / job.run_id if job.run_id else None
    if run_dir and run_dir.exists():
        (run_dir / "process.log").write_text("\n".join(lines) + "\n")
    conn = db.connect()
    if run_dir and (run_dir / "meta.json").exists() and not db.has_run(conn, job.run_id):
        # simulate.py died before linking the run: record it, with an execution failure
        meta = json.loads((run_dir / "meta.json").read_text())
        meta.setdefault("end_reason", f"process exited with code {code}")
        try:
            db.add_run(conn, meta)
            result = policy_check.outcome(run_dir) if (run_dir / "events.jsonl").exists() else None
        except Exception as e:  # keep the website alive whatever happened
            result, job.error = None, f"{type(e).__name__}: {e}"
        if result is None or result["outcome"] != "behavioural failure":
            result = {"evaluator": policy_check.EVALUATOR, "outcome": "execution failure",
                      "why": f"simulate.py exited with code {code} before evaluating the run.",
                      "flags": [], "evidence": {"process_log_tail": lines[-15:]}}
        if db.has_run(conn, job.run_id):
            db.add_result(conn, job.run_id, result)
    if job.run_id and db.has_run(conn, job.run_id):
        row = conn.execute("SELECT outcome, why FROM results WHERE run_id = ? ORDER BY id DESC "
                           "LIMIT 1", (job.run_id,)).fetchone()
        if row:
            job.outcome, job.why = row["outcome"], row["why"]
    job.status = "done" if code == 0 and job.outcome else "failed"
    if job.status == "failed" and not job.error:
        job.error = "\n".join(lines[-8:])


def live_lines(run_id: str | None, last: int = 6) -> list[dict]:
    """What each side has said so far (and the agent's tool calls), for the live view."""
    if not run_id:
        return []
    f = config.RUNS_DIR / run_id / "events.jsonl"
    if not f.exists():
        return []
    out = []
    for raw in f.read_text().splitlines():
        try:
            e = json.loads(raw)
        except json.JSONDecodeError:
            continue  # a line still being written
        if e["type"] == "said":
            out.append({"who": e["side"], "text": e["text"]})
        elif e["type"] == "tool_call" and e["side"] == "agent":
            out.append({"who": "tool", "text": f"{e['name']}({json.dumps(e['args'])})"})
    return out[-last:]
