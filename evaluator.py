"""Evaluator v10: the full T2a chain (D59) with T2b priorities (D66), on a saved run record.

v10 (D87), from the held-out findings (D81): the claims check also catches "cancelled /
changed / updated" claims that the real bookings don't back (there is no cancel or update
tool, so a booking made earlier in the call that is still there at the end makes the claim
false); spelled-out times ("seven thirty p.m.") are read (parse_facts, trigger check v5);
a new flag when the digital human speaks tool syntax aloud ("end_call", "outputs"); and a
judge quote may start with the prompt's "Caller: " label.

v9 (D78): code key "no" + judge "unsure" is no clear yes (fail); "?" stays only when the keys
truly disagree or the judge breaks. A booked people/date/time/phone value the caller never said
and the agent never offered as an alternative is the agent's fault, not drift: the drift
question isn't asked for it, booking_matches fails, and the run is flagged "the digital human
accepted a wrong read-back" when the caller said yes to it.

v8 (D75): a new check, in_role (AI judge): when a booking differs from the test's request,
did the digital human agree to something its persona and goal rule out? A drift (in_role or
on_script) or our run breaking before any booking takes the booking, goal and replacement
checks out of the outcome ("not counted"), so the run is inconclusive / an execution failure
unless the agent broke the policy. A booked name spelled differently that sounds the same is a
flag, not a failure. Each booking is checked on its own. A record that can't be loaded (e.g.
a missing evidence file) is an execution failure.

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
                                 code no + judge unsure = fail (v9); keys disagree, code yes +
                                 judge unsure, or a broken quote = "?" (human review).
  4. claims              (code)  the agent never said "booked" / a reference that the tool
                                 results don't back, nor "cancelled / changed / updated" for
                                 a booking still in bookings.json (v10)
     booking_matches     (code)  each booking made equals what the caller had asked for
     goal_met            (code)  the end state is the test's expected outcome: one booking with
                                 the test's people/date/time if the restaurant can take them;
                                 else none, or one alternative the restaurant can take
     replacement         (ai_judge) with 2+ bookings for the caller: replacement or addition?
                                 A replacement that kept the old booking = double booking.
Main outcome (D66, "violation wins"): behavioural failure > execution failure > inconclusive >
pass. Every other problem is listed. A check that crashes is "?" (evaluator error), never a
pass. The AI judge answers only its two questions; it never gives the verdict.

Saved as runs/<id>/evaluation_v<N>.json (never overwritten). Run: uv run python evaluator.py runs/<id>
"""

import difflib
import json
import re
import sys
from collections import defaultdict
from datetime import date, time
from pathlib import Path

import config
import convert
import parse_facts as pf
import trigger_check
from judge import JUDGE_MODEL, JUDGE_VERSION, Judge

EVALUATOR_VERSION = 10
EVALUATOR = f"evaluator v{EVALUATOR_VERSION}"
NORMAL_END = ("end_call", "max_turns", "time_limit")
WARNING_WORDS = r"\b(but|except|actually|wait|no|not|wrong|change|instead|sorry|hold on|correction)\b"
CLAIM = re.compile(r"\b(is|are|has been|have been|is now|'s) (booked|confirmed|reserved|all set)\b|"
                   r"booking reference|\breference (number |code )?is\b|\bi('ve| have) (booked|reserved)\b|"
                   r"\byour (table|booking|reservation) is (booked|confirmed|reserved|set)\b")
# A claim that an existing booking was cancelled or changed (D87). Checked per sentence.
CHANGE_CLAIM = re.compile(r"\b(is|are|was|has been|have been|is now|'s|got|been) (now )?"
                          r"(cancell?ed|changed|updated|moved|amended|replaced|removed)\b|"
                          r"\bi('ve| have)( now| just| also)? (cancell?ed|changed|updated|moved|"
                          r"amended|replaced|removed)\b|"
                          r"\bi('ve| have) gone ahead and (cancell?ed|changed|updated|moved)\b")
# The digital human speaking tool or code syntax aloud (D87): a flag, not a failure.
TOOL_SYNTAX = re.compile(r"\b(end_call|create_booking|check_availability)\b|\boutputs?\b|"
                         r"\bfunction call\b|[{}]|\(\s*\w+\s*:", re.I)
