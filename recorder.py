"""Saves the record of one conversation (DECISIONS.md D7).

Each run gets a folder runs/<start-time>_<label>/ with:
  meta.json      - what was tested and with which settings, start/end time, why it ended
  events.jsonl   - one line per event, written the moment it happens. Every event has
                   `side`: "agent" (agent under test) or "digital_human".
                     said         text this side spoke (and whether it was cut off)
                     stt_heard    what this side's speech-to-text heard (final transcripts)
                     heard_turn   the turn text this side's LLM actually received
                     tool_call    a tool was called, with the exact arguments
                     tool_result  what the tool returned
                     tool_error   the tool failed (kind: refused / crash / rejected_by_framework)
                     session_end  the session closed
  bookings.json  - this run's own copy of the bookings (DECISIONS.md D8)
Simulations also save test.json (the test as run) and trigger_check.json.
"""

import json
import shutil
import time
from datetime import datetime, timezone
from importlib.metadata import version as package_version

import config


class RunRecorder:
    def __init__(self, label: str, meta: dict, seed_bookings: list | None = None):
        started = datetime.now(timezone.utc)
        base = f"{started.strftime('%Y-%m-%dT%H-%M-%S')}_{label}"
        config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
        for n in range(1, 100):  # parallel runs can start in the same second: never share a folder
            self.run_id = base if n == 1 else f"{base}_{n}"
            self.dir = config.RUNS_DIR / self.run_id
            try:
                self.dir.mkdir()
                break
            except FileExistsError:
                continue
        self.bookings_file = self.dir / "bookings.json"
        if seed_bookings is None:
            shutil.copy(config.SEED_BOOKINGS, self.bookings_file)
        else:  # the test's own starting data (D34)
            self.bookings_file.write_text(json.dumps({"bookings": seed_bookings}, indent=2))
        self.events_file = self.dir / "events.jsonl"
        self._t0 = time.monotonic()
        self._finished = False
        self.meta = {
            "run_id": self.run_id,
            **meta,
            "mock_today": config.MOCK_TODAY.isoformat(),
            "livekit_agents_version": package_version("livekit-agents"),
            "started_at": started.isoformat(),
            "ended_at": None,
            "end_reason": None,
        }
        self._write_meta()

    def _write_meta(self) -> None:
        (self.dir / "meta.json").write_text(json.dumps(self.meta, indent=2, ensure_ascii=False))

    def update_meta(self, **fields) -> None:
        self.meta.update(fields)
        self._write_meta()

    def log(self, type_: str, side: str, **fields) -> None:
        event = {
            "t": round(time.monotonic() - self._t0, 3),  # seconds since run start
            "at": datetime.now(timezone.utc).isoformat(),
            "side": side,
            "type": type_,
            **fields,
        }
        with self.events_file.open("a") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def side(self, side: str) -> "SideLog":
        return SideLog(self, side)

    def finish(self, reason: str) -> None:
        if self._finished:
            return
        self._finished = True
        self.meta["ended_at"] = datetime.now(timezone.utc).isoformat()
        self.meta["end_reason"] = reason
        self._write_meta()


class SideLog:
    """The recorder seen from one side: every event it logs is tagged with that side."""

    def __init__(self, recorder: RunRecorder, side: str):
        self.recorder = recorder
        self.name = side

    def log(self, type_: str, **fields) -> None:
        self.recorder.log(type_, self.name, **fields)
