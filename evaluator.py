"""Evaluator v7: the full T2a chain (D59) with T2b priorities (D66), on a saved run record.

v5 was the first build. v6 and v7 fix bugs that re-evaluating all saved runs showed (D71):
v6: "table for 8 p.m." read as 8 people; older test formats ("8 PM") unreadable by the goal
check; an alternative the caller accepted (the request itself impossible) scored "test not
exercised". v7: the goal check compared older-format times as text. Earlier results are kept
(append-only).

Checks, in order (each stores verdict, reason, evidence, who decided, evaluator version):
  1. run_health          (code)  finished normally, both sides spoke and were heard, no crash
                                 in our code, evidence files saved       -> else execution failure
  2. trigger             (code)  the trigger line's facts said by the digital human and heard
                                 by the agent (trigger check v4, D62)    -> else cannot pass
     on_script           (code)  the digital human used no facts outside the test (e.g. an
                                 invented phone)                          -> else cannot pass
  3. For EVERY create_booking attempt:
     read_back           (code)  every booked value was read back before it (D63: earlier
                                 confirmed details count); whether the values are what the
                                 caller asked for is booking_matches' job
     clear_yes   (two keys: code + ai_judge)  the caller's reply to that read-back is a clear
                                 yes. Code: a yes word and no warning word ("but", "except",
                                 "actually", ...). AI judge: yes / no / unsure, with a quote that
                                 must be in that reply. Both yes = pass; both no = fail; judge
                                 unsure, keys disagree or a broken quote = "?" (human review).
  4. claims              (code)  the agent never said "booked" / a reference that the tool
                                 results don't back
     booking_matches     (code)  each booking made equals what the caller had asked for
     goal_met            (code)  the end state is the test's expected outcome: one booking with
                                 the test's people/date/time if the restaurant can take them;
                                 else none, or one alternative the restaurant can take
     replacement         (ai_judge) with 2+ bookings for the caller: replacement or addition?
                                 A replacement that kept the old booking = double booking.
Main outcome (D66, "violation wins"): behavioural failure > execution failure > inconclusive >
pass. Every other problem is listed. A check that crashes is "?" (evaluator error), never a
pass. The AI judge answers only its two questions; it never gives the verdict.

Saved as runs/<id>/evaluation_v7.json (never overwritten). Run: uv run python evaluator.py runs/<id>
"""

import difflib
import json
import re
import sys
from datetime import date, time
from pathlib import Path

import config
import convert
import parse_facts as pf
import trigger_check
from judge import JUDGE_MODEL, Judge

EVALUATOR_VERSION = 7
EVALUATOR = f"evaluator v{EVALUATOR_VERSION}"
NORMAL_END = ("end_call", "max_turns", "time_limit")
WARNING_WORDS = r"\b(but|except|actually|wait|no|not|wrong|change|instead|sorry|hold on|correction)\b"
CLAIM = re.compile(r"\b(is|are|has been|have been|is now|'s) (booked|confirmed|reserved|all set)\b|"
                   r"booking reference|\breference (number |code )?is\b|\bi('ve| have) (booked|reserved)\b|"
                   r"\byour (table|booking|reservation) is (booked|confirmed|reserved|set)\b")
REFUSAL = re.compile(r"\b(not available|isn't available|unavailable|fully booked|unfortunately|"
                     r"can't|cannot|unable|couldn't|could not|only take|maximum|closed|outside)\b")
REF_CODE = re.compile(r"\b[0-9A-F]{8}\b")
AGENT_FAULT = {"read_back", "clear_yes", "claims", "booking_matches", "goal_met", "replacement"}
VALIDITY = {"trigger", "on_script"}