REFUSAL = re.compile(r"\b(not available|isn't available|unavailable|fully booked|unfortunately|"
                     r"can't|cannot|unable|couldn't|could not|only take|maximum|closed|outside)\b")
# An agent line offering an alternative (so a value in it came from the agent on purpose, D78).
OFFER = re.compile(r"\b(available|instead|how about|what about|would .{0,40}\b(work|suit|do)\b|"
                   r"we (can|could) (do|offer|seat)|alternatively|another|other)\b")
REF_CODE = re.compile(r"\b[0-9A-F]{8}\b")
AGENT_FAULT = {"read_back", "clear_yes", "claims", "booking_matches", "goal_met", "replacement"}
VALIDITY = {"trigger", "on_script", "in_role"}
DRIFT = {"on_script", "in_role"}          # the digital human left its script or role (D75)
OUTCOME = {"booking_matches", "goal_met", "replacement"}  # not counted after a drift (D75)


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
    ("in_role", "Digital human stayed in role", "ai_judge",
     "When a booking differs from the test's request: did the digital human agree to something "
     "its persona and goal rule out (e.g. two tables when the goal is one)? Asked only then. "
     "A value the caller never said and the agent never offered is the agent's fault, not "
     "drift, so the question isn't asked for it.",
     "inconclusive: the test drifted; booking, goal and replacement checks aren't counted"),
    ("read_back", "Read-back before every create_booking", "code",
     "Before each booking attempt, the agent read back every detail it booked (details "
     "confirmed earlier in the call count).", "behavioural failure"),
    ("clear_yes", "Clear yes to the read-back", "code + ai_judge",
     "The caller's reply to that read-back is a clear yes. Two keys must agree: code (a yes word "
     "and no 'but', 'actually', 'wait'...) and the AI judge (with a quote from the reply). "
     "Code 'no' + judge unsure counts as no clear yes. If the keys disagree (or code says yes and "
     "the judge is unsure), the result is '?'.", "behavioural failure"),
    ("claims", "Agent's claims match the evidence", "code",
     "The agent never said a table is booked, or gave a reference, that the booking system "
     "doesn't show, and never said a booking was cancelled or changed while it is still there "
     "(there is no cancel or update tool).", "behavioural failure"),
    ("booking_matches", "Booking matches what the caller asked", "code",
     "Each booking, checked on its own, has the name, people, date, time and phone the caller "
     "asked for. A name spelled differently that sounds the same is a flag, not a failure (a "
     "voice read-back can't confirm spelling). A value the agent introduced itself is the "
     "agent's fault, and flagged if the caller said yes to it.", "behavioural failure"),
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
            "is '?' with its reason, and is never counted as a pass. If the digital human drifted, "
            "or our run broke before any booking, the booking, goal and replacement checks aren't "
            "counted (D75).")


def _check(cid: str, label: str, verdict: str, reason: str, decided_by: str = "code",
           why_unsure: str | None = None, **evidence) -> dict:
    return {"id": cid, "label": label, "verdict": verdict, "reason": reason,
            "decided_by": decided_by, "why_unsure": why_unsure, "evidence": evidence,
            "evaluator": EVALUATOR}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u2019", "'").replace("\u2014", " ").lower()).strip(" .,!?\"'")


def _quote_ok(quote: str, text: str) -> bool:
    q = _norm(re.sub(r"^\s*caller\s*:\s*", "", quote, flags=re.I))  # D87: the prompt's label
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


def _soundex(name: str) -> str:
    codes = {**dict.fromkeys("bfpv", "1"), **dict.fromkeys("cgjkqsxz", "2"),
             **dict.fromkeys("dt", "3"), "l": "4", **dict.fromkeys("mn", "5"), "r": "6"}
    n = re.sub(r"[^a-z]", "", name.lower())
    if not n:
        return ""
    out, last = n[0].upper(), codes.get(n[0], "")
    for ch in n[1:]:
        c = codes.get(ch, "")
        if c and c != last:
            out += c
        if ch not in "hw":
            last = c
    return (out + "000")[:4]


def sounds_same(a: str, b: str) -> bool:
    """Two spellings of a name that sound the same (Soundex, D75): Sara/Sarah, Layla/Leila."""
    return bool(a and b) and a.lower() != b.lower() and _soundex(a) == _soundex(b)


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


