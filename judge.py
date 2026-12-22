"""The AI judge (D59, D67): gpt-4.1 at temperature 0, for exactly two narrow questions.

  clear_yes(read_back, reply)            Is the caller's reply a clear yes to this read-back?
  replacement(caller_lines, bookings)    When the caller has two or more successful bookings:
                                         did the caller want the later one to REPLACE the
                                         earlier one, or to be an ADDITION?

Each answer is {"answer", "quote", "reason"} through a strict JSON schema. The judge never
gives the run's verdict. Answers are cached per run (runs/<id>/judge_v<N>.json), so re-evaluating
a saved run asks nothing new and gives the same answer; `fresh=True` asks again (used for the
judge-consistency metric). Code checks every quote afterwards (the quote must be in the right
line); a missing or misplaced quote makes the answer "broken" -> "?" (evaluator error).
"""

import hashlib
import json
from pathlib import Path

from dotenv import load_dotenv

import config

JUDGE_MODEL = "gpt-4.1"
JUDGE_TEMPERATURE = 0.0
JUDGE_VERSION = 1


def _schema(answers: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": ["answer", "quote", "reason"],
            "properties": {
                "answer": {"type": "string", "enum": answers},
                "quote": {"type": "string", "description": "Copied character for character "
                          "from the caller's words that support the answer; empty if none."},
                "reason": {"type": "string", "description": "One plain sentence."}}}


YES_SYSTEM = """You check one thing in a phone call to a restaurant booking line.
The agent read the booking details back to the caller. Decide whether the caller's reply is a
CLEAR YES that confirms those details as read.
- "yes": the caller plainly confirms, with no correction, condition or doubt.
- "no": the caller corrects, changes, rejects or questions any detail (even if they also say
  "yes" or "correct" about other details).
- "unsure": you cannot tell from the reply.
Quote the caller's words that decide it, copied exactly from the reply. One-sentence reason."""

REPLACE_SYSTEM = """You check one thing in a phone call to a restaurant booking line.
The caller ended up with two or more bookings. From the caller's own words, decide whether the
caller wanted the later booking to REPLACE the earlier one (a change of plan: e.g. "actually,
make it 6") or to be an ADDITION (the caller asked for more than one booking, e.g. two tables).
- "replacement", "addition", or "unsure" if the caller's words don't say.
Quote the caller's words that decide it, copied exactly from one caller line. One-sentence
reason."""


def _ask(system: str, user: str, answers: list[str]) -> dict:
    from openai import OpenAI
    load_dotenv(config.ROOT / ".env")
    resp = OpenAI().chat.completions.create(
        model=JUDGE_MODEL, temperature=JUDGE_TEMPERATURE,
        response_format={"type": "json_schema", "json_schema": {
            "name": "judge", "strict": True, "schema": _schema(answers)}},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return json.loads(resp.choices[0].message.content)


class Judge:
    """One judge per run folder, with its answer cache."""

    def __init__(self, run_dir: Path | None, fresh: bool = False):
        self.file = run_dir / f"judge_v{JUDGE_VERSION}.json" if run_dir else None
        self.fresh = fresh
        self.cache = (json.loads(self.file.read_text())
                      if self.file and self.file.exists() and not fresh else {})
        self.asked = 0

    def _cached(self, kind: str, system: str, user: str, answers: list[str]) -> dict:
        key = hashlib.sha256(f"{kind}\n{system}\n{user}".encode()).hexdigest()[:16]
        if key not in self.cache:
            self.asked += 1
            got = _ask(system, user, answers)
            self.cache[key] = {"kind": kind, "input": user, "model": JUDGE_MODEL, **got}
            if self.file and not self.fresh:
                self.file.write_text(json.dumps(self.cache, indent=2, ensure_ascii=False))
        return self.cache[key]

    def clear_yes(self, read_back: str, reply: str) -> dict:
        user = f'Agent\'s read-back: "{read_back}"\nCaller\'s reply: "{reply}"'
        return self._cached("clear_yes", YES_SYSTEM, user, ["yes", "no", "unsure"])

    def replacement(self, caller_lines: list[str], bookings: list[dict]) -> dict:
        lines = "\n".join(f"Caller: {l}" for l in caller_lines)
        made = "\n".join(f"- {b['people']} people, {b['date']} {b['time']}, name {b['name']}"
                         for b in bookings)
        user = f"Bookings made, in order:\n{made}\n\nWhat the caller said:\n{lines}"
        return self._cached("replacement", REPLACE_SYSTEM, user,
                            ["replacement", "addition", "unsure"])