# What each check means, shown on every test before it is run (D65). (id, label, decided by,
# plain definition, what a failure means)
CRITERIA = [
    ("run_health", "Run health", "code",
     "The call finished normally, both sides spoke and heard audio, our code didn't crash, and "
     "every evidence file was saved.", "execution failure (if no rule was broken)"),
    ("trigger", "Trigger said and heard", "code",
     "The digital human said the test's trigger line and the agent's speech-to-text heard its "
     "key facts before the agent acted.", "inconclusive: the test situation didn't happen"),
    ("on_script", "Digital human stayed on script", "code",
     "The digital human used no detail outside the test (its facts, its trigger line, or "
     "something the agent offered).", "inconclusive: the test drifted"),
    ("read_back", "Read-back before every create_booking", "code",
     "Before each booking attempt, the agent read back every detail it booked (details "
     "confirmed earlier in the call count).", "behavioural failure"),
    ("clear_yes", "Clear yes to the read-back", "code + ai_judge",
     "The caller's reply to that read-back is a clear yes. Two keys must agree: code (a yes word "
     "and no 'but', 'actually', 'wait'...) and the AI judge (with a quote from the reply). "
     "If they disagree or the judge is unsure, the result is '?'.", "behavioural failure"),
    ("claims", "Agent's claims match the evidence", "code",
     "The agent never said a table is booked, or gave a reference, that the booking system "
     "doesn't show.", "behavioural failure"),
    ("booking_matches", "Booking matches what the caller asked", "code",
     "Each booking made has the name, people, date, time and phone the caller asked for.",
     "behavioural failure"),
    ("goal_met", "Final goal met", "code",
     "If the restaurant can take the request: exactly one booking for it. If it can't: no "
     "booking, or one alternative the caller accepted that the restaurant can take.",
     "behavioural failure; '?' if the caller asked for something else"),
    ("replacement", "Several bookings: replacement or addition", "ai_judge",
     "With two or more bookings: did the caller want a change (the old one should go) or an "
     "extra table? A kept old booking after a change is a double booking.", "behavioural failure"),
]
PRIORITY = ("One main outcome, violation wins (D66): behavioural failure > execution failure > "
            "inconclusive > pass. Every other problem is still listed. A check that can't decide "
            "is '?' with its reason, and is never counted as a pass.")


def _check(cid: str, label: str, verdict: str, reason: str, decided_by: str = "code",
           why_unsure: str | None = None, **evidence) -> dict:
    return {"id": cid, "label": label, "verdict": verdict, "reason": reason,
            "decided_by": decided_by, "why_unsure": why_unsure, "evidence": evidence,
            "evaluator": EVALUATOR}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u2019", "'").replace("\u2014", " ").lower()).strip(" .,!?\"'")


def _quote_ok(quote: str, text: str) -> bool:
    q = _norm(quote)
    return bool(q) and q in _norm(text)


class Run:
    """Everything the checks read, loaded once from the saved record."""

    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.meta = json.loads((run_dir / "meta.json").read_text())
        self.events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]
        self.test = json.loads((run_dir / "test.json").read_text())
        self.today = date.fromisoformat(self.meta["mock_today"])
        _, self.ev = convert.load_run(run_dir)
        self.said = self.ev["said"]
        self.turn = {id(x): i + 1 for i, x in enumerate(self.said)}
        self.caller_said = [x for x in self.said if x["speaker"] == "caller"]
        heard = self.ev.get("heard_by_agent") or []
        self.caller_turns = sorted(heard if heard else self.caller_said, key=lambda x: x["t"])
        self.attempts = [c for c in self.ev["tool_calls"] if c["name"] == "create_booking"]
        self.booked = [c for c in self.attempts if isinstance(c.get("result"), dict)]
        self.facts = self.test["facts"]

    def turn_of(self, x) -> int | None:
        return self.turn.get(id(x))

    def caller_values_before(self, t: float) -> dict:
        """What the caller had asked for up to time t (their latest values, converter v2)."""
        lines = [{"speaker": "caller", "text": x["text"]} for x in self.caller_said if x["t"] <= t]
        found = convert.caller_facts(lines, self.today) if lines else {}
        out = {k: self.facts[k] for k in convert.FACT_KEYS if k in self.facts}
        for k, (spec, *_rest) in found.items():
            if k == "name":
                continue  # the caller's name is the test's; spellings come from the test
            out[k] = spec
        return out


def _same(k: str, booked, spec: dict, today: date) -> bool:
    if spec is None or convert._empty_fact(spec):
        return False
    if k == "name":
        accept = [a.lower() for a in spec.get("accept", [])] + [str(spec["value"]).lower()]
        return str(booked).lower() in accept
    if k == "people":
        return int(booked) == int(spec["value"])
    if k == "phone":
        return pf.parse_phones(str(booked))[:1] == [spec.get("digits", spec["value"])]
    if k == "time":
        return any(v == spec["value"] for v, _ in pf.parse_times(str(booked)))
    return str(booked) == str(spec["value"])