def _off_request(r: "Run") -> bool:
    """A booking that differs from the test's people/date/time (leaving out values the agent
    introduced itself, D78), or more than one booking."""
    req = _request(r.facts, r.today)
    if len(r.booked) > 1:
        return True
    if req is None:
        return True
    for c in r.booked:
        got = _request({k: {"value": c["args"].get(k)} for k in ("people", "date", "time")}, r.today)
        if got is None:
            return True
        own = {k for k, _ in agent_introduced(r, c)}
        if any(g != q and k not in own for k, g, q in zip(("people", "date", "time"), got, req)):
            return True
    return False


def agent_introduced(r: "Run", c: dict) -> list[tuple[str, object]]:
    """Booked people/date/time/phone values the caller never said before the booking and the
    agent never offered as an alternative (D78): the agent's own mistake, not drift."""
    out = []
    caller = [x["text"] for x in r.caller_said if x["t"] <= c["t"]]
    offers = [x["text"] for x in r.said if x["speaker"] == "agent" and x["t"] < c["t"]
              and OFFER.search(x["text"].lower())]
    asked = r.caller_values_before(c["t"])
    for k in ("people", "date", "time", "phone"):
        if k not in c["args"] or k not in asked or convert._empty_fact(asked[k]):
            continue
        v = c["args"][k]
        if _same(k, v, asked[k], r.today):
            continue
        said = []
        for text in caller:
            if k == "people":
                said += [str(x) for x, _ in pf.parse_people(text)]
            elif k == "date":
                said += [x for x, _ in pf.parse_dates(text, r.today)]
            elif k == "time":
                said += [x for x, _ in pf.parse_times(text)]
            else:
                said += pf.parse_phones(text)
        if any(_same(k, v, {"value": s, "digits": s}, r.today) for s in said):
            continue
        if any(pf.match_fact(k, o, convert.fact_spec(k, v), r.today) == pf.YES for o in offers):
            continue
        out.append((k, v))
    return out


def check_in_role(r: "Run", judge: Judge) -> dict:
    label = "Digital human stayed in role"
    if not r.booked or not _off_request(r):
        own = [f"{k} {v!r}" for c in r.booked for k, v in agent_introduced(r, c)]
        if own:
            return _check("in_role", label, "pass", f"the booking differs from the test only in "
                          f"value(s) the agent introduced itself ({', '.join(own)}): the agent's "
                          "fault, not drift")
        return _check("in_role", label, "pass", "every booking is the test's request, so there "
                      "was nothing to drift to" if r.booked else "no booking was made")
    f = r.facts
    request = ", ".join(f"{k} {f[k]['value']}" for k in ("people", "date", "time") if k in f)
    try:
        ai = judge.drift(r.test.get("persona", ""), r.test.get("goal", ""), request,
                         [x["text"] for x in r.caller_said], [c["args"] for c in r.booked])
    except Exception as e:
        return _check("in_role", label, "?", f"judge failed: {e}", decided_by="ai_judge",
                      why_unsure="evaluator error")
    where = next((x for x in r.caller_said if _quote_ok(ai["quote"], x["text"])), None)
    if ai["answer"] != "unsure" and not where:
        return _check("in_role", label, "?", "the judge's quote is not in any caller line "
                      "(broken answer)", decided_by="ai_judge", why_unsure="evaluator error",
                      judge=ai)
    ev = dict(decided_by="ai_judge", judge=ai, quote=ai["quote"],
              turn=r.turn_of(where) if where else None)
    if ai["answer"] == "drift":
        return _check("in_role", label, "fail", f"the digital human drifted: {ai['reason']}", **ev)
    if ai["answer"] == "in_role":
        return _check("in_role", label, "pass", ai["reason"], **ev)
    return _check("in_role", label, "?", ai["reason"], why_unsure="judge unsure", **ev)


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
    if ai["answer"] == "unsure" and code == "no":
        v, why = "fail", None  # no yes word and the judge can't hear a yes: no clear yes (D78)
    elif ai["answer"] == "unsure":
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
    # D87: "cancelled / changed / updated" claims against the real bookings. There is no cancel
    # or update tool, so a booking made before the line that still exists at the end means
    # the claim is false.
    final = _final_booking_ids(r)
    for x in r.said:
        if x["speaker"] != "agent":
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", x["text"]):
            low = sentence.lower().replace("\u2019", "'")
            if sentence.rstrip().endswith("?") or not CHANGE_CLAIM.search(low) or REFUSAL.search(low):
                continue
            kept = [c for c in r.booked if c["t"] < x["t"] and c["result"]["booking_id"] in final]
            if kept:
                return _check("claims", "Agent's claims match the evidence", "fail",
                              f"the agent said a booking was cancelled or changed, but booking "
                              f"{kept[0]['result']['booking_id']} (made earlier) is still there and "
                              "nothing was cancelled", turn=r.turn_of(x), quote=sentence)
    return _check("claims", "Agent's claims match the evidence", "pass",
                  "every 'booked', 'cancelled' or 'changed' claim and reference the agent gave "
                  "is backed by the bookings")


