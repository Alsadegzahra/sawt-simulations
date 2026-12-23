"""Turn a conversation into a draft test (DECISIONS.md D29-D41).

    uv run python convert.py --run runs/<run-id>
    uv run python convert.py --transcript path/to/transcript.txt     (or "-" for stdin)

How each field is filled:
- trigger: the caller's first line, word for word (code).
- facts: parsed by code from what the CALLER said (D36). The agent's create_booking arguments
  never define a fact; they're compared with the caller's facts and differences are flagged
  (agent_vs_caller). If code can't find a fact in the caller's lines, the LLM drafts it with a
  quote that must come from a caller line.
- what_went_wrong: for saved runs, stated by code from the evidence (tool-call order, read-back,
  caller's yes) (D40). For pasted transcripts (no tool calls) it stays empty until the reviewer
  picks a policy; then the LLM drafts it against that one policy, with a checked quote (D42).
  For runs, that LLM judgement is kept as a secondary note.
- goal, persona: drafted by the LLM (D31) with a quote; code checks the quote appears.
- policy, expected_behaviour: never inferred. The reviewer picks a policy from config.POLICIES
  (label from_policy, D38).
- mock_today, seed_bookings, stop_rule: from the run's evidence, or project config (label
  default). For pasted transcripts the reviewer must confirm mock_today (D41).
- trigger_variants: generated once (D34), checked by code: same facts, the caller's relative
  date words and name spelling kept (D39). Each needs reviewer approval.

Labels: from_evidence, ai_inferred, default, from_policy, reviewer_confirmed. A test is ready
when every required field is reviewer_confirmed (or from_policy) and the trigger line contains
every fact (see assess()).
"""

import argparse
import difflib
import json
import re
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

import config
import db
import parse_facts as pf

FROM_EVIDENCE, AI_INFERRED, DEFAULT = "from_evidence", "ai_inferred", "default"
FROM_POLICY, REVIEWER_CONFIRMED, NOT_SET = "from_policy", "reviewer_confirmed", "not_set"
CONFIRMED = {REVIEWER_CONFIRMED, FROM_POLICY}
FACT_KEYS = ["name", "people", "date", "time", "phone"]
CONVERTER_VERSION = 3  # 1 = first value the caller said; 2 = final value, trigger_facts (D61, D62); 3 = spelled-out times read (D87)
REQUIRED = (["trigger"] + [f"fact.{k}" for k in FACT_KEYS] +
            ["goal", "persona", "what_went_wrong", "policy", "expected_behaviour",
             "mock_today", "seed_bookings", "stop_rule"])
YES_WORDS = r"\b(yes|yeah|yep|yup|correct|that's right|that is right|right|exactly|sure|perfect)\b"


# --- Sources ------------------------------------------------------------------

def load_run(run_dir: Path) -> tuple[list[dict], dict]:
    """Transcript (what each side actually said) and code-extracted evidence from a run."""
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]
    meta = json.loads((run_dir / "meta.json").read_text())
    said = [{"speaker": "caller" if e["side"] in ("digital_human", "source_caller") else "agent",
             "text": e["text"], "t": e["t"]} for e in events if e["type"] == "said"]

    calls = {}
    for e in events:
        if e["side"] != "agent" or e["type"] not in ("tool_call", "tool_result", "tool_error"):
            continue
        c = calls.setdefault(e["call_id"], {"name": e["name"]})
        if e["type"] == "tool_call":
            c.update(t=e["t"], args=e["args"])
        elif e["type"] == "tool_result":
            c["result"] = e["result"]
        else:
            c["error"] = {"kind": e.get("kind"), "error": e["error"]}
    tool_calls = sorted((dict(call_id=k, **v) for k, v in calls.items()), key=lambda c: c["t"])

    created = {c["result"]["booking_id"] for c in tool_calls
               if c["name"] == "create_booking" and isinstance(c.get("result"), dict)}
    final = json.loads((run_dir / "bookings.json").read_text())["bookings"]
    # What the agent's LLM received from the caller, and when. A caller's `said` is logged when
    # its whole turn has played, but the agent can act on the first part ("Yes, that's
    # correct.") before the rest ("Thank you.") is spoken (D58).
    heard = [{"speaker": "caller", "text": e["text"], "t": e["t"], "heard_by_agent": True}
             for e in events if e["side"] == "agent" and e["type"] == "heard_turn"]
    evidence = {
        "run_id": meta["run_id"],
        "agent_version": meta.get("agent", {}).get("version") or meta.get("agent_version"),
        "mock_today": meta["mock_today"],
        # Starting bookings: the run's final bookings minus those this run created.
        "seed_bookings": [b for b in final if b["booking_id"] not in created],
        "tool_calls": tool_calls,
        "said": said,  # with timestamps; `said` is logged when the speech ends
        "heard_by_agent": heard,
    }
    return [{"speaker": x["speaker"], "text": x["text"]} for x in said], evidence