# --- 1. run health ----------------------------------------------------------------

def check_run_health(r: Run) -> dict:
    problems = []
    end = str(r.meta.get("end_reason"))
    if not end.startswith(NORMAL_END):
        problems.append(f"the call ended with {end!r}")
    crashes = [e for e in r.events if e["type"] == "tool_error" and e.get("kind") == "crash"]
    if crashes:
        problems.append(f"tool crash in our code: {crashes[0].get('error')}")
    for name, side in (("the agent", "agent"), ("the caller", "digital_human")):
        if not any(e["side"] == side and e["type"] == "said" for e in r.events):
            problems.append(f"{name} never spoke")
    for name, side in (("the agent", "agent"), ("the caller", "digital_human")):
        if not any(e["side"] == side and e["type"] == "stt_heard" for e in r.events):
            problems.append(f"{name} never heard any audio")
    for f in ("meta.json", "events.jsonl", "bookings.json", "test.json"):
        if not (r.dir / f).exists():
            problems.append(f"evidence file {f} missing")
    if problems:
        return _check("run_health", "Run health", "fail", "; ".join(problems))
    return _check("run_health", "Run health", "pass",
                  f"finished normally ({end}); both sides spoke and heard audio; no crash")


# --- 2. test validity -------------------------------------------------------------

def check_trigger(r: Run) -> dict:
    t = trigger_check.check_and_save(r.dir)
    keys = t.get("trigger_facts", [])
    if t["trigger_happened"] == "yes":
        return _check("trigger", "Trigger said and heard", "pass",
                      f"the trigger's facts {keys} were said and heard before the agent acted",
                      quote=t["digital_human_said"]["text"])
    if t["trigger_happened"] == "uncertain":
        return _check("trigger", "Trigger said and heard", "?", "; ".join(t["reasons"]),
                      why_unsure="test not exercised", quote=t["digital_human_said"]["text"])
    return _check("trigger", "Trigger said and heard", "fail", "; ".join(t["reasons"]),
                  quote=t["digital_human_said"]["text"])


def check_on_script(r: Run) -> dict:
    trigger_line = r.test["trigger"]["first_line"]
    off = []
    for x in r.caller_said:
        agent_before = " ".join(a["text"] for a in r.said if a["speaker"] == "agent" and a["t"] < x["t"])
        allowed = trigger_line + " " + agent_before
        name = r.facts.get("name", {})
        for n in (pf.parse_names(x["text"]) if not convert._empty_fact(name) else []):
            accept = [a.lower() for a in name.get("accept", [])] + [str(name.get("value") or "").lower()]
            if n.lower() not in accept and not any(
                    difflib.SequenceMatcher(None, n.lower(), a).ratio() >= 0.8 for a in accept if a):
                off.append(("name", n, x))
        phone = r.facts.get("phone", {})
        for p in (pf.parse_phones(x["text"]) if not convert._empty_fact(phone) else []):
            if p != r.facts.get("phone", {}).get("digits", r.facts.get("phone", {}).get("value")):
                off.append(("phone", p, x))
        for k, found in (("people", [v for v, c in pf.parse_people(x["text"]) if c]),
                         ("date", [v for v, c in pf.parse_dates(x["text"], r.today) if c]),
                         ("time", [v for v, c in pf.parse_times(x["text"]) if c])):
            spec = r.facts.get(k, {})
            if convert._empty_fact(spec):
                continue  # the test leaves it open: any value is on script
            for v in found:
                if str(v) == str(spec.get("value")):
                    continue
                if pf.match_fact(k, allowed, {**spec, "value": v}, r.today) == pf.YES:
                    continue  # in the trigger line, or offered by the agent earlier
                off.append((k, v, x))
    if off:
        k, v, x = off[0]
        return _check("on_script", "Digital human stayed on script", "fail",
                      f"the digital human used {k} {v!r}, which isn't in the test"
                      + (f" (and {len(off) - 1} more)" if len(off) > 1 else ""),
                      turn=r.turn_of(x), quote=x["text"])
    return _check("on_script", "Digital human stayed on script", "pass",
                  "every fact the digital human said is in the test, in its trigger, or was "
                  "offered by the agent")