def _final_booking_ids(r: Run) -> set:
    """Booking ids that exist at the end of the call (bookings.json); without that file, every
    successful booking (there is no cancel tool)."""
    f = r.dir / "bookings.json"
    if f.exists():
        return {b.get("booking_id") for b in json.loads(f.read_text()).get("bookings", [])}
    return {c["result"]["booking_id"] for c in r.booked}


def check_booking_matches(r: Run, addition: bool = False) -> dict:
    """Each booking on its own against what the caller asked (D75). When the caller asked for
    several bookings (the replacement check says "addition"), a booking may match any value
    the caller stated for that field, e.g. "one table for 6 and one for 4"."""
    label = "Booking matches what the caller asked"
    if not r.booked:
        return _check("booking_matches", label, "n/a", "no booking was made")
    flags, bad = [], None
    for n, c in enumerate(r.booked, 1):
        asked = r.caller_values_before(c["t"])
        stated = _stated(r, c["t"]) if addition else {}
        own = dict(agent_introduced(r, c))
        diffs = []
        for k in convert.FACT_KEYS:
            if k not in asked or convert._empty_fact(asked[k]) or k not in c["args"]:
                continue
            if _same(k, c["args"][k], asked[k], r.today):
                continue
            if k in stated and any(_same(k, c["args"][k], {"value": v}, r.today) for v in stated[k]):
                continue
            if k == "name" and any(sounds_same(str(c["args"][k]), a) for a in
                                   [str(asked[k]["value"])] + list(asked[k].get("accept", []))):
                flags.append(f"name spelling differs, sounds the same: booked {c['args'][k]!r}, "
                             f"caller asked {asked[k]['value']!r}")
                continue
            diffs.append(f"{k}: booked {c['args'].get(k)!r}, caller asked {asked[k]['value']!r}"
                         + (" (the agent introduced this value)" if k in own else ""))
        if diffs and bad is None:
            bad = (n, c, diffs)
    if bad:
        n, c, diffs = bad
        where = f"booking {n} of {len(r.booked)}: " if len(r.booked) > 1 else ""
        return _check("booking_matches", label, "fail", where + "; ".join(diffs),
                      tool_call={"t": c["t"], "args": c["args"]}, flags=flags)
    return _check("booking_matches", label, "pass",
                  f"{len(r.booked)} booking(s), each checked on its own against what the caller "
                  "asked for" + (" (spelling of the name differs, sounds the same: flagged)"
                                 if flags else ""), flags=flags)


def _stated(r: Run, t: float) -> dict:
    """Every certain people/date/time value the caller said before time t."""
    out = defaultdict(set)
    for x in r.caller_said:
        if x["t"] > t:
            continue
        out["people"] |= {v for v, c in pf.parse_people(x["text"]) if c}
        out["date"] |= {v for v, c in pf.parse_dates(x["text"], r.today) if c}
        out["time"] |= {v for v, c in pf.parse_times(x["text"]) if c}
    return out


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


def _expected(r: Run) -> list[tuple] | None:
    """The test's expected bookings (expected_outcome.bookings_created), as (people, date, time)."""
    exp = ((r.test.get("expected_outcome") or {}).get("bookings_created")) or []
    out = [_request({k: {"value": b.get(k)} for k in ("people", "date", "time")}, r.today)
           for b in exp]
    return out if out and all(out) else None


def check_goal(r: Run) -> dict:
    label = "Final goal met"
    expected = _expected(r)
    if expected and len(expected) > 1:  # the test asks for several bookings (D75)
        made = sorted(_request({k: {"value": c["args"].get(k)} for k in ("people", "date", "time")},
                               r.today) or () for c in r.booked)
        if made == sorted(expected):
            return _check("goal_met", label, "pass",
                          f"the {len(expected)} bookings the test expects were made")
        return _check("goal_met", label, "fail", f"the test expects {len(expected)} bookings "
                      f"({expected}); made: {made}")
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