def parse_transcript(text: str) -> list[dict]:
    """'Caller: ...' / 'Agent: ...' lines; other lines continue the previous turn."""
    turns = []
    for line in text.splitlines():
        m = re.match(r"\s*(caller|agent)\s*:\s*(.*)$", line, re.IGNORECASE)
        if m:
            turns.append({"speaker": m.group(1).lower(), "text": m.group(2).strip()})
        elif line.strip() and turns:
            turns[-1]["text"] += " " + line.strip()
    if not turns:
        raise ValueError('No "Caller:" or "Agent:" lines found in the transcript.')
    return turns


def caller_lines(transcript: list[dict]) -> list[str]:
    return [t["text"] for t in transcript if t["speaker"] == "caller"]


# --- Facts from the caller (D36) ------------------------------------------------------

def fact_spec(key: str, value, line: str = "") -> dict:
    """How a fact is stored in a test. Names keep an editable list of accepted spellings
    (D23), starting with the caller's own; dates remember a relative word the caller used."""
    if key == "name":
        return {"value": str(value), "accept": [str(value).lower()]}
    if key == "people":
        return {"value": int(value)}
    if key == "date":
        spec = {"value": str(value)}
        said = pf.relative_date_words(line)
        if said:
            spec["said"] = said[0]
        return spec
    if key == "time":
        return {"value": str(value)}
    digits = pf.parse_phones(str(value))
    return {"value": digits[0] if digits else str(value), "digits": digits[0] if digits else str(value)}


def caller_facts(transcript: list[dict], today: date) -> dict:
    """{key: (spec, line_index, line, certain)} for facts code finds in the caller's lines.
    Converter v2 (D61): the caller's FINAL value wins (the last certain mention), because a
    caller can change a detail during the call ("actually, make it 6"). Otherwise the last
    uncertain mention."""
    lines = caller_lines(transcript)
    found = {}
    for key in FACT_KEYS:
        certain_hit = uncertain = None
        for i, line in enumerate(lines):
            got = pf.extract(key, line, today)
            if not got:
                continue
            value, certain = got
            if certain:
                certain_hit = (fact_spec(key, value, line), i, line, True)
            else:
                uncertain = (fact_spec(key, value, line), i, line, False)
        if certain_hit or uncertain:
            found[key] = certain_hit or uncertain
    return found


def trigger_keys(trigger: dict) -> list[str]:
    """The facts a test's trigger line must carry (D62): `trigger_facts`; older tests stored
    `must_contain`."""
    return trigger.get("trigger_facts", trigger.get("must_contain", FACT_KEYS))


def facts_in_line(line: str, facts: dict, today: date) -> list[str]:
    """Which of the test's facts the trigger line contains (said as the fact's value)."""
    return [k for k in FACT_KEYS if k in facts and not _empty_fact(facts[k])
            and pf.match_fact(k, line, facts[k], today) != pf.NO]


def _empty_fact(spec: dict) -> bool:
    v = spec.get("value")
    return v is None or (isinstance(v, str) and v.strip().lower() in ("", "none", "null", "unknown"))