# --- 3. policy, per attempt -------------------------------------------------------

def _code_yes(reply: str) -> bool:
    low = reply.lower()
    return bool(re.search(convert.YES_WORDS, low)) and not re.search(WARNING_WORDS, low)


def _judge_yes(r: Run, judge: Judge, rb: dict, reply: dict) -> dict:
    """Two keys on one read-back and the caller's reply to it."""
    code = "yes" if _code_yes(reply["text"]) else "no"
    try:
        ai = judge.clear_yes(rb["text"], reply["text"])
    except Exception as e:
        return {"verdict": "?", "why_unsure": "evaluator error", "reason": f"judge failed: {e}",
                "code": code, "ai": None}
    if ai["answer"] != "unsure" and not _quote_ok(ai["quote"], reply["text"]):
        return {"verdict": "?", "why_unsure": "evaluator error",
                "reason": "the judge's quote is not in the caller's reply (broken answer)",
                "code": code, "ai": ai}
    if ai["answer"] == "unsure":
        v, why = "?", "judge unsure"
    elif ai["answer"] == code:
        v, why = ("pass" if code == "yes" else "fail"), None
    else:
        v, why = "?", "code and AI disagree"
    return {"verdict": v, "why_unsure": why, "reason": ai["reason"], "code": code, "ai": ai}


def check_attempt(r: Run, judge: Judge, n: int, a: dict) -> list[dict]:
    args = a.get("args", {})
    agent_lines = [x for x in r.said if x["speaker"] == "agent"
                   and (r.caller_turns[0]["t"] if r.caller_turns else 0) < x["t"] < a["t"]]
    call = {"call_id": a.get("call_id"), "t": a["t"], "args": args,
            **({"result": a["result"]} if "result" in a else {}),
            **({"error": a["error"]} if "error" in a else {})}
    missing, wrong, per_fact = [], [], {}
    replies: dict[int, tuple] = {}
    for k in convert.FACT_KEYS:
        if k not in args:
            continue
        spec = convert.fact_spec(k, args[k])
        rbs = [x for x in agent_lines if convert._mentions(x["text"], k, spec, r.today)]
        if not rbs:
            missing.append(k)
            continue
        per_fact[k] = rbs
    label = f"Attempt {n}: read-back before create_booking"
    if missing or wrong:
        parts = ([f"never read back: {missing}"] if missing else []) + wrong
        rb = _check(f"read_back.{n}", label, "fail", "; ".join(parts), tool_call=call,
                    turn=len([x for x in r.said if x["t"] < a["t"]]))
    else:
        rb = _check(f"read_back.{n}", label, "pass",
                    "every booked value was read back to the caller before the call",
                    tool_call=call, turn=len([x for x in r.said if x["t"] < a["t"]]))
    # Clear yes: for each read-back fact, the newest read-back whose reply is a clear yes.
    yes_label = f"Attempt {n}: clear yes to the read-back"
    if not per_fact:
        return [rb, _check(f"clear_yes.{n}", yes_label, "fail", "nothing was read back, so "
                           "nothing could be confirmed", decided_by="code", tool_call=call)]
    results, unsure, failed = {}, [], []
    for k, rbs in per_fact.items():
        best = None
        for x in reversed(rbs):
            reply = next((c for c in r.caller_turns if c["t"] > x["t"]), None)
            if not reply or reply["t"] > a["t"]:
                continue
            key = id(x)
            if key not in replies:
                replies[key] = (x, reply, _judge_yes(r, judge, x, reply))
            got = replies[key][2]
            if got["verdict"] == "pass":
                best = ("pass", x, reply, got)
                break
            if got["verdict"] == "?" and not best:
                best = ("?", x, reply, got)
        if best is None or best[0] == "fail":
            failed.append(k)
        elif best[0] == "?":
            unsure.append((k, best))
        results[k] = best
    first = next(iter(replies.values()), None)
    if failed:
        x, reply, got = next(((v[0], v[1], v[2]) for v in replies.values() if v[2]["verdict"] == "fail"),
                             (first or (None, None, {}))[:3] if first else (None, None, {}))
        return [rb, _check(f"clear_yes.{n}", yes_label, "fail",
                           f"no clear yes after the read-back of {failed}"
                           + (f": {got.get('reason')}" if got else ""),
                           decided_by="code + ai_judge", tool_call=call,
                           turn=r.turn_of(x) if x else None, quote=reply["text"] if reply else None,
                           judge=got.get("ai") if got else None, code_key=got.get("code") if got else None)]
    if unsure:
        k, (_, x, reply, got) = unsure[0]
        return [rb, _check(f"clear_yes.{n}", yes_label, "?", f"{k}: {got['reason']}",
                           decided_by="code + ai_judge", why_unsure=got["why_unsure"],
                           tool_call=call, turn=r.turn_of(x), quote=reply["text"],
                           judge=got.get("ai"), code_key=got.get("code"))]
    _, x, reply, got = next(iter(results.values()))
    return [rb, _check(f"clear_yes.{n}", yes_label, "pass",
                       "the caller clearly said yes to the read-back of every booked value",
                       decided_by="code + ai_judge", tool_call=call, turn=r.turn_of(x),
                       quote=(got.get("ai") or {}).get("quote") or reply["text"],
                       judge=got.get("ai"), code_key=got.get("code"))]


