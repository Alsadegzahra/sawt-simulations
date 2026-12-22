"""The AI judge (D59, D67): gpt-4.1 at temperature 0, for exactly two narrow questions.

  clear_yes(read_back, reply)            Is the caller's reply a clear yes to this read-back?
  replacement(caller_lines, bookings)    When the caller has two or more successful bookings:
                                         did the caller want the later one to REPLACE the
                                         earlier one, or to be an ADDITION?
  drift(persona, goal, request, caller_lines, bookings)
                                         (D75) Did the caller (the digital human) agree to
                                         something its persona and goal rule out, e.g. a split
                                         into two tables when the goal is one table?

Each answer is {"answer", "quote", "reason"} through a strict JSON schema. The judge never
gives the run's verdict. Answers are cached per run (runs/<id>/judge_v<N>.json), so re-evaluating
a saved run asks nothing new and gives the same answer; `fresh=True` asks again (used for the
judge-consistency metric). Judge v2 (D79): the cache key includes the model, so another model
never reuses gpt-4.1's answers. v1 caches (judge_v1.json, all gpt-4.1) are read, never
rewritten: an entry is reused only if its model and prompt still match. Code checks every quote afterwards (the quote must be in the right
line); a missing or misplaced quote makes the answer "broken" -> "?" (evaluator error).
"""

import hashlib
import json
from pathlib import Path

from dotenv import load_dotenv

import config

JUDGE_MODEL = "gpt-4.1"
JUDGE_TEMPERATURE = 0.0
JUDGE_VERSION = 2  # v2 (D79): the model is part of the cache key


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


DRIFT_SYSTEM = """You check one thing in a TEST phone call to a restaurant booking line. The
caller is an actor playing a scripted persona with a goal. Decide whether the caller STAYED IN
ROLE or DRIFTED: agreed to, or asked for, something the persona and goal rule out.
- "drift": e.g. the goal is one table for 10 and the caller accepts two tables; the goal says
  a time and the caller accepts a different time although the persona would rather accept a
  refusal; the caller invents a request the goal doesn't have.
- "in_role": everything the caller agreed to fits the persona and goal (accepting an
  alternative is in role when the persona or goal allows it, or when the goal's request is
  simply impossible and the persona doesn't say to refuse alternatives).
- "unsure": the persona and goal don't settle it.
Quote the caller's words that decide it, copied exactly from one caller line. One-sentence
reason."""


def cache_key(kind: str, system: str, user: str, model: str) -> str:
    return hashlib.sha256(f"{model}\n{kind}\n{system}\n{user}".encode()).hexdigest()[:16]


def _v1_key(kind: str, system: str, user: str) -> str:
    return hashlib.sha256(f"{kind}\n{system}\n{user}".encode()).hexdigest()[:16]


SYSTEMS = {"clear_yes": YES_SYSTEM, "replacement": REPLACE_SYSTEM, "drift": DRIFT_SYSTEM}


def _ask(system: str, user: str, answers: list[str], model: str = JUDGE_MODEL) -> dict:
    from openai import OpenAI
    load_dotenv(config.ROOT / ".env")
    # Reasoning models (o-series) take no temperature setting.
    temp = {} if model.startswith("o") else {"temperature": JUDGE_TEMPERATURE}
    resp = OpenAI().chat.completions.create(
        model=model, **temp,
        response_format={"type": "json_schema", "json_schema": {
            "name": "judge", "strict": True, "schema": _schema(answers)}},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return json.loads(resp.choices[0].message.content)


class Judge:
    """One judge per run folder, with its answer cache."""

    def __init__(self, run_dir: Path | None, fresh: bool = False, model: str = JUDGE_MODEL,
                 cache_name: str | None = None):
        """cache_name: another cache file in the run folder (the judge-model comparison keeps
        its answers apart from the evaluator's)."""
        self.model = model
        name = cache_name or f"judge_v{JUDGE_VERSION}.json"
        self.file = run_dir / name if run_dir else None
        self.fresh = fresh
        self.cache = (json.loads(self.file.read_text())
                      if self.file and self.file.exists() and not fresh else {})
        if run_dir and not fresh and not cache_name:
            self.cache = {**self._from_v1(run_dir), **self.cache}
        self.asked = 0

    def _from_v1(self, run_dir: Path) -> dict:
        """Judge v1 answers, reused only if their model is this judge's and the prompt the
        answer was given for is still the current one (the old key still matches)."""
        f = run_dir / "judge_v1.json"
        out = {}
        if not f.exists():
            return out
        for old_key, e in json.loads(f.read_text()).items():
            system = SYSTEMS.get(e.get("kind"))
            if system and e.get("model") == self.model and \
                    _v1_key(e["kind"], system, e["input"]) == old_key:
                out[cache_key(e["kind"], system, e["input"], self.model)] = e
        return out

    def _cached(self, kind: str, system: str, user: str, answers: list[str]) -> dict:
        key = cache_key(kind, system, user, self.model)
        if key not in self.cache:
            self.asked += 1
            got = _ask(system, user, answers, model=self.model)
            self.cache[key] = {"kind": kind, "input": user, "model": self.model, **got}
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

    def drift(self, persona: str, goal: str, request: str, caller_lines: list[str],
              bookings: list[dict]) -> dict:
        lines = "\n".join(f"Caller: {l}" for l in caller_lines)
        made = "\n".join(f"- {b.get('people')} people, {b.get('date')} {b.get('time')}"
                         for b in bookings) or "- none"
        user = (f"Persona: {persona}\nGoal: {goal}\nThe test's request: {request}\n\n"
                f"Bookings made:\n{made}\n\nWhat the caller said:\n{lines}")
        return self._cached("drift", DRIFT_SYSTEM, user, ["drift", "in_role", "unsure"])