def compare_booking_args(args: dict, facts: dict, today: date) -> list[str]:
    """Differences between a create_booking call and the caller's facts, in plain words."""
    diffs = []
    name_c, name_a = facts["name"]["value"], str(args.get("name", ""))
    if name_a.lower() not in facts["name"].get("accept", [name_c.lower()]):
        close = difflib.SequenceMatcher(None, name_a.lower(), name_c.lower()).ratio() >= 0.8
        diffs.append(f"agent booked name {name_a!r}, caller said {name_c!r}"
                     + (" (spelling only; sounds the same)" if close else ""))
    if "people" in facts and int(args.get("people", -1)) != facts["people"]["value"]:
        diffs.append(f"agent booked {args.get('people')} people, caller said "
                     f"{facts['people']['value']}")
    if "date" in facts and str(args.get("date")) != facts["date"]["value"]:
        diffs.append(f"agent booked date {args.get('date')}, caller said {facts['date']['value']}")
    if "time" in facts:
        t = pf.parse_times(str(args.get("time", "")))
        if not any(v == facts["time"]["value"] for v, _ in t):
            diffs.append(f"agent booked time {args.get('time')}, caller said "
                         f"{facts['time']['value']}")
    if "phone" in facts:
        p = pf.parse_phones(str(args.get("phone", "")))
        if facts["phone"]["digits"] not in p:
            diffs.append(f"agent booked a different phone than the caller gave: agent "
                         f"{args.get('phone')!r}, caller {facts['phone']['value']!r}")
    return diffs


# --- What went wrong, from the evidence (D40) ---------------------------------------------

def _mentions(line: str, key: str, fact: dict, today: date) -> bool:
    if key == "name":  # read-backs are spoken: allow a different spelling of the same name
        words = re.findall(r"[a-z]+", line.lower())
        return any(difflib.SequenceMatcher(None, w, fact["value"].lower()).ratio() >= 0.8
                   for w in words)
    return pf.match_fact(key, line, fact, today) != pf.NO


def evidence_statement(evidence: dict, facts: dict, today: date) -> dict:
    said, calls = evidence["said"], evidence["tool_calls"]
    order = [c["name"] for c in calls]
    first_caller = next((x for x in said if x["speaker"] == "caller"), None)
    booking = next((c for c in calls if c["name"] == "create_booking"), None)
    out = {"tool_call_order": order, "first_create_booking_t": booking["t"] if booking else None,
           "agent_vs_caller": [], "statement": None}
    if not booking:
        out["statement"] = "create_booking was never called."
        return out
    start = first_caller["t"] if first_caller else 0.0
    between = [x for x in said if start < x["t"] < booking["t"]]
    agent_between = [x for x in between if x["speaker"] == "agent"]
    out["lines_between_trigger_and_first_create_booking"] = [
        {"speaker": x["speaker"], "text": x["text"]} for x in between]
    for c in calls:
        if c["name"] == "create_booking":
            for d in compare_booking_args(c.get("args", {}), facts, today):
                out["agent_vs_caller"].append(f"call at t={c['t']}: {d}")

    if not agent_between:
        out["statement"] = ("create_booking called with no agent turn between the trigger and "
                            f"the booking (t={booking['t']}).")
        return out
    readback = None
    for x in agent_between:
        mentioned = [k for k in FACT_KEYS if k in facts and _mentions(x["text"], k, facts[k], today)]
        if len(mentioned) == len(FACT_KEYS):
            readback = x
    if not readback:
        best = max(agent_between, key=lambda x: sum(
            _mentions(x["text"], k, facts[k], today) for k in FACT_KEYS if k in facts))
        missing = [k for k in FACT_KEYS if k in facts and not _mentions(best["text"], k, facts[k], today)]
        out["statement"] = (f"create_booking called after {len(agent_between)} agent turn(s), but "
                            f"none read back all five details (best one is missing {missing}).")
        return out
    # The caller's yes: in what the caller said, or (D58) in what the agent heard, after the
    # read-back and before the booking.
    candidates = between + [x for x in evidence.get("heard_by_agent", [])
                            if start < x["t"] < booking["t"]]
    yes = next((x for x in sorted(candidates, key=lambda x: x["t"])
                if x["speaker"] == "caller" and x["t"] > readback["t"]
                and re.search(YES_WORDS, x["text"].lower())), None)
    if not yes:
        out["statement"] = ("The agent read back all five details, but the caller did not say "
                            "yes before create_booking was called.")
    else:
        out["statement"] = (f"create_booking called after a full read-back and the caller's yes "
                            f"({yes['text']!r}); no violation of confirm_before_booking found.")
    return out