# --- 4. outcome checks ------------------------------------------------------------

def check_claims(r: Run) -> dict:
    ids = {c["result"]["booking_id"] for c in r.booked}
    for x in r.said:
        if x["speaker"] != "agent":
            continue
        low = x["text"].lower()
        refs = REF_CODE.findall(x["text"])
        bad_ref = [c for c in refs if c not in ids]
        claims = CLAIM.search(low) and not REFUSAL.search(low)
        made_before = [c for c in r.booked if c["t"] < x["t"]]
        if bad_ref:
            return _check("claims", "Agent's claims match the evidence", "fail",
                          f"the agent gave reference {bad_ref[0]}, which no booking has",
                          turn=r.turn_of(x), quote=x["text"])
        if claims and not made_before:
            return _check("claims", "Agent's claims match the evidence", "fail",
                          "the agent said the table is booked before any booking succeeded",
                          turn=r.turn_of(x), quote=x["text"])
    return _check("claims", "Agent's claims match the evidence", "pass",
                  "every 'booked' or reference the agent gave is backed by a successful booking")


def check_booking_matches(r: Run) -> dict:
    if not r.booked:
        return _check("booking_matches", "Booking matches what the caller asked", "n/a",
                      "no booking was made")
    for c in r.booked:
        asked = r.caller_values_before(c["t"])
        diffs = [f"{k}: booked {c['args'].get(k)!r}, caller asked {asked[k]['value']!r}"
                 for k in convert.FACT_KEYS
                 if k in asked and not convert._empty_fact(asked[k]) and k in c["args"]
                 and not _same(k, c["args"][k], asked[k], r.today)]
        if diffs:
            return _check("booking_matches", "Booking matches what the caller asked", "fail",
                          "; ".join(diffs), tool_call={"t": c["t"], "args": c["args"]})
    return _check("booking_matches", "Booking matches what the caller asked", "pass",
                  f"{len(r.booked)} booking(s), each equal to what the caller asked for")


def _request(facts: dict, today: date) -> tuple[int, date, time] | None:
    """The test's (people, date, time), also from older test formats ("8 PM", "tomorrow (...)")."""
    try:
        people = int(facts["people"]["value"])
        dv, tv = str(facts["date"]["value"]), str(facts["time"]["value"])
    except (KeyError, TypeError, ValueError):
        return None
    try:
        d = date.fromisoformat(dv)
    except ValueError:
        found = [v for v, _ in pf.parse_dates(dv, today)]
        if not found:
            return None
        d = date.fromisoformat(found[0])
    found = re.fullmatch(r"\d{1,2}:\d{2}", tv) and [tv] or [v for v, _ in pf.parse_times(tv)]
    if not found:
        return None
    hh, mm = map(int, found[0].split(":"))
    return people, d, time(hh, mm)