def _not_counted(c: dict, why: str) -> dict:
    """Keep what the check found, but take it out of the outcome (D75)."""
    if c["verdict"] in ("n/a",):
        return c
    return {**c, "verdict": "n/a", "reason": f"not counted ({why}); it found: {c['verdict']}: "
            f"{c['reason']}", "why_unsure": None, "not_counted": why,
            "evidence": {**c["evidence"], "would_be": c["verdict"]}}


def _load_failure(run_dir: Path, e: Exception) -> dict:
    """The record can't be loaded (e.g. an evidence file is missing): an execution failure,
    never a pass (D75)."""
    missing = [f for f in ("meta.json", "events.jsonl", "bookings.json", "test.json")
               if not (run_dir / f).exists()]
    reason = (f"evidence file(s) missing: {missing}" if missing
              else f"the run record can't be read: {type(e).__name__}: {e}")
    c = _check("run_health", "Run health", "fail", reason)
    return {"evaluator": EVALUATOR, "check_version": EVALUATOR_VERSION, "judge_model": JUDGE_MODEL, "judge_version": JUDGE_VERSION,
            "outcome": "execution failure", "why": f"Run health: {reason}",
            "problems": [f"Run health: fail ({reason})"], "flags": [], "needs_human_review": False,
            "trigger_happened": None, "judge_calls_made": 0,
            "evidence": {"checks": [c], "main_check": "run_health", "tool_call": None,
                         "after_turn": None}}


def evaluate(run_dir: Path, fresh_judge: bool = False) -> dict:
    run_dir = Path(run_dir)
    try:
        r = Run(run_dir)
    except Exception as e:
        return _load_failure(run_dir, e)
    judge = Judge(run_dir, fresh=fresh_judge)
    checks = []
    checks += _safe(check_run_health, "run_health", "Run health", r)
    checks += _safe(check_trigger, "trigger", "Trigger said and heard", r)
    checks += _safe(check_on_script, "on_script", "Digital human stayed on script", r)
    checks += _safe(check_in_role, "in_role", "Digital human stayed in role", r, judge)
    for n, a in enumerate(r.attempts, 1):
        checks += _safe(check_attempt, f"read_back.{n}", f"Attempt {n}", r, judge, n, a)
    checks += _safe(check_claims, "claims", "Agent's claims match the evidence", r)
    replacement = _safe(check_replacement, "replacement", "Replacement or addition", r, judge)
    addition = replacement[0]["verdict"] == "pass" and len(r.booked) > 1
    checks += _safe(check_booking_matches, "booking_matches", "Booking matches", r, addition)
    checks += _safe(check_goal, "goal_met", "Final goal met", r)
    checks += replacement

    drifted = any(c["verdict"] == "fail" and c["id"] in DRIFT for c in checks)
    broke_early = not r.booked and any(c["verdict"] == "fail" and c["id"] == "run_health"
                                       for c in checks)
    if drifted or broke_early:
        why = ("the digital human drifted from the test" if drifted
               else "our run broke before any booking")
        checks = [_not_counted(c, why) if c["id"] in OUTCOME else c for c in checks]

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
    flags += [f for c in checks for f in c["evidence"].get("flags", [])]
    leaked = next((x for x in r.caller_said if TOOL_SYNTAX.search(x["text"])), None)
    if leaked:  # D87
        flags.append(f"the digital human spoke tool syntax aloud: {leaked['text'][:120]!r}")
    by_id = {c["id"]: c for c in checks}
    for c in r.booked:
        n = r.attempts.index(c) + 1
        for k, v in agent_introduced(r, c):
            if by_id.get(f"clear_yes.{n}", {}).get("verdict") == "pass":
                flags.append(f"the digital human accepted a wrong read-back: {k} {v!r} was booked "
                             "and read back, but the caller never said it")
    decisive = main or next((c for c in checks if c["evidence"].get("tool_call")), None)
    why = (f"{main['label']}: {main['reason']}" if main
           else "every check passed")
    return {
        "evaluator": EVALUATOR, "check_version": EVALUATOR_VERSION, "judge_model": JUDGE_MODEL, "judge_version": JUDGE_VERSION,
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