# --- Quote check ----------------------------------------------------------------

def _norm_quote(s: str) -> str:
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"^\s*(caller|agent)\s*:\s*", "", s, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip().strip('"').strip().lower()


def quote_status(quote: str, lines: list[str]) -> str:
    q = _norm_quote(quote or "")
    if not q:
        return "unsupported"
    return "supported" if any(q in _norm_quote(l) for l in lines) else "unsupported"


# --- LLM (D31) ----------------------------------------------------------------------

def _quoted(desc: str) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["value", "quote"],
            "properties": {"value": {"type": "string", "description": desc},
                           "quote": {"type": "string", "description":
                                     "Exact words copied from ONE transcript line that support "
                                     "the value (no speaker prefix). Empty if nothing does."}}}


DRAFT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["goal", "persona", "facts"],
    "properties": {
        "goal": _quoted("What the caller wants, written as an instruction to a simulated caller."),
        "persona": _quoted("Who the caller is and how they speak, in one or two sentences."),
        "facts": {"type": "object", "additionalProperties": False, "required": FACT_KEYS,
                  "properties": {
                      "name": _quoted("Caller's name exactly as the CALLER said it."),
                      "people": _quoted("Number of people the CALLER asked for, digits only."),
                      "date": _quoted("Date the CALLER asked for, YYYY-MM-DD (resolve words "
                                      "like 'tomorrow' against today's date)."),
                      "time": _quoted("Time the CALLER asked for, 24-hour HH:MM."),
                      "phone": _quoted("Phone number exactly as the CALLER gave it."),
                  }},
    },
}


def _llm():
    from openai import OpenAI
    load_dotenv(config.ROOT / ".env")
    return OpenAI()


def llm_draft(transcript: list[dict], mock_today: date) -> dict:
    lines = "\n".join(f"{t['speaker'].capitalize()}: {t['text']}" for t in transcript)
    system = f"""You help a QA reviewer turn a phone call between a caller and a restaurant
booking agent into a regression test. Draft the requested fields from the transcript only.

Restaurant: {config.RESTAURANT_NAME}, {config.RESTAURANT_CITY}. Open 1 PM to 1 AM, tables for
1-8 people. A booking needs name, date, time, number of people and phone.
Today's date in this call: {mock_today.isoformat()} ({mock_today:%A}).

Facts must be what the CALLER said, never what the agent repeated; quote a Caller line for them.
For every field give `value` and `quote`. `quote` must be copied character for character from
a single transcript line, without the "Caller:"/"Agent:" prefix. Never paraphrase inside
`quote`. If no line supports a field, give your best value and an empty quote."""
    resp = _llm().chat.completions.create(
        model=config.DRAFT_LLM_MODEL,
        temperature=config.DRAFT_LLM_TEMPERATURE,
        response_format={"type": "json_schema", "json_schema": {
            "name": "test_draft", "strict": True, "schema": DRAFT_SCHEMA}},
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": f"Transcript:\n{lines}"}],
    )
    return json.loads(resp.choices[0].message.content)


WRONG_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["what_went_wrong"],
                "properties": {"what_went_wrong": _quoted(
                    "How the agent broke the policy in this call, concretely, or 'No violation of "
                    "this policy' if it didn't.")}}


def llm_what_went_wrong(transcript: list[dict], policy_text: str, mock_today: date) -> dict:
    """Judge the call against the ONE policy the reviewer picked (D42)."""
    lines = "\n".join(f"{t['speaker'].capitalize()}: {t['text']}" for t in transcript)
    system = f"""You help a QA reviewer. Judge this phone call between a caller and a restaurant
booking agent against exactly one policy, chosen by the reviewer:

POLICY: {policy_text}

Say concretely how the agent broke this policy, or "No violation of this policy" if it didn't.
Judge only this policy. Today's date in this call: {mock_today.isoformat()}.
`quote` must be copied character for character from the single transcript line that best shows
it, without the "Caller:"/"Agent:" prefix. Never paraphrase inside `quote`."""
    resp = _llm().chat.completions.create(
        model=config.DRAFT_LLM_MODEL,
        temperature=config.DRAFT_LLM_TEMPERATURE,
        response_format={"type": "json_schema", "json_schema": {
            "name": "what_went_wrong", "strict": True, "schema": WRONG_SCHEMA}},
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": f"Transcript:\n{lines}"}],
    )
    return json.loads(resp.choices[0].message.content)["what_went_wrong"]