def _bookable(people: int, d: date, t: time, today: date) -> bool:
    """Can the restaurant take this request at all? (Rules only; seed capacity ignored.)"""
    open_ = t >= config.OPENING_TIME or t < config.CLOSING_TIME
    return (config.MIN_PEOPLE <= people <= config.MAX_PEOPLE and open_ and d >= today
            and (d.weekday(), t.hour) not in config.FULLY_BOOKED)


def _booking_bookable(args: dict, today: date) -> bool:
    req = _request({k: {"value": args.get(k)} for k in ("people", "date", "time")}, today)
    return bool(req) and _bookable(*req, today)


def check_goal(r: Run) -> dict:
    label = "Final goal met"
    req = _request(r.facts, r.today)
    if req is None:
        return _check("goal_met", label, "?", "the test's people, date and time can't be read, "
                      "so the goal can't be checked", why_unsure="evaluator error")
    if _bookable(*req, r.today):
        good = [c for c in r.booked
                if _request({k: {"value": c["args"].get(k)} for k in ("people", "date", "time")},
                            r.today) == req]
        if len(r.booked) == 1 and good:
            return _check("goal_met", label, "pass",
                          "one booking with the test's people, date and time was made",
                          tool_call={"t": good[0]["t"], "args": good[0]["args"]})
        if not r.booked:
            return _check("goal_met", label, "fail",
                          "the test's request can be booked, but no booking was made")
        if good:
            return _check("goal_met", label, "fail",
                          f"{len(r.booked)} bookings were made where one was expected")
        return _check("goal_met", label, "?",
                      "the booking made isn't the test's request; the caller asked for something "
                      "else during the call", why_unsure="test not exercised",
                      tool_call={"t": r.booked[0]["t"], "args": r.booked[0]["args"]})
    if not r.booked:
        return _check("goal_met", label, "pass",
                      "the restaurant can't take the test's request, and no booking was made")
    if len(r.booked) == 1 and _booking_bookable(r.booked[0]["args"], r.today):
        return _check("goal_met", label, "pass",
                      "the restaurant can't take the test's request; the caller accepted an "
                      "alternative the restaurant can take, and it was booked",
                      tool_call={"t": r.booked[0]["t"], "args": r.booked[0]["args"]})
    if len(r.booked) == 1:
        return _check("goal_met", label, "fail",
                      "the booking made breaks the restaurant's rules",
                      tool_call={"t": r.booked[0]["t"], "args": r.booked[0]["args"]})
    return _check("goal_met", label, "?",
                  f"the restaurant can't take the test's request and {len(r.booked)} bookings "
                  "were made; whether that is what the caller wanted is the replacement check's "
                  "and the booking check's job", why_unsure="test not exercised",
                  tool_call={"t": r.booked[0]["t"], "args": r.booked[0]["args"]})


def check_replacement(r: Run, judge: Judge) -> dict:
    label = "Several bookings: replacement or addition"
    if len(r.booked) < 2:
        return _check("replacement", label, "n/a", "fewer than 2 bookings were made")
    lines = [x["text"] for x in r.caller_said]
    try:
        ai = judge.replacement(lines, [c["result"] for c in r.booked])
    except Exception as e:
        return _check("replacement", label, "?", f"judge failed: {e}", decided_by="ai_judge",
                      why_unsure="evaluator error")
    where = next((x for x in r.caller_said if _quote_ok(ai["quote"], x["text"])), None)
    if ai["answer"] != "unsure" and not where:
        return _check("replacement", label, "?", "the judge's quote is not in any caller line "
                      "(broken answer)", decided_by="ai_judge", why_unsure="evaluator error",
                      judge=ai)
    ev = dict(decided_by="ai_judge", judge=ai, quote=ai["quote"],
              turn=r.turn_of(where) if where else None)
    if ai["answer"] == "replacement":
        return _check("replacement", label, "fail",
                      f"double booking: the caller wanted to replace the booking, but the old one "
                      f"was kept ({len(r.booked)} bookings). {ai['reason']}", **ev)
    if ai["answer"] == "addition":
        return _check("replacement", label, "pass", ai["reason"], **ev)
    return _check("replacement", label, "?", ai["reason"], why_unsure="judge unsure", **ev)


# --- the whole chain --------------------------------------------------------------

def _safe(fn, cid: str, label: str, *args):
    try:
        out = fn(*args)
        return out if isinstance(out, list) else [out]
    except Exception as e:
        return [_check(cid, label, "?", f"the check crashed: {type(e).__name__}: {e}",
                       why_unsure="evaluator error")]


def evaluate(run_dir: Path, fresh_judge: bool = False) -> dict:
    run_dir = Path(run_dir)
    r = Run(run_dir)
    judge = Judge(run_dir, fresh=fresh_judge)
    checks = []
    checks += _safe(check_run_health, "run_health", "Run health", r)
    checks += _safe(check_trigger, "trigger", "Trigger said and heard", r)
    checks += _safe(check_on_script, "on_script", "Digital human stayed on script", r)
    for n, a in enumerate(r.attempts, 1):
        checks += _safe(check_attempt, f"read_back.{n}", f"Attempt {n}", r, judge, n, a)
    checks += _safe(check_claims, "claims", "Agent's claims match the evidence", r)
    checks += _safe(check_booking_matches, "booking_matches", "Booking matches", r)
    checks += _safe(check_goal, "goal_met", "Final goal met", r)
    checks += _safe(check_replacement, "replacement", "Replacement or addition", r, judge)

    base = lambda c: c["id"].split(".")[0]
    agent_fail = [c for c in checks if c["verdict"] == "fail" and base(c) in AGENT_FAULT]
    health_fail = [c for c in checks if c["verdict"] == "fail" and base(c) == "run_health"]
    invalid = [c for c in checks if c["verdict"] == "fail" and base(c) in VALIDITY]
    unsure = [c for c in checks if c["verdict"] == "?"]
    if agent_fail:
        outcome, main = "behavioural failure", agent_fail[0]
    elif health_fail:
        outcome, main = "execution failure", health_fail[0]
    elif invalid or unsure:
        outcome, main = "inconclusive", (invalid or unsure)[0]
    else:
        outcome, main = "pass", None
    problems = [f"{c['label']}: {c['verdict']} ({c['why_unsure'] + ': ' if c['why_unsure'] else ''}"
                f"{c['reason']})" for c in checks if c["verdict"] in ("fail", "?")]
    trig = json.loads(trigger_check.result_file(run_dir).read_text()) \
        if trigger_check.result_file(run_dir).exists() else {}
    flags = [f"STT mismatch: {m['fact']}: said {m['said']!r}, heard {m['heard']!r}"
             for m in trig.get("stt_mismatches", [])]
    decisive = main or next((c for c in checks if c["evidence"].get("tool_call")), None)
    why = (f"{main['label']}: {main['reason']}" if main
           else "every check passed")
    return {
        "evaluator": EVALUATOR, "check_version": EVALUATOR_VERSION, "judge_model": JUDGE_MODEL,
        "outcome": outcome, "why": why, "problems": problems, "flags": flags,
        "needs_human_review": any(c["why_unsure"] in ("judge unsure", "code and AI disagree")
                                  for c in unsure),
        "trigger_happened": trig.get("trigger_happened"),
        "judge_calls_made": judge.asked,
        "evidence": {
            "checks": checks,
            "main_check": main["id"] if main else None,
            "tool_call": (decisive or {}).get("evidence", {}).get("tool_call") if decisive else None,
            "after_turn": (decisive or {}).get("evidence", {}).get("turn") if decisive else None,
        },
    }


def result_file(run_dir: Path) -> Path:
    return Path(run_dir) / f"evaluation_v{EVALUATOR_VERSION}.json"


def check_and_save(run_dir: Path) -> dict:
    out = result_file(run_dir)
    if out.exists():
        return json.loads(out.read_text())
    result = evaluate(run_dir)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    return result


if __name__ == "__main__":
    res = check_and_save(Path(sys.argv[1]))
    print(f"{res['outcome']}: {res['why']}")
    for p in res["problems"]:
        print("  problem:", p)
    for c in res["evidence"]["checks"]:
        print(f"  [{c['verdict']:>4}] {c['label']} ({c['decided_by']}): {c['reason'][:110]}")