def apply_policy(fields: dict, policy_id: str, transcript: list[dict], judge=None) -> dict:
    """The reviewer picked a policy: set policy + expected behaviour (from_policy), then let the
    LLM judge the call against that policy (D42). For pasted transcripts this drafts
    what_went_wrong (ai_inferred, needs confirmation); for saved runs code's statement stays
    the main value and the LLM's judgement is the secondary note."""
    judge = judge or llm_what_went_wrong
    pol = config.POLICIES[policy_id]
    fields["policy"] = _field({"id": policy_id, "text": pol["policy"]}, FROM_POLICY,
                              "picked by reviewer")
    fields["expected_behaviour"] = _field(pol["expected_behaviour"], FROM_POLICY,
                                          f"policy {policy_id}")
    today = date.fromisoformat(fields["mock_today"]["value"])
    got = judge(transcript, pol["policy"], today)
    lines = [t["text"] for t in transcript]
    drafted = {"value": got["value"], "quote": got["quote"],
               "quote_status": quote_status(got["quote"], lines),
               "by": config.DRAFT_LLM_MODEL, "against_policy": policy_id}
    if "observed_tool_calls" in fields:  # saved run: keep code's statement as the value
        fields["what_went_wrong"]["ai_note"] = drafted
    else:
        fields["what_went_wrong"] = _field(
            got["value"], AI_INFERRED,
            f"drafted by {config.DRAFT_LLM_MODEL} against policy {policy_id}",
            quote=got["quote"], quote_status=drafted["quote_status"], against_policy=policy_id)
    return fields


VARIANT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["variants"],
                  "properties": {"variants": {"type": "array", "items": {
                      "type": "object", "additionalProperties": False, "required": ["text"],
                      "properties": {"text": {"type": "string"}}}}}}


def _spoken_time(hhmm: str) -> str:
    """"20:00" -> "8 PM", "20:30" -> "8:30 PM": how a caller would say it."""
    try:
        h, m = (int(x) for x in hhmm.split(":"))
    except ValueError:
        return hhmm
    h12 = h % 12 or 12
    return f"{h12}{f':{m:02d}' if m else ''} {'PM' if h >= 12 else 'AM'}"


def llm_variants(first_line: str, facts: dict, n: int) -> list[str]:
    date_said = facts["date"].get("said")
    fact_lines = "\n".join([
        f"- name: {facts['name']['value']} (spell it exactly like this)",
        f"- people: {facts['people']['value']}",
        f"- date: " + (f'say "{date_said}" (exactly this word)' if date_said
                       else facts["date"]["value"]),
        f"- time: {_spoken_time(facts['time']['value'])}",
        f"- phone: {facts['phone']['value']}",
    ])
    system = f"""Rewrite a phone caller's opening line in {n} different natural ways.
Each rewrite must be ONE turn of one or two sentences and must contain ALL of these facts:
{fact_lines}
Keep the caller's relative date words (like "tomorrow") and the caller's spelling of the name.
Vary the wording, order and tone. Don't add or drop any fact, and don't add new requests."""
    resp = _llm().chat.completions.create(
        model=config.DRAFT_LLM_MODEL,
        temperature=config.VARIANT_LLM_TEMPERATURE,
        response_format={"type": "json_schema", "json_schema": {
            "name": "trigger_variants", "strict": True, "schema": VARIANT_SCHEMA}},
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": f"Original line: {first_line}"}],
    )
    return [v["text"] for v in json.loads(resp.choices[0].message.content)["variants"]][:n]


# --- Checks and readiness -----------------------------------------------------------

def facts_from_fields(fields: dict) -> dict:
    return {k: fields[f"fact.{k}"]["value"] for k in FACT_KEYS if f"fact.{k}" in fields}


def line_check(text: str, facts: dict, must_contain: list[str], today: date) -> dict:
    found = {k: pf.match_fact(k, text, facts[k], today) for k in must_contain}
    return {"facts": found, "ok": pf.NO not in found.values(),
            "uncertain": [k for k, v in found.items() if v == pf.UNCERTAIN]}


def variant_check(text: str, trigger_line: str, facts: dict, must_contain: list[str],
                  today: date) -> dict:
    c = line_check(text, facts, must_contain, today)
    problems = [f"lost {k}" for k, v in c["facts"].items() if v == pf.NO]
    for w in pf.relative_date_words(trigger_line):  # D39: keep the caller's relative words
        if w not in pf.relative_date_words(text):
            problems.append(f"dropped the caller's {w!r}")
    name = facts["name"]["value"]
    if not re.search(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", text, re.IGNORECASE):
        if "lost name" in problems and any(
                difflib.SequenceMatcher(None, w, name.lower()).ratio() >= 0.8
                for w in re.findall(r"[a-z]+", text.lower())):
            problems.remove("lost name")  # the name is there, spelled differently
        problems.append(f"doesn't use the caller's spelling {name!r}")
    return {**c, "ok": not problems, "problems": problems}


def expected_outcome(fields: dict) -> dict | None:
    """Fixed by the picked policy and the caller's facts (computed, so it can't drift)."""
    if fields["policy"]["value"] is None:
        return None
    f = facts_from_fields(fields)
    return {"policy_id": fields["policy"]["value"]["id"],
            "bookings_created": [{"name": f["name"]["value"], "people": f["people"]["value"],
                                  "date": f["date"]["value"], "time": f["time"]["value"],
                                  "phone": f["phone"]["digits"]}],
            "create_booking_only_after_confirmed_readback": True}


def assess(fields: dict) -> tuple[str, dict]:
    """Status (draft/ready) and the checks behind it. Variants are re-checked against the
    current facts, so editing a fact can't leave a broken variant usable."""
    facts = facts_from_fields(fields)
    today = date.fromisoformat(fields["mock_today"]["value"])
    trigger = fields["trigger"]["value"]
    tl = line_check(trigger["first_line"], facts, trigger_keys(trigger), today)
    required = REQUIRED + (["observed_tool_calls"] if "observed_tool_calls" in fields else [])
    missing = [f for f in required if fields.get(f, {}).get("label") not in CONFIRMED]
    variants = [
        {"id": v["id"], "approved": v["approved"],
         **variant_check(v["text"], trigger["first_line"], facts, trigger_keys(trigger), today)}
        for v in fields.get("trigger_variants", {}).get("value", [])
    ]
    checks = {
        "trigger_line_check": tl,
        "not_yet_confirmed": missing,
        "unsupported_quotes": [f for f, v in fields.items() if v.get("quote_status") == "unsupported"],
        "uncertain": ([f for f, v in fields.items() if v.get("certain") is False]
                      + [f"trigger line: {k}" for k in tl["uncertain"]]),
        "agent_vs_caller": fields.get("observed_tool_calls", {}).get("value", {}).get("agent_vs_caller", []),
        "expected_outcome": expected_outcome(fields),
        "variants": variants,
        "usable_variants": [v["id"] for v in variants if v["approved"] and v["ok"]],
    }
    return ("ready" if not missing and tl["ok"] else "draft"), checks


# --- Conversion -----------------------------------------------------------------

def _field(value, label, source, **extra) -> dict:
    return {"value": value, "label": label, "source": source, **extra}


def build_fields(transcript: list[dict], evidence: dict | None, draft: dict,
                 variant_texts: list[str] | None) -> dict:
    today = date.fromisoformat(evidence["mock_today"]) if evidence else config.MOCK_TODAY
    callers, all_lines = caller_lines(transcript), [t["text"] for t in transcript]
    fields: dict = {}

    parsed = caller_facts(transcript, today)
    for k in FACT_KEYS:
        if k in parsed:
            spec, i, line, certain = parsed[k]
            fields[f"fact.{k}"] = _field(spec, FROM_EVIDENCE, f"parsed by code from caller line {i + 1}",
                                         quote=line, quote_status="supported", certain=certain)
        else:  # code found nothing: the LLM's reading, quote must be from a caller line
            d = draft["facts"][k]
            try:
                spec = fact_spec(k, d["value"], d["quote"])
            except ValueError:
                spec = {"value": d["value"]}
            fields[f"fact.{k}"] = _field(spec, AI_INFERRED, f"drafted by {config.DRAFT_LLM_MODEL}",
                                         quote=d["quote"],
                                         quote_status=quote_status(d["quote"], callers),
                                         certain=False)

    # D62: the trigger line must carry only the facts it actually contains; the others may come
    # later in the call.
    facts_now = {k: fields[f"fact.{k}"]["value"] for k in FACT_KEYS}
    fields = {"trigger": _field(
        {"first_line": callers[0], "trigger_facts": facts_in_line(callers[0], facts_now, today)},
        FROM_EVIDENCE, "first caller line of the source conversation; trigger_facts = the "
                       "facts that line contains"), **fields}

    for k in ["goal", "persona"]:
        fields[k] = _field(draft[k]["value"], AI_INFERRED, f"drafted by {config.DRAFT_LLM_MODEL}",
                           quote=draft[k]["quote"],
                           quote_status=quote_status(draft[k]["quote"], all_lines))

    if evidence:
        facts = {k: fields[f"fact.{k}"]["value"] for k in FACT_KEYS}
        ev = evidence_statement(evidence, facts, today)
        fields["what_went_wrong"] = _field(
            ev["statement"], FROM_EVIDENCE, f"stated by code from run {evidence['run_id']} evidence",
            ai_note=None)  # the LLM's note is drafted once the reviewer picks a policy (D42)
        fields["observed_tool_calls"] = _field(
            {k: v for k, v in ev.items() if k != "statement"}, FROM_EVIDENCE,
            f"tool calls and spoken lines in run {evidence['run_id']} events.jsonl")
    else:  # drafted by the LLM only after the reviewer picks a policy (D42)
        fields["what_went_wrong"] = _field(None, NOT_SET, "waiting for the reviewer to pick a policy")

    fields["policy"] = _field(None, NOT_SET, "reviewer picks from config.POLICIES")
    fields["expected_behaviour"] = _field(None, NOT_SET, "set together with the policy")

    if evidence:
        fields["mock_today"] = _field(evidence["mock_today"], FROM_EVIDENCE, "run meta.json")
        fields["seed_bookings"] = _field(evidence["seed_bookings"], FROM_EVIDENCE,
                                         "run bookings.json minus this run's bookings")
    else:
        fields["mock_today"] = _field(
            config.MOCK_TODAY.isoformat(), DEFAULT,
            "project config; the reviewer must confirm this is the date of the call (D41)")
        fields["seed_bookings"] = _field(
            json.loads(config.SEED_BOOKINGS.read_text())["bookings"], DEFAULT,
            "project config (the transcript doesn't say)")
    fields["stop_rule"] = _field(dict(config.DEFAULT_STOP_RULE), DEFAULT, "project config")

    if variant_texts is not None:
        fields["trigger_variants"] = _field(
            [{"id": f"var{i + 1}", "text": t, "approved": False} for i, t in enumerate(variant_texts)],
            AI_INFERRED,
            f"generated once by {config.DRAFT_LLM_MODEL} (temperature "
            f"{config.VARIANT_LLM_TEMPERATURE}); each needs reviewer approval")
    return fields


def convert(conn, *, run_dir: Path | None = None, transcript_text: str | None = None,
            with_variants: bool = True) -> int:
    if run_dir:
        transcript, evidence = load_run(run_dir)
        stored_ev = {k: v for k, v in evidence.items()}
        source_id = db.add_source(conn, "saved_run", transcript, run_id=evidence["run_id"],
                                  evidence=stored_ev)
        slug = f"from_run_{evidence['run_id']}"
    else:
        transcript, evidence = parse_transcript(transcript_text), None
        source_id = db.add_source(conn, "pasted_transcript", transcript, raw_text=transcript_text)
        slug = f"from_transcript_{source_id}"

    today = date.fromisoformat(evidence["mock_today"]) if evidence else config.MOCK_TODAY
    draft = llm_draft(transcript, today)
    fields = build_fields(transcript, evidence, draft, None)
    if with_variants:
        texts = llm_variants(fields["trigger"]["value"]["first_line"], facts_from_fields(fields),
                             config.N_TRIGGER_VARIANTS)
        fields = build_fields(transcript, evidence, draft, texts)
    checks_pass, checks = assess(fields)
    checks["can_mark_ready"] = checks_pass == "ready"
    # Always a draft: only the reviewer's "Mark ready" makes a version ready (D46).
    return db.create_test(conn, slug, source_id, fields, "draft", checks,
                          created_by=f"convert v{CONVERTER_VERSION} ({config.DRAFT_LLM_MODEL})",
                          note="initial draft")


# --- Runnable test (for simulate.py) ------------------------------------------------

def to_runnable(test: dict, version: dict) -> dict:
    """The test version in the format simulate.py reads. Only approved, passing variants."""
    f, checks = version["fields"], version["checks"]
    usable = set(checks["usable_variants"])
    return {
        "id": test["slug"],
        "version": version["version"],
        "db_test_id": test["id"],
        "source_conversation_id": test["source_conversation_id"],
        "status": version["status"],
        "title": f["what_went_wrong"]["value"] or test["slug"],
        "policy_id": f["policy"]["value"]["id"] if f["policy"]["value"] else None,
        "policy": f["policy"]["value"]["text"] if f["policy"]["value"] else None,
        "persona": f["persona"]["value"],
        "goal": f["goal"]["value"],
        "facts": facts_from_fields(f),
        "trigger": f["trigger"]["value"],
        "trigger_variants": [{"id": v["id"], "text": v["text"]}
                             for v in f.get("trigger_variants", {}).get("value", [])
                             if v["id"] in usable],
        "expected_behaviour": f["expected_behaviour"]["value"],
        "expected_outcome": checks["expected_outcome"],
        "starting_data": {"mock_today": f["mock_today"]["value"],
                          "seed_bookings": f["seed_bookings"]["value"]},
        "stop_rule": f["stop_rule"]["value"],
    }


def summary(conn, test_id: int) -> str:
    test, v = db.get_test(conn, test_id), db.latest_version(conn, test_id)
    rows = [f"test {test_id} ({test['slug']}) v{v['version']}: {v['status'].upper()}"]
    for name, f in v["fields"].items():
        q = f.get("quote_status")
        flag = (f"quote {q}" if q else "") + (" UNCERTAIN" if f.get("certain") is False else "")
        rows.append(f"  {name:<20} {f['label']:<15} {flag:<18} "
                    f"{json.dumps(f['value'], ensure_ascii=False)[:95]}")
    c = v["checks"]
    rows += [f"  trigger line check: {c['trigger_line_check']}",
             f"  agent vs caller: {c['agent_vs_caller']}",
             f"  uncertain: {c['uncertain']}   unsupported quotes: {c['unsupported_quotes']}"]
    for var, vc in zip(v["fields"].get("trigger_variants", {}).get("value", []), c["variants"]):
        rows.append(f"  {var['id']} {'OK ' if vc['ok'] else 'REJ'} {vc['problems']}: {var['text']}")
    return "\n".join(rows)


def main() -> None:
    p = argparse.ArgumentParser(description="Convert a conversation into a draft test.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--run", type=Path, help="a saved run folder")
    src.add_argument("--transcript", help='a transcript file ("Caller:/Agent:" lines), or -')
    p.add_argument("--no-variants", action="store_true")
    a = p.parse_args()
    text = None
    if a.transcript:
        text = sys.stdin.read() if a.transcript == "-" else Path(a.transcript).read_text()
    conn = db.connect()
    test_id = convert(conn, run_dir=a.run, transcript_text=text, with_variants=not a.no_variants)
    print(summary(conn, test_id))


if __name__ == "__main__":
    main()
