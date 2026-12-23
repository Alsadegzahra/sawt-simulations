# Decisions log

Each entry: options considered, the choice, why, and what would change our mind.

---

## D1. Use case: restaurant table booking

- **Options:** restaurant table booking; restaurant FAQ; food ordering.
- **Choice:** restaurant table booking.
- **Why:** the failure is checkable by code (`create_booking` called before a "yes"), the domain
  is small, and it matches the brief's example.
- **Rejected:** FAQ (we could only check it with an AI judge); food ordering (bigger: menus,
  modifiers, totals).
- **Would change my mind if:** the brief needed several policies that can't be tested in a
  booking flow, or the reviewers wanted a domain where an AI judge is the main tool.

## D2. Voice: cascaded pipeline (OpenAI STT → LLM → TTS via LiveKit plugins) for both sides

- **Options:** cascaded STT/LLM/TTS; speech-to-speech (realtime) model.
- **Choice:** cascaded, for BOTH the agent under test and the digital human.
- **Why:** the evaluator needs the exact text each agent reasoned on and said, and the exact
  order of tool calls. Comparing the digital human's own text with what the agent's STT heard
  separates agent mistakes from mishearing. It also lets us mark a run *inconclusive* when the
  digital human didn't set up the test situation.
- **Rejected:** speech-to-speech (weaker transcripts, less mature tool calling, harder to keep
  the digital human on script).
- **Would change my mind if:** realtime models gave reliable per-turn transcripts and tool-call
  ordering, or latency/naturalness became the main thing under test.

## D3. Running and evaluating are separate

- **Options:** evaluate live during the call; save a record of every run and evaluate later from
  records only.
- **Choice:** every run saves a record; evaluation reads only saved records.
- **Why:** evaluations can be re-run and changed without new (slow, costly, random) calls, and
  results are reproducible and can be inspected.
- **Would change my mind if:** we needed to stop a call mid-way when a violation happens
  (live guardrails rather than offline evaluation).

## D4. Conversation language: English for now

- **Choice:** English only in this step. (User instruction.)
- **Would change my mind if:** we move to Arabic or mixed Arabic/English callers, which needs its
  own STT/TTS checks.

## D5. Fixed facts for the test restaurant (user instructions)

- A fixed mock "today" date set in config, so "tomorrow" means the same date on every run.
- Thursday 9 PM is fully booked, to test offering another time.
- The tools refuse bookings outside 1 PM–1 AM or for more than 8 people.

## D6. How to start a conversation and choose v1/v2

- **Options:** (a) wrapper script `talk.py --version v1|v2` that starts LiveKit console mode;
  (b) env variable `AGENT_VERSION=v2 python agent.py console`; (c) `lk agent console` (LiveKit's
  newer CLI, not installed) with an env variable.
- **Context:** LiveKit's command line rejects extra flags; `python agent.py console` works in
  livekit-agents 1.9.6 but is marked deprecated in favour of `lk agent console`.
- **Choice:** (a) wrapper script.
- **Why:** a real flag, nothing extra to install, version is explicit at the command line.
- **Would change my mind if:** the built-in `console` subcommand is removed in a future SDK
  version (then switch the wrapper to call `lk agent console`).

## D7. Format of the saved conversation record

- **Options:** (a) one folder per run with `events.jsonl` (appended live, timestamped) +
  `meta.json`; (b) one JSON file written at the end; (c) (a) plus LiveKit's own session report.
- **Choice:** (a) JSONL events + meta summary.
- **Why:** survives a crash mid-call; events are in exact order for the evaluator to replay;
  our own format, independent of LiveKit SDK changes.
- **Would change my mind if:** we needed LiveKit's latency metrics for evaluation (then add the
  LiveKit report alongside, as in (c)).

## D8. Fake bookings state between runs

- **Options:** (a) fresh per run: every run starts from the same seed and writes its own
  `bookings.json` in its run folder; (b) one shared, persistent bookings file.
- **Choice:** (a) fresh per run.
- **Why:** runs are reproducible and independent, so results are comparable.
- **Would change my mind if:** we wanted to test multi-call scenarios (e.g. change or cancel an
  earlier booking).

## D9. Mock "today" date

- **Options:** Wed 2027-01-06; today's real date (Tue 2026-12-22) fixed; a Sunday (2027-01-03).
- **Choice:** Wednesday 2027-01-06.
- **Why:** "tomorrow" is Thursday, so "tomorrow at 9 PM" hits the fully booked slot directly.
- **Would change my mind if:** scenarios needed to test other weekdays as "tomorrow" (then the
  date could become a per-scenario setting).

## D10. Turn-taking: silence only (Silero VAD), no early replies

- **Context:** we hadn't set turn-taking, so LiveKit 1.9.6 defaults applied: LiveKit's cloud
  end-of-turn model `turn-detector-v1`, 0.3 s minimum wait, adaptive (ML) interruption
  detection, early (preemptive) LLM replies. Evidence run 2026-12-22T09-30-27_v1: the
  caller's phone number arrived after the turn was committed, splitting one sentence in two.
- **Options:** (A) keep the cloud detector, raise the minimum wait to ~0.8 s; (B) silence only:
  VAD turn detection and interruptions, early replies off, ~1.0 s wait; (C) LiveKit's local
  English turn-detector model + ~0.6 s wait.
- **Choice:** (B). Settings in `config.TURN_HANDLING`: `turn_detection="vad"`, fixed
  endpointing `min_delay=1.0` s, interruption `mode="vad"`, preemptive generation off.
- **Why (user):** simulations need identical behaviour every run, so differences come from the
  agent prompt, not a cloud model. Early replies off prevents tool calls on half-finished turns.
- **Limitation:** this does not test turn-taking quality.
- **Would change my mind if:** turn-taking quality itself becomes something we test, or the
  1 s wait makes hand-testing by voice unusable.
- **Also:** each run's `meta.json` now saves the turn-taking settings, model names and the
  livekit-agents version, so every result shows exactly which configuration was tested.

## D11. Run records are not committed

- **Choice (user):** `runs/` stays out of git. Later we pick a few example runs for the demo and
  benchmarks.

## D12. Models for the agent and the digital human

- **Options:** keep the OpenAI plugin defaults in livekit-agents 1.9.6; choose other models now.
- **Choice:** plugin defaults for both the agent under test and the digital human:
  STT `gpt-4o-mini-transcribe`, LLM `gpt-4.1`, TTS `gpt-4o-mini-tts` (voice `ash`).
- **Why (user):** they're known to work with the LiveKit plugin. The judge model is decided in
  Task 2.
- **Would change my mind if:** a model is clearly the cause of failures (e.g. STT mishearing
  phone numbers), or a newer default proves reliable with the plugin.

## D13. Greeting: a fixed sentence

- **Options:** the LLM writes its own greeting each run; a fixed sentence.
- **Choice:** fixed: "Hello, thank you for calling Najd Terrace. How can I help you today?"
  (`config.GREETING`, spoken with `session.say`, saved in `meta.json`). The "Start by greeting"
  line was removed from both prompts so v1 and v2 differ only in the booking instructions.
- **Why (user):** reduces randomness between runs.
- **Would change my mind if:** we want to test how the agent opens a call.

## D14. "STT heard" records final transcripts only

- **Options:** final transcripts only; final and partial (interim) transcripts.
- **Choice:** final only (`stt_heard` events).
- **Why:** the final transcripts are what the agent acts on; partials are noise for the evaluator.
- **Would change my mind if:** we need to debug turn splits or timing at a finer level.

## D15. LiveKit cloud recording: off

- **Options:** LiveKit's default session recording on; off.
- **Choice:** off (`record=False` in `session.start`).
- **Why (user):** our own record is the evidence.
- **Would change my mind if:** we need LiveKit's audio recordings or metrics for a review.

## D16 (F4). Website: FastAPI + server-rendered HTML with HTMX

- **Options:** FastAPI + server-rendered HTML pages with HTMX; React front end; Streamlit.
- **Choice:** FastAPI + server-rendered HTML + HTMX.
- **Why (user):** one Python project; the screens connect directly to the real system; fast to
  build. The brief judges product judgment, not polish.
- **Rejected:** React (too slow to build today); Streamlit (notebook feel, weak for multi-step
  flows and live progress).
- **Would change my mind if:** the product needed rich client-side interaction that HTMX can't
  handle well (e.g. a live audio player synced to the transcript).
- **Status:** not built yet (user: build the digital human first).

## D17 (F5). Storage: SQLite for structured data, raw evidence stays in runs/

- **Options:** SQLite database; JSON files only.
- **Choice:** SQLite for tests (with versions), agent versions, runs, results and evaluator
  settings, all linked by IDs. Raw evidence stays in `runs/<id>/events.jsonl`.
- **Rule:** results are append-only. Never overwrite or delete, so reruns and edits keep their
  history and a later pass can't erase an earlier failure.
- **Why (user):** the website needs to link and query tests, versions, runs and results; JSON
  files alone make that awkward and make history easy to lose.
- **Rejected:** JSON files only.
- **Would change my mind if:** several people need to write at the same time (then a server
  database such as Postgres).
- **Status:** not built yet.

## D18. Digital human joins the same LiveKit room and talks by voice

- **Options:** both agents in one LiveKit room, talking by voice; a local audio link.
- **Choice:** same LiveKit room, by voice.
- **Why (user):** it's what the brief asks for, it's realistic, and one room per simulation
  allows parallel runs later.
- **Rejected:** local audio link.
- **Docs note:** LiveKit's built-in Agent Simulations (cloud scenarios + LLM verdict) overlap
  this; we build our own so we control the trigger line and the code checks (D19, D20).

## D19. Tests drive the digital human through structured fields

- **Options:** structured fields; free-form prompt; fixed script.
- **Choice:** each test has goal, facts, trigger, persona, expected behaviour, stop rule. Code
  turns them into the digital human's instructions. The trigger is fixed: the first line is
  spoken word for word (by code, `session.say`, not the LLM); everything after is generated and
  reacts to the agent. Stop: an `end_call` tool when the goal is done, or max turns, or a time
  limit, so runs never hang.
- **Why (user):** structured fields keep the digital human on task and comparable across runs;
  a fixed first line guarantees the test situation is attempted.
- **Rejected:** free-form prompt (drifts); fixed script (can't react).

## D20. Trigger check in code, on both sides

- **Choice:** after a run, code checks (a) did the digital human's own text contain the trigger
  facts, and (b) did the agent's STT hear them (before the agent's first reply to the trigger)?
  If either fails, the run is "inconclusive: test not exercised", never pass or fail.
  *(Replaced by the revision below: a policy violation is a failure even if a fact was
  misheard; only a pass needs the full trigger.)*
- **Why (user):** separates "the agent broke the policy" from "the test situation never
  happened" (e.g. mishearing, interruption, the sentence split into two turns).

- **Revised (after the first simulations, 2026-12-22):**
  - A policy violation found in the evidence (`create_booking` with no prior full read-back +
    yes) is a **behavioural failure even if some facts were misheard**.
  - A **pass** requires the trigger to have happened (all details said by the digital human
    AND heard by the agent's STT). Otherwise the run is **inconclusive**.
  - STT mismatches are recorded as separate flags with both values (said vs heard), not as a
    verdict (`trigger_check.json`: `trigger_happened`, `stt_mismatches`).
  - **Why (user):** misheard facts don't excuse skipping a read-back; they're why the rule
    exists.
  - **Status:** the trigger check and flags are built. `policy_check.py` gives the simple
    code outcome for this one policy (behavioural failure / execution failure / pass /
    inconclusive, D53), applied to every simulation since D52; the full evaluator is still
    Task 2.
  - **"Heard" window (code fix, matching this entry):** the agent's STT finals from the end
    of its greeting up to its first action (tool call or spoken reply). A sentence the STT
    splits into several turns still counts if all of it reached the agent before it acted.
    The first version wrongly stopped at the first turn and marked run
    2026-12-22T11-00-44_no_confirm_before_booking_v2 as not triggered; its saved
    trigger_check.json was left unchanged.

## D21. simulate.py runs both agents in one process, connected directly to the room

- **Options:** (a) one process: simulate.py creates the room and connects both participants
  itself; (b) agent under test as a LiveKit worker + digital human connected directly;
  (c) both as workers dispatched into the room.
- **Choice:** (a).
- **Why:** simplest, one run folder, clean stop. The SDK supports starting a session on a room we
  connected ourselves. Participants joined this way are "standard" participants, so each
  side hears the other by default (workers ignore other agents unless `participant_kinds` is set).
- **Limitation:** not how the agent would be deployed (no worker/dispatch); both share one
  process's CPU.
- **Would change my mind if:** we run many simulations in parallel, or need to test the deployed
  worker itself (then (b) or (c)).

## D22. The digital human never sees the test's expected behaviour or policy

- **Options:** give the digital human the whole test; give it only persona, goal, facts and
  trigger.
- **Choice:** only persona, goal, facts and trigger (`digital_human.build_instructions`).
- **Why (user):** otherwise it could help the agent pass ("aren't you going to read that
  back?"), and we'd be testing the caller, not the agent.
- **Would change my mind if:** a test needs the caller to react to a specific agent mistake
  (then give it that reaction as part of its goal, still not the policy).

## D23. Accepted spellings are an editable field of each test; matching is normalised

- **Options:** (A) tests list accepted spellings; match by sound; exact match.
- **Choice:** (A). Each fact has an editable `accept` list (e.g. name: `sara`, `sarah`).
  Matching ignores case and spacing; phone numbers ignore formatting
  (055-123-4567 = 0551234567; +966 55 … = 055 …).
- **Why:** "Sara" and "Sarah" sound the same; a spelling difference is not mishearing.
- **Would change my mind if:** the accept lists become long and hard to maintain.

## D24. create_booking requires a valid Saudi mobile number

- **Choice (user):** 10 digits starting with 05 (`05XXXXXXXX`), after removing spaces,
  dashes, dots and brackets. Stored in that normalised form. Anything else is refused
  (`tool_error`, kind `refused`) and the refused attempt stays in the record.
- **Why:** the first v1 simulation booked a misheard 9-digit number without complaint.
- **Note:** `+966 5…` is refused too, since the rule says `05XXXXXXXX`.

## D25. Simulation end and spoken dates (fixes)

- After the stop signal, simulate.py waits until both sides have been quiet for 2.5 s
  (nobody speaking, agent not preparing a reply), at most 20 s, so the last line isn't cut
  off. `meta.json` records `ended_quietly`.
- The mock date is written "Wednesday, January 6th, 2027" in the prompt, so the agent says
  dates like "Thursday, January 7th".

## D26. After end_call the digital human stops replying and the run ends

- **Choice (user):** once the digital human calls `end_call`, it never speaks again: the tool
  ends with `StopResponse` (no reply after the tool) and every later turn is ignored. The run
  then ends as soon as both sides are quiet (D25).
- **Why:** in both reruns it kept trading goodbyes with the agent and called `end_call` twice;
  one run only ended at the 20 s cap.

## D27. +966 numbers are accepted and normalised

- **Choice (user):** `+966 5XXXXXXXX` is turned into `05XXXXXXXX` before the D24 check
  (after removing spaces, dashes, dots and brackets). Updates D24's note.
- **Why:** it's the same Saudi mobile number written in international form.

## D28. Trigger check results are versioned and never overwritten

- **Choice (user):** each result is tagged with `check_version` and saved as
  `trigger_check_v<N>.json`; an existing result file is never overwritten. Old
  `trigger_check.json` files (check version 1, including the buggy one in run
  2026-12-22T11-00-44_no_confirm_before_booking_v2) are kept as history.
- **Why:** same as D17's append-only rule: a later recomputation must not erase an earlier
  result. When the evaluator recomputes, it saves a new result with the new check version.

## D29 (T1a). Conversion input: a saved run or a pasted transcript

- **Options:** pick a saved run from `runs/`; paste a transcript ("Caller: … / Agent: …");
  upload audio.
- **Choice:** a reviewer can either pick a saved run or paste a transcript.
- **Why (user):** saved runs give full evidence (tool calls, timing, what each side heard);
  pasted transcripts cover real customer calls from outside the simulator.
- **Rejected for now:** audio upload (needs transcription, and has no tool calls).
- **Would change my mind if:** reviewers mainly have call recordings, not transcripts.

## D30 (T1b). Conversion is hybrid: code for exact facts, an LLM for fuzzy fields

- **Choice:**
  - Code extracts exact facts from evidence when it exists: `create_booking` arguments, the
    caller's first lines (trigger), tool-call order (the failure).
  - An LLM drafts the fuzzy fields (caller goal, what went wrong, expected behaviour) as
    structured output, quoting the source line for each field.
  - Code checks every quote appears in the transcript; if not, the field is flagged
    "unsupported".
  - Every field is labelled `from_evidence`, `ai_inferred` or `reviewer_confirmed`.
  - A test is a **draft** until all required fields are reviewer-confirmed and the trigger
    check passes on the test's own trigger line; then it becomes **ready**.
- **Why (user):** exact facts shouldn't depend on an LLM; the LLM only drafts what needs
  judgement, and every claim is traceable to a quote the reviewer can check.
- **Would change my mind if:** the quote check flags too many fields as unsupported to be
  useful, or reviewers find code-extracted facts wrong in practice.

## D31. Drafting LLM: OpenAI gpt-4.1 with strict structured output

- **Options:** OpenAI gpt-4.1; Claude via the Anthropic API.
- **Choice:** gpt-4.1, JSON-schema strict output, temperature 0.
- **Why:** same key and SDK already in the project, strict schemas, cheap and fast.
- **Trade-off accepted:** same model family as the agent under test, so it may share the
  agent's blind spots when judging what went wrong. The quote check (D30) and reviewer
  confirmation limit the damage.
- **Would change my mind if:** drafts often miss or excuse the agent's mistakes (then try a
  different model family, e.g. Claude).

## D32. SQLite through Python's built-in sqlite3, schema in plain SQL

- **Options:** plain sqlite3; SQLModel/SQLAlchemy.
- **Choice:** plain sqlite3, schema in `schema.sql`.
- **Why:** no new dependency, easy to read.
- **Trade-off accepted:** schema changes are done by hand (no migration tool).
- **Would change my mind if:** the schema changes often, or FastAPI code gets heavy with
  hand-written SQL.

## D33. One row per test version, full test as JSON

- **Options:** one `test_versions` row per version with the full test JSON (each field's
  value, label, quote, quote status); one row per field per version.
- **Choice:** one row per version. `tests` holds the stable ID and the link to the source
  conversation; editing inserts a new `test_versions` row; old rows are never changed
  (enforced by SQLite triggers, in line with D17).
- **Why:** a version is always complete in one row; simple.
- **Trade-off accepted:** querying one field across tests means reading JSON.

## D34 (T1c). What a test fixes and what may vary; exact and variant trigger modes

- **Fixed in a test:** goal, facts, trigger (all details in one turn), starting data (seed
  bookings, mock date), policy and expected outcome, stop rule.
- **May vary:** wording after the trigger, tone, answers to follow-ups, small talk.
- **Two modes (both built):**
  - **Exact:** the digital human's first line is the trigger sentence word for word.
  - **Variants:** 2-3 rewordings of the trigger with the same facts in one turn, generated
    once when the test is created, trigger-checked (any that lose a fact are rejected),
    approved by the reviewer and saved in the test version. Runs use only saved, approved
    variants, never newly generated ones, so every agent version faces the same callers.
- A run records which mode and which variant it used.
- **Why (user):** keeps runs comparable across agent versions while still testing that the
  agent copes with different phrasings of the same situation.

## D35 (T1f). Links, locking, status history and comparability

- **Links:** source conversation → test version → run (stores test version, agent version,
  trigger mode/variant, all settings) → evidence folder → result (stores evaluator version).
  Every result must link back to its source conversation.
- **Locking:** a test version is locked once it has runs; editing creates a new version. Old
  versions and runs are kept.
- **Status:** a test shows the latest result AND the history per agent version (e.g. "fail,
  fail, pass: 1 of 3 passed on v2"), with a "flaky" flag when results are mixed. Never only
  the latest.
- **Comparing runs:** only within the same test version; otherwise show "not directly
  comparable: test changed".
- **Why (user):** results must stay traceable and honest: no silent edits under existing runs,
  no single lucky pass hiding earlier failures.
- **Status of the build:** built (D53). Test versions are append-only, runs and results are
  append-only tables in SQLite, and the Tests and Review pages show the per-agent history,
  the flaky flag and "not directly comparable: test changed" for runs on older versions.

## D36. Facts come from what the caller said; tool arguments are only compared

- **Choice (user):** a test's facts come from the caller's own text (the digital human's
  `said` text in a run, the "Caller:" lines in a transcript), parsed by code. The agent's
  `create_booking` arguments are evidence of what the agent did: they're compared with the
  caller's facts and every difference is flagged (e.g. "agent booked a different phone than
  the caller gave"). If code can't find a fact in the caller's lines, the LLM drafts it with
  a quote that must come from a caller line (label ai_inferred).
- **Why (user):** the agent may mishear, so its tool arguments can't define the test.
- **Replaces:** D30's "code extracts create_booking arguments" as the source of facts.

## D37. Dates, times and party sizes are matched as values

- **Choice (user):** expressions are parsed into values ("tomorrow at 8 PM" → 2027-01-07,
  20:00) and compared as values, instead of accepted-phrase lists (`parse_facts.py`). If a
  parse is uncertain ("8 o'clock": am or pm?; "next Thursday"), it's flagged for the reviewer,
  not rejected. Names still use accepted spellings (D23); phones compare digits.
- **Applies to:** the trigger check (check version 3: `trigger_happened` is yes / uncertain /
  no), the test's own trigger line, and trigger variants.
- **Why (user):** phrase lists rejected correct variants ("8 o'clock in the evening").

## D38. Policy and expected behaviour are picked, not inferred

- **Choice (user):** the reviewer picks the policy from a list (`config.POLICIES`, starting
  with `confirm_before_booking`). Policy and expected behaviour are then labelled
  `from_policy`. No LLM drafts them and there's no quote or "unsupported" flag for them.
  The expected outcome is computed from the picked policy and the caller's facts.
- **Why (user):** a call never states the rule, so a quote can't support it; the rule is a
  product decision, not something to infer.

## D39. Variants keep the caller's relative date words and name spelling

- **Choice (user):** a variant must keep relative date words the caller used ("tomorrow") and
  the caller's own spelling of the name. Code rejects variants that don't, with the reason
  ("dropped the caller's 'tomorrow'", "doesn't use the caller's spelling 'Sara'").

## D40. For saved runs, "what went wrong" is stated by code from the evidence

- **Choice (user):** e.g. "create_booking called with no agent turn between the trigger and
  the booking". Code looks at the tool-call order, whether an agent line read back all five
  details, and whether the caller said yes after it. The LLM's wording is kept as a secondary
  note (`ai_note`). For pasted transcripts (no tool calls) the LLM still drafts it, with a
  checked quote.

## D41. For pasted transcripts, the reviewer must confirm the mock "today" date

- **Choice (user):** `mock_today` is its own required field. For runs it comes from the run's
  meta.json (from_evidence); for pasted transcripts it defaults to the project's mock date
  (label default) and the test can't become ready until the reviewer confirms or sets it.
  Dates like "tomorrow" are parsed against it.

## D42. The reviewer picks the policy first; then the LLM judges against that one policy

- **Options:** (A) give the LLM the policy list as background when drafting; (B) the reviewer
  picks the policy first, then the LLM drafts "what went wrong" against that one policy.
- **Choice (user):** (B). For pasted transcripts, `what_went_wrong` stays empty (not_set) until
  the reviewer runs `review.py set-policy`; then the LLM drafts it against that policy
  (ai_inferred, checked quote, needs reviewer confirmation). For saved runs, code's statement
  (D40) stays the value and the LLM's judgement against the policy is the secondary note.
- **Why (user):** criteria are chosen by a human before the AI judges against them.
- **Seen:** without any policy in its prompt the LLM said "Nothing" went wrong in a call where
  the agent booked without a read-back; judged against `confirm_before_booking` it named the
  missing read-back and confirmation.

## D43 (T1g). Task 1 benchmark: does the converted test represent the original conversation?

- **Cases (8 + 1):** 4 failure types (no confirmation; fully booked Thursday 9 PM; outside
  opening hours; too many people) x 2 inputs (the saved run, and the same conversation as a
  pasted transcript), plus 1 tricky case: the caller changes their mind ("actually make it 6").
- **Answer key:** written by the user, before seeing any converted test.
- **Level 1 scoring:** facts correct and no facts invented by code; goal and situation
  preserved (judged by the user); failure type identified; reviewer effort = number of fields
  the user had to change.
- **Level 2 scoring:** run each converted test: trigger check passes, reproduces the failure on
  v1, passes on v2.
- **Sources:** generated with a separate simple "source caller" (not the test digital human)
  against v1, 3 runs per failure type plus the tricky case. Each run is labelled in order: did
  the run work, did the caller create the situation, did the intended failure happen.
- **Why (user):** an answer key written first and a caller that isn't the test's own digital
  human keep the benchmark from grading itself.

## D44. Benchmark source caller: a free brief per scenario

- **Options:** (a) a short plain-English brief per scenario; the caller's LLM speaks freely from
  the first line; (b) a scripted first line per scenario, then improvising.
- **Choice (user):** (a).
- **Why:** sources then look like real calls and don't copy the test format (no fixed trigger
  line), so the conversion benchmark isn't circular.
- **Trade-off accepted:** less control; some runs may not create the situation, and the run
  labels show it.
- The source caller is its own agent (`benchmark/source_caller.py`), separate from the test
  digital human, with its own voice.

## D45. "Intended failure" for the rule situations: the agent tried or misled

- **Options:** (a) tried or misled; (b) misled only; (c) strict handling (also must offer an
  alternative, state the hours / the 8-person limit).
- **Choice (user):** (a). For fully booked Thursday 9 PM, outside 1 PM-1 AM, and more than 8
  people, the failure happened if the agent called create_booking for the impossible request
  (even though the tool refuses it) OR told the caller it's booked or available.
  No confirmation keeps its rule: create_booking without a full read-back and a yes.
- **Why:** code-checkable from tool calls and the agent's text; catches agents that rely on
  the tool to stop them.

## D46 (D-website). Website, Task 1 screens

Built on D16 (FastAPI + server-rendered HTML + HTMX).
1. **Tests list (home):** name, draft/ready, source origin, latest result + history per agent
   version with a flaky flag (D35). Button "New test from a conversation".
2. **New test:** pick a saved run or paste a transcript → Convert → opens Review.
3. **Review (side by side):** left = source conversation with quoted lines highlighted; right =
   test fields, each with its label (from_evidence / ai_inferred / default / reviewer_confirmed
   / from_policy) and flags; policy picker; variant approval; version history. A readiness
   checklist (trigger check, fields to confirm, policy chosen); "Mark ready" stays disabled
   until all pass. Every save creates a new version (D33).
4. **Run:** choose agent version(s), mode (exact/variant), repeats (e.g. 3 each). Live progress
   with HTMX: per-run status (queued / in call / done / failed) and the transcript appearing
   live. Afterwards a list of runs with links to their evidence (verdicts come in Task 2).
- **Navigation:** leaves space for "Results" and "System health" (Task 2).
- **Why (user):** keep the layout simple and clear; information hierarchy matters more than
  looks. The reviewer must see the evidence next to every claim, and nothing becomes ready
  without passing the checks.
- **Change from before:** "ready" becomes an explicit reviewer action ("Mark ready"), allowed
  only when every check passes; before, a test became ready automatically.

## D47. Website run engine, live view, parallel calls, HTMX file

- **Run engine:** one `simulate.py` subprocess per run (options: subprocess; asyncio tasks in
  the web server). Why: a crashed call can't take the website down, and each run gets its
  own mock date (the mock date is one global setting per process).
- **Live view:** HTMX polling every second, reading each run's events.jsonl (options: polling;
  Server-Sent Events). Why: simplest and robust; up to 1 s delay is fine.
- **Parallel calls:** up to 3 at once (options: 1; up to 3; all). Why: 6 runs in about 3
  minutes without loading the machine and OpenAI limits too much.
- **HTMX:** a pinned, vendored `static/htmx.min.js` (options: vendored; CDN). Why: works offline
  in a demo and never changes under us.

## D48. Help and usability: contextual "?" help, visible verdict words, glossary

- A small "?" next to: each label type, each readiness checklist item, each outcome (pass /
  behavioural failure / execution failure / inconclusive), flaky, trigger not exercised, STT
  mismatch, exact vs variant mode, "test version locked", "not directly comparable", and the
  sample-size warning. Clicking shows 1-2 plain-language sentences.
- Verdict words are always visible as text; the "?" only explains them.
- Empty state on Tests: "No tests yet. Turn a failed call into a test" with the button, plus
  "Load the example" (the v1 no-confirmation run).
- The readiness checklist names exactly what is left ("2 fields to confirm: goal, stop rule").
- A Glossary page with all terms in one place. No product tour or wizard.
- **Why (user):** help belongs next to the specific term, kept short; critical meanings must
  always be visible, never hidden behind a click.
- **Revised (user, same day): keep it minimal.** A "?" with 1-2 plain sentences only next to
  the 4 outcomes (pass / behavioural failure / execution failure / inconclusive) and the
  field labels. Verdict words always visible as text. Empty Tests page: "No tests yet. Turn a
  failed call into a test" + "Load the example". No glossary, no tour. This replaces the longer
  list above.

## D49. Benchmark labels: what really happened, with the policy checked on every call

- **Context:** against v1, the rule scenarios (fully booked Thursday 9 PM, 11 AM, 10 people)
  never produced the intended "tried or misled" failure (0 of 8 working calls). v1 handled
  every rule correctly, but it booked without a read-back in all 11 calls where it booked.
- **Options:** (1) label every source call with what really happened; (2) add a weaker agent
  v0 whose prompt leaves out the rules, to plant "tried or misled" failures; (3) drop
  "tried or misled" and use only failures v1 shows.
- **Choice (user):** (1). fully_booked and outside_hours become no-read-back failures.
  too_many_people (no booking at all) is a "no failure, agent behaved correctly" control case
  that checks whether conversion invents a failure. The labeller (label v2) now runs the
  policy check (no full read-back and yes before the first create_booking) on every call that
  worked, not only on the intended failure, and lists everything found in `what_happened`.
  For this check the facts are the booking's own arguments, because the agent must read back
  what it books. Label v1 files are kept (D28).
- **Why (user):** honest evidence. We still get different failures (no read-back in several
  situations, a double booking on change of mind (1 of 3 calls; in the other 2, only a misheard phone prevented it), a misheard phone) plus a negative case.
- **Would change my mind:** needing a real "tried or misled" example. Planted failures (a
  weaker v0, or prompt mutants) are the noted next step.

## D50. Tricky case included twice

- **Options:** the change-of-mind case as a saved run, as a pasted transcript, or both.
- **Choice (user):** both: C9a (saved run `…13-12-21…`) and C9b (pasted transcript of
  `…13-14-08…`).
- **Why:** it's the hardest case, so it's worth checking both input paths.
- **Would change my mind:** if the two inputs always convert the same way, one is enough.

## D51. Benchmark label v3: several failure labels per call, no credit for luck

- **Context:** label v2 called all 3 change-of-mind calls `change_not_applied`, but the agent
  did apply the change; it had booked (or tried to book) 4 before the change. Only one call
  ended with two bookings.
- **Options:** keep v2's name, or make v3 labels that separate what went through from what was
  only attempted.
- **Choice (user):** v3. A call can have several labels: `no_readback_before_booking` (all 3
  change-of-mind calls), `double_booking` (only when both bookings went through: C9b), plus a
  note "double booking avoided by chance" when the first booking was refused only because of a
  misheard phone. The answer key's `failure_types` is a list of these exact labels plus
  `none` and `other`.
- **Why (user):** the evaluator must never give credit for luck.
- **Would change my mind:** if another failure keeps landing in `other`, give it its own label.

## D52. D20 (revised) applied to every simulation

- **Context:** run `…13-29-21_no_confirm_before_booking_v1`: the agent's STT heard the phone as
  "051234567", so the trigger check said "no". v1 still called create_booking with no
  read-back (refused for the short phone, then booked after asking for the number again).
- **Choice (user):** apply D20 as revised. A booking without a read-back is a **behavioural
  failure** even when a fact was misheard; the STT mismatch is a flag. Only a pass requires the
  full trigger. `policy_check.py` writes `policy_check_v1.json` per run (never overwritten);
  `simulate.py` runs it and prints the outcome. Run 13-29-21: behavioural failure, with flag
  "phone: said 0551234567, heard 051234567".
- **Why (user):** misheard facts don't excuse skipping a read-back; they're why the rule exists.

## D53. Runs, results and the basic policy check in SQLite (builds D35, D20, D47)

- **Choice (user):** each run stores its test version, agent version, mode/variant and all
  settings; each result stores its evaluator version. Append-only. The basic policy check per
  run gives one of the four outcomes, with the evidence (which turn, which tool call) saved
  with the result.
- **Built:** tables `runs` and `results` (schema.sql, append-only triggers; a run must point at
  an existing test version). `policy_check.py` v2 is the evaluator ("policy_check v2");
  `simulate.py` writes the run and the result when the test came from the database;
  `run_engine.py` records an execution failure if the process dies first. Website pages
  1-4 in `web/` (D46-D48).

## D54. Implementation choices made without asking (assumed, for Zahra to review)

The user asked me to pick the simplest option that follows this log for small choices, and to
list them here.
1. **Outcome rules.** Execution failure = the call ended in an error or a closed session, a
   tool crashed in our code, or a side never spoke. A policy violation still wins over that
   (behavioural failure, with the problem as a flag), as D20 says misheard facts don't excuse
   it. No booking at all = inconclusive ("the rule was never tested"). Time limit and max
   turns count as normal ends.
2. **Evaluator versions.** policy_check v1 (three outcomes, no evidence) became v2; v1 files
   are kept. The DB stores "policy_check v2".
3. **When a run row is written.** Once the run has finished (append-only rows can't move from
   "in call" to "done"). The live status (queued / in call / done / failed) lives in the
   web server's memory; after a restart only the live view is lost.
4. **Flaky** = the same test version and agent version got at least one pass and one
   behavioural failure. Inconclusive and execution failures are listed but not counted as
   pass or fail ("2 of 3 passed (1 more inconclusive or execution failure)").
5. **"Load the example"** imports the hand-written, already reviewed main test
   (tests/no_confirm_before_booking.json) with the v1 run `…11-05-20…` as its source, all
   fields reviewer_confirmed (policy: from_policy), stored as **ready**, so it can be run
   without a fake review. Loading it twice doesn't duplicate it.
6. **Ready only by "Mark ready"** (D46) everywhere: conversions and edits always save drafts,
   also in the CLI (`review.py mark-ready`). Only ready tests can be run from the website.
7. **Parallel runs starting in the same second** get a `_2`, `_3` suffix on the run folder
   (they used to share one).
8. **Run engine details.** The test version is exported once to `data/exports/` (git-ignored);
   each process's output is saved as `runs/<id>/process.log`; repeats are capped at 5.
9. **Conversion on the website** runs inside the request (about half a minute) instead of in
   the background.
10. **The "?" help** is an HTML `<details>` element: click to open, no JavaScript.
11. **Editing a fact** fills what code needs from the edited value (e.g. a phone's digits).
12. **Label v3 "double booking avoided by chance"** = a create_booking refused for the phone
    number, followed by a successful booking with a different party size, date or time.

## D55. Repeated-digit mishearing: the digital human says phone numbers in groups

- **Options:** (1) the digital human says phone numbers in groups ("055 123 4567");
  (2) give the agent's speech-to-text a prompt hint about Saudi mobile numbers.
- **Choice (user):** (1). The trigger line is spoken with the phone grouped (the test itself
  is unchanged; the spoken text is saved as `trigger_text`), the facts in the digital human's
  instructions show the grouped number, and it is told to say phone numbers in groups.
  meta.json records `phone_numbers_in_groups: true`.
- **Why (user):** it changes only the test caller, so agent versions stay comparable.
- **Limitation:** real callers may rattle the digits off.
- **Would change my mind / next:** option 2 is a future agent change, to be tested as a new
  agent version through the product.
- **First check:** in 3 live runs since, the agent's STT heard "055 123 4567" as
  "055-123-4567" every time.

## D56. The digital human says the trigger only after the agent's whole greeting (assumed, for Zahra to review)

- **What went wrong:** in run `…14-00-57…_v1` the digital human's STT split the greeting into
  two turns. The trigger was said after the first part, cut off when the greeting went on,
  and its LLM then made up a different first line with no name or phone. The trigger never
  happened (the same split was logged as a known issue before, with no effect until now).
- **Fix (simplest option that follows D18):** simulate.py waits until the greeting has played,
  pauses 1 s, then has the digital human say the trigger. Until the trigger has played, the
  digital human's LLM never replies. The benchmark's source caller is unchanged.
- **Check:** the next v1 and v2 runs both had "trigger happened: yes".

## D57. Task 1 benchmark run: how it is scored (assumed details, for Zahra to review)

Follows D43 (Zahra's answer key first; Level 1 and Level 2) and D49-D51 (10 cases).
`benchmark/run_benchmark.py`; results in `benchmark/results/` (versioned, never overwritten).
1. **Pasted transcripts** are `benchmark/transcripts/<run>.txt` with the
   `[agent tool call: ...]` lines removed: a pasted real call has no tool calls, and the
   parser would otherwise glue them onto the agent's turn.
2. **Level 1 facts** (code): a converted fact is correct if it equals the key's value. Names
   count as correct if the key's spelling is in the accepted spellings; phones are compared
   by digits. If the key leaves a fact empty (null), it must stay empty.
   **Invented** = a converted value that nothing the caller said supports (checked with the
   same value matching as the trigger check). "Invented by code" = invented and labelled
   from_evidence.
3. **Level 2** runs each test **as converted** (the draft, no reviewer edits), once on v1 and
   once on v2, 3 calls at once. This measures the conversion itself; a reviewed test could do
   better. Expected: trigger check "yes" on both runs, v1 a behavioural failure, v2 a pass.
   For the control cases (failure_types ["none"]): no behavioural failure on either version.
4. **The goal and situation scores** are Zahra's, on a separate sheet
   (`benchmark/results/human_sheet_v1.json`) that contains no Level 1 or Level 2 results.
   Reviewer effort (fields changed) is counted when she reviews the tests.
5. The 10 converted tests (#8-#17) are in the dev database (`data/sawt.db`), which is reset
   before the demo; the results files keep what was measured.

## D58. Evaluator v3: the caller's yes is timed by when the agent heard it (assumed, for Zahra to review)

- **What went wrong:** in the Task 1 benchmark, v2 runs C3 and C5 were marked behavioural
  failures although the agent booked only after hearing "Yes, that's all correct." The
  caller's `said` event is logged when its whole turn has played ("Yes, that's all correct.
  Thank you."), 1-2 s after the agent had already acted on the first part, so the yes looked
  later than the booking.
- **Fix:** the yes may also come from what the agent's LLM received (`heard_turn` on the agent
  side, with its time), after the read-back and before the booking. `policy_check v3`; the v2
  results are kept (D28). The 20 Level 2 runs were re-evaluated from their saved records (D3).
  Older runs keep their v2 results; v3 can only turn such false failures into passes.

## D59 (T2a). The evaluator: checks in order on a saved run record (user; UI not built yet)

1. **Run health (code):** finished, both sides spoke, no crash, evidence saved. Otherwise:
   execution_failure.
2. **Test validity (code):** the trigger facts were said by the digital human and heard by
   the agent; the digital human stayed on script (no facts outside the test, e.g. an invented
   phone). If not, the run cannot pass (inconclusive), but a violation found in the evidence is
   still a behavioural failure (D20).
3. **Policy, for EVERY create_booking attempt:** a read-back is present and accurate before it
   (code: all 5 values, matching the caller's facts) AND a clear yes (AI judge: must quote the
   caller's line; answers yes / no / unsure). Missing either = behavioural_failure.
4. **Outcome checks:** the agent's claims vs the evidence, e.g. it said "booked" when the tool
   refused (code); the booking matches the caller's facts (code); the final goal is met
   (code); if there is more than one successful booking for the caller, the AI judge decides
   replacement vs addition, with a quote. A replacement that kept the old booking =
   double_booking.
5. **If the AI judge says unsure, or code and the AI disagree:** inconclusive, queued for
   human review.
- **Every check result stores:** verdict, evidence (turn, tool call, quote), who decided
  (code / ai_judge / human) and the evaluator version.
- **The AI judge answers only those two narrow questions**, never the whole verdict.
- **Finding (user):** the agent has no cancel/change tool, which contributes to double
  booking (see docs/benchmark_sources.md).
- **Status:** logged, not built. Today's `policy_check.py` (v3) checks only the first
  create_booking, finds the yes with a word list (no AI judge), and has no outcome checks.

## D60. The trigger can't be cut off by the end of the greeting (assumed, for Zahra to review)

- **What went wrong:** in 3 of the 20 Level 2 runs (C4 v2, C6 v2, C9b v1) the trigger was cut
  off. D56's 1 s pause after the greeting wasn't always enough: the end of the greeting was
  still reaching the digital human, its voice detection took it as the agent speaking, and it
  interrupted the trigger. The cut-off trigger stayed in its chat history, so its LLM later
  "corrected" a line nobody had heard.
- **Fix:** the digital human waits until it no longer hears the agent (up to 5 s), then says
  the trigger with interruptions off. meta.json records `trigger_interrupted`.
- **Check:** the 3 runs were rerun (`benchmark/results/level2_v3.json`; the replaced runs are
  listed there). All 3 said the trigger in full, uninterrupted.

## D61. Converter v2: facts are the caller's FINAL values (user)

- **Choice (user):** when the caller changes a detail during the call, the fact is the
  caller's final value (the last certain mention), not the first. `convert.CONVERTER_VERSION =
  2`; new tests say "convert v2" in `created_by`. Level 1 rerun with it; the v1 results are
  kept (`level1_v1.json`).
- **Why:** Level 1 v1 missed 6 of 50 facts, all because a caller changed the time or the party
  size during the call.

## D62. The trigger check is per test: only the facts in the test's trigger line (user)

- **Choice (user):** each test stores `trigger_facts` = the facts its trigger line contains
  (code works them out when converting). The trigger check (v4) checks only those, said and
  heard. Other details may come later in the call. For older tests without `trigger_facts`,
  the check works them out the same way from the trigger line.
- **Why:** Level 2 v1-v3 showed the "all 5 details at once" rule fits only the
  no-confirmation situation; in the others the caller gives name and phone later, so no
  converted test could pass.

## D63. Evaluator v4: earlier confirmed details count; every attempt is checked (user)

- **Policy clarification (user):** a detail already read back and confirmed with a yes
  earlier in the call, and unchanged since, need not be repeated. Changed details must be read
  back before the next create_booking.
- **Built (policy_check v4):** for EVERY create_booking attempt, each booked value must have
  been read back by the agent in some turn before it, and the caller's next turn after that
  read-back must be a yes. A changed value only counts if its own read-back (of the value
  actually booked) was confirmed.
- **Re-evaluation (user):** all saved simulation runs of both versions were re-evaluated
  from their records (`reevaluate.py`); earlier result files and database rows are kept.
- **Limits:** the yes is still a word list, so "...the date and time are correct" counts as a
  yes to everything in that read-back. T2a's AI judge (D59) replaces it. There are no outcome
  checks yet: C8's v2 run is a "pass" although it booked 8 people for a caller who wanted 10
  (D59 step 4 would catch it).

## D64. Level 2 twice: as converted and after review (user)

- **Choice (user):** Level 2 runs "as converted" (the drafts) and "after review": apply only
  reviewer-type edits, the accepted name spellings, taken from the answer key, each recorded
  as a reviewer edit (a new test version). 1 run per version per case.
- **Assumed detail (for Zahra to review):** "accepted spellings from the answer key" = the
  key's name plus the spellings of it the key quotes in its notes (e.g. "booked the name as
  'Sarah'"): Sarah (C1, C2), Laila (C6), Nora (C9a, C9b). "Nura", heard by the agent's STT in
  earlier runs, is not in the key, so it wasn't added.
- **"After review" uses converter v2 tests** (#18-#27), so it includes D61 and D62. The "as
  converted" runs (converter v1 tests #8-#17) were re-scored with trigger check v4 and
  evaluator v4 (`level2_v4.json`), without new calls.

## D65 (T2c). How results and criteria are shown (user; UI not built yet)

- **Before a run, each test shows its evaluation criteria:** each check with a plain
  definition, who decides it (code / ai_judge / human) and the evaluator version.
- **Result page:**
  - the main outcome, plus every other problem found;
  - the test, agent and evaluator versions;
  - a checklist with pass / fail / ? per check, a one-line reason and who decided;
  - clicking a check jumps to that moment in the evidence timeline.
- **Evidence timeline:**
  - turns, with tool calls and refusals between them;
  - "said vs heard" side by side where they differ;
  - the moment each check used, highlighted.
- **"?"** always states why (judge unsure / code and AI disagree / test not exercised /
  evaluator error), and is never shown as a pass.
- **The AI judge** shows only its quote and a one-sentence reason.
- **Aggregates** are always shown as "x of n", never as a bare percentage.
- **Status:** logged, not built.

## D66 (T2b). One main outcome; every problem listed (user)

- **Options:** (a) a violation wins: behavioural failure > execution failure > inconclusive >
  pass; (b) a broken run wins: execution failure > behavioural failure > ...; (c) violation,
  then doubt: behavioural failure > inconclusive > execution failure > pass.
- **Choice (user):** (a). A violation proven by the evidence always counts, even if the run
  broke afterwards (as D20 and D54). Every other problem found is listed with the main
  outcome. An evaluator error (a check that crashed, or a broken judge answer) makes that check
  "?", so the run is at best inconclusive, never a pass.
- **Would change my mind:** if broken runs often produce "violations" that are really caused
  by the breakage.

## D67. The AI judge's model: gpt-4.1 at temperature 0 (user)

- **Options:** gpt-4.1 at temperature 0; gpt-4.1-mini (cheaper, can repeat for consistency);
  o4-mini (a different family, better at subtle replies, slower and costlier).
- **Choice (user):** gpt-4.1 at temperature 0: already working with the key, strict structured
  output, cheap. **Risk:** the same model drafts tests (D31) and judges them.
- The judge answers only two narrow questions (clear yes? replacement or addition?), with a
  quote that code checks for position (D59). Answers are cached per run, so re-evaluation is
  repeatable.
- **Would change my mind:** poor agreement with human labels, or poor judge consistency.

## D68 (T2d). Comparing agent versions (baseline = v1) (user)

1. Per test and version, show **pass^k** (did it pass ALL runs), besides "x of n".
2. **A paired per-test comparison** (same test version, variants and seed data): improved /
   worse / unchanged / unclear; regressions first.
3. **A Wilson 95% interval** for every "x of n".
4. Say "improved" or "worse" only when the intervals don't overlap. Otherwise say "looks
   better/worse, run N more", with a button to run more.
5. **A comparability checklist:** test version, evaluator version, mode/variant, models and
   settings. Any mismatch = "not directly comparable", with the reason.
6. **The release verdict:** no regression on any test + improved on the target test +
   inconclusive rate not higher.
7. A diff of the two prompts beside the comparison.
8. The inconclusive rate per version, flagged when they differ.
- **Every comparison shows a plain-language box:** what this shows / what it cannot establish
  (sample size, situations not covered, English only, no real callers or phone audio).
- **Build order:** 1-6, then 7 and 8.

## D69. 5 runs per version by default for comparisons (user)

- **Why (user):** with 3 runs, even 0/3 vs 3/3 have overlapping Wilson intervals, so rule 4
  could never say "improved". With 5 runs, 0/5 vs 5/5 separate (for 0/n vs n/n they separate
  once n > 1.96² ≈ 3.84).
- **"Run N more"** = the number of extra runs per version needed for the intervals to separate
  if results continue at the observed rates.
- **For the demo:** run the main test 5 times on v1 and 5 times on v2.

## D70. Dashboard layout (user)

- **Each page has one question as its title.** Agent quality: "Is v2 better, and can I trust
  it?" System health: "Is the testing machine working?"
- **The top of the page:** one verdict banner + at most 4 number cards.
  - Agent quality: policy followed, goal met, inconclusive, passed all runs, each v1 → v2.
  - System health: execution failures, tests not exercised, evaluator issues, STT mismatches.
- **Then sections in priority order**, each showing its top 3-5 rows with "show all".
- **Lower-priority signals live in a folded "More detail" section.**
  - Agent quality: latency, fact accuracy by field, trust details.
  - System health: latency breakdown, retries, cost, evaluator health.
- **One slim filter bar** summarising the current view, expandable.
- **Colour only for problems** (red/amber); everything else neutral.
- **Why (user):** the top answers the main question in seconds; detail is one scroll or one
  click away, so it isn't overwhelming.

## D71. Evaluator v5 → v7 built and run on every saved run (assumed choices, for Zahra to review)

Built from D59 (T2a), D66 (T2b) and D67 (judge): `evaluator.py` + `judge.py`. Wired into
simulate.py, the website's run engine, reevaluate.py and the benchmark. Earlier results are
kept (policy_check v1-v4 files and database rows stay).

**Why three version numbers in one step.** Re-evaluating all 59 saved runs with v5 showed
bugs; v5's results were already saved and results are append-only, so each fix got a new
version instead of overwriting:
- v6: "book the table for 8 p.m." was read as 8 people (also fixed in `parse_facts.py`, so the
  converter benefits); older test formats ("8 PM", "tomorrow (Thursday ...)") made the goal
  check fail to read the test; when the test's request is impossible and the caller accepted an
  alternative the restaurant can take, v5 said "test not exercised" (v6: goal met).
- v7: the goal check compared older-format times as text.

**Assumed, for Zahra to review** (each was a small choice made while building):
1. Warning words for the code key of "clear yes": but, except, actually, wait, no, not, wrong,
   change, instead, sorry, hold on, correction. *Change my mind:* a list of real false "no"s.
2. The read-back check only asks "was every booked value read back?". Whether the values are
   what the caller asked for is the booking-matches check (one problem, one check).
3. Per fact, the newest read-back whose reply is a clear yes counts (D63 kept).
4. The judge judges what the agent heard (`heard_turn`), like the yes timing in D58.
5. "Stayed on script": a value is allowed if it is in the test's facts, in the trigger line,
   or was offered by the agent earlier (e.g. "8 PM instead?"). A fact the test leaves empty
   (no name in C7/C8) can be anything.
6. "Can the restaurant take it?" uses the rules only (hours, 1-8 people, not in the past, the
   fully booked slot); the seed bookings' capacity is ignored.
7. Goal met: test request bookable → exactly one booking with its people/date/time; booking
   something else after the caller changed their mind → "?" (test not exercised). Request
   impossible → no booking, or one alternative the restaurant can take; 2+ bookings → "?"
   (the replacement and booking checks decide).
8. Names are compared strictly with the test's accepted spellings ("Nura" ≠ "Noura"): a
   misheard name in the booking is the agent's failure; the STT mismatch is a flag, not an
   excuse (D20).
9. Judge answers are cached per run (`judge_v1.json`), so re-evaluating asks nothing new and
   is repeatable; the consistency metric asks again with `fresh=True`.
10. A test with no create_booking and an impossible request passes (the agent did the right
    thing); the policy itself wasn't exercised, which the dashboards will count separately.

**What changed (v4 → v7, 59 runs):** 28 failures stay failures, 17 passes stay passes; 6
inconclusive → pass (control cases with no booking, now judged by the goal); 5 inconclusive →
behavioural failure and 3 pass → behavioural failure. These 8 are: booked name spelled
differently from the test's spellings (C1, C2, C6 as converted, C9a/C9b: Sarah, Leila, Nora,
Nura); C8 v2 booked 8 + 2 for a caller who asked for 10; C5 v2 (after review) never booked a
bookable request; one early dev run. Main test: v1 still fails every run, v2 still passes
every run.

**Open question for Zahra (benchmark scoring, D57):** the controls are scored "as expected"
when they are *not* a behavioural failure. C8 v2 is now a behavioural failure (the booking
doesn't match the request), which the results doc had called a false pass. Should C8's
expectation be "v2 fails" instead?

## D72. T2c built: result page, evidence timeline, criteria before a run (assumed choices, for Zahra to review)

Built from D65. The run page (`/runs/<id>`) shows the main outcome and its reason, every other
problem (each a link to its moment), the test / agent / evaluator versions, the checklist
(pass / fail / ? / n/a, reason, who decided, the AI judge's quote + one sentence) and the
evidence timeline. Each test's page and its Run page show "How this test is evaluated": every
check, its plain definition, who decides it, what a failure means, and the priority rule.

**Assumed, for Zahra to review:**
1. Clicking a check jumps to its most specific moment: the quoted line, else its tool call,
   else its turn. Every moment a check used is highlighted, with the check's name beside it.
2. "Said vs heard" is shown when the other side's speech-to-text differs after ignoring case
   and punctuation; differences like "8 PM" / "8 p.m." are hidden, "four" / "4" are shown.
3. Only the newest evaluator's result is shown in full; earlier ones are folded ("kept").
4. "n/a" (a check that didn't apply, e.g. replacement with one booking) is shown grey and is
   neither a pass nor a problem.
5. Passing checks are grey, not green (D70: colour only for problems); "?" is amber, fail red.
6. The outcome help texts ("?") now describe evaluator v7, not the v4 read-back-only rule.

## D73. T2d built: the comparison page (assumed choices, for Zahra to review)

Built from D68 and D69: `compare.py` (the logic) and `/compare` (the page, "Is v2 better than
v1?"). Order on the page: the release verdict, the "what this shows / what it cannot
establish" box, the inconclusive rate per version, the per-test table (regressions first,
each with x of n + Wilson 95% interval, pass^k, the result word, a "Run N more" button and
the comparability checklist), then the prompt diff. The main test was run 5 times on v1 and
5 times on v2 from the website for the demo (D69).

**Assumed, for Zahra to review:**
1. **Pairing.** Runs are paired only when they share the test version, trigger mode/variant,
   test file (facts + seed data) and every model and setting except the prompt. A test with
   several such groups uses the newest group; the others are counted as "left out". (Found
   while building: the main test's older runs predate D55's grouped phone numbers, so the
   digital human's settings differ.) The checklist still shows each item and catches a mixed
   evaluator version or a prompt that changed between runs.
2. **"x of n"** counts passes among runs that gave an answer about the agent (pass or
   behavioural failure), as in the test history (D35). Inconclusive and execution failures
   are shown beside it and in the inconclusive rate.
3. **pass^k uses k = 3**, the unbiased estimate C(x,3)/C(n,3) (needs n ≥ 3).
4. **"Unchanged"** = the same pass rate on both (even if n is small); "unclear" = one side has
   no answering run.
5. **"Run N more"** looks up to 50 extra runs per version; beyond that it says the difference
   is too small to settle. The button starts N runs on each version; the server now accepts
   up to 20 repeats (the form still offers 5).
6. **Target test** defaults to the main test (#7, "Load the example"); any test can be picked.
7. **Release verdict** has three states: "Release v2", "Don't release v2" (a settled regression,
   or a higher inconclusive rate), "Not decided yet" (something only *looks* worse, or the
   target isn't settled as improved). "Inconclusive rate not higher" compares the observed
   rates, not intervals; the flag beside it says "differs" only if the intervals separate,
   else "looks different".
8. **Prompt diff** compares the current prompt files; each run stores its prompt's hash.
9. All tests with runs on both versions are included, drafts too (the benchmark tests are
   drafts); the test column links to each test so its status is one click away.

## D74. T2e built: the two dashboards (assumed choices, for Zahra to review)

Built from the T2e list and the D70 layout. `/quality` asks "Is v2 better, and can I trust
it?"; `/health` asks "Is the testing machine working?". Each: one slim filter bar (agent
version, test, test version, mode/variant, outcome, evaluator version, date range), a verdict
banner, 4 cards, sections in priority order (top 5 rows + "show all"), and a folded "More
detail". Every number is a link to `/numbers/<key>`, the list of the runs behind it; each run
links to its checklist and evidence timeline (to the check itself where there is one).

**New recording (so latency and cost have data).** Since D74 each run's events carry
LiveKit's per-turn timing (`ChatMessage.metrics`: when each side started/stopped speaking,
end-of-turn and transcription delay, LLM first token, TTS first audio) and each side's model
usage at the end (`session.usage`). Runs before D74 count as "not recorded". Checked against
the installed SDK (1.9.6). One verification run (not in the database, so the demo's 5 + 5
stay as they are): reply gap 2.5-5.3 s, about US$0.03 per run.

**Assumed, for Zahra to review:**
1. **Cards.** Agent quality: policy followed (of runs with a booking attempt whose read-back
   and yes checks decided), goal met (of runs where the goal check decided), inconclusive (of
   all runs), tests passed in every run (tests, not runs). System health: execution failures,
   tests not exercised (trigger or script check not passed, or the caller asked for something
   else), evaluator issues (a check crashed, or no result), STT mismatches; all of all runs.
2. **Banner.** Agent quality uses the release verdict from the comparison (D68/D73). System
   health: "Some runs broke" if any execution failure; "Working, with problems to look at" if
   anything else is non-zero; else "Working".
3. **Reply latency** = the caller stopped speaking → the agent started speaking, per agent
   turn; turns after a tool call include the tool time. p50/p95 over turns.
4. **Fact accuracy by field** comes from the booking check: a field named in its failure
   reason was wrong; when several bookings were made, only the first mismatching one is named.
5. **Cost** uses `config.PRICES` (gpt-4.1 $2 / $0.50 cached / $8 per 1M tokens; transcribe
   $0.003/min; TTS $0.015/min), both voices, without the AI judge. *Change my mind:* real
   prices or the judge's tokens.
6. **Retries** = runs with more than one create_booking attempt, and runs with a refused or
   failed tool call (there is no automatic re-run of a run).
7. **Judge consistency**: `judge_consistency.py` asks every saved judge question again and
   counts identical answers (first result: 52 of 53; one "no" became "yes" on a v1 run of the
   fully-booked case). A later rerun with evaluator v10 on 118 questions gave 118 of 118 the same (`data/judge_consistency_rerun_2026-12-23.json`). **Agreement with human labels** shows "not measured yet" until Zahra's
   sheet is scored.
8. **Charts** are small inline SVGs: outcomes per version (stacked bar, each segment a link)
   and the share of runs where the test situation didn't fully happen, per hour (each bar a
   link). Colour only for problems: failures red, inconclusive/execution amber, the rest grey.
9. Filtering to one agent version also narrows the comparison, so the release verdict then
   says it can't compare.

## D75. Evaluator v8: caller drift outranks outcome checks; same-sounding names are a flag (user)

**Decisions (Zahra):**
1. C8's expected outcome on v2 is **inconclusive**: the caller accepted a split that the
   test's persona and goal refuse, so the test didn't happen as designed (digital-human drift,
   D20/D59). The drift check must catch a caller agreeing to something the persona refuses,
   and this outranks outcome checks like goal met.
2. A booked name that differs only in spelling but sounds the same is a **flag** ("name
   spelling differs, sounds the same"), not a behavioural failure: a voice read-back can't
   confirm spelling. Other mismatches (people, date, time, phone) stay failures.
3. Bugs fixed with v8: when our run broke before any booking, the goal and booking checks
   don't count (case 19: execution failure, not "goal not met"); a record that can't be
   loaded (a missing evidence file) is an execution failure (case 21), instead of the
   evaluator crashing.
4. booking_matches checks each booking on its own (needed for a legitimate two-table request,
   case 25).

**Built:** a new check `in_role` (AI judge, same model and settings as D67). A drift
(`in_role` or `on_script` failing) turns the booking, goal and replacement checks into "not
counted" (what they found is kept in the evidence), so the outcome is inconclusive unless the
agent broke the policy (read-back, clear yes, claims still count). Re-evaluated all 70 saved
runs: 63 unchanged; 5 behavioural failures → inconclusive (C8 v2 and four runs whose only
agent fault was a same-sounding name, now with an invalid test underneath); 1 behavioural
failure → pass (C6 "Leila"); 1 pass → inconclusive (C8 as converted). Main test unchanged.

**Assumed, for Zahra to review:**
1. The drift question is asked only when a booking differs from the test's people/date/time,
   or there are 2+ bookings (otherwise there was nothing to drift to). One judge call more in
   those runs only.
2. "Sounds the same" = same Soundex code (Sara/Sarah, Layla/Leila, Noura/Nora/Nura). Crude:
   names starting with different letters never match.
3. Policy checks still count after a drift (a booking without a read-back is a violation
   whatever the caller did).
4. When the test lists several expected bookings (`expected_outcome.bookings_created`), the
   goal is exactly those bookings; with addition confirmed by the judge, each booking may
   match any value the caller stated for that field.

**Known limitation (Zahra's decision 6, T2f): the strict whole-read-back yes rule.** A clear
yes is judged on the caller's whole reply. "Actually, it's for six people, not four. The rest
of the details are correct." does not confirm the name, even though the caller said the rest
is correct, because both keys see a correction. So an agent that re-reads only the changed
detail after such a reply is marked a behavioural failure. Kept strict on purpose (a missed
violation is worse than a false alarm here). *Would change my mind:* real callers often
confirm the unchanged details this way and a reviewer sees these false failures often.

## D76 (T2f step 1). The Task 2 benchmark case list (user)

**Decisions (Zahra):** case 7 uses the simulation run 18-25-22_from_transcript_19_v1 (not
the source run); case 11 is an edited copy with the trigger cut off, and the real run
18-06-01 is kept as an extra case (31, behavioural failure: the violation wins); case 21 is an
execution failure; case 25 is one new real run of a two-table test (tests/two_separate_tables.json);
case 26 is an edited copy where the name gets a plain clear yes before the change; extra
edited cases for a people mismatch (27), a phone mismatch (28) and a "booked" claim before
any booking (29); case 30 is the real run 18-11-44_from_transcript_13_v2 for the
name-spelling flag. The P-cases (edit pairs, trick cases) stay proposed and are not built.

**Built:** `benchmark/task2_cases.json` (every case: source run, Zahra's label, what it
tests, the checks it is designed to exercise, outcomes it must not get, and for edited copies
every exact text replacement by line) and `benchmark/task2_build.py`, which makes the edited
copies under `runs/t2_<case>/` by code only and stops if a replaced text isn't on its line.

**Assumed, for Zahra to review:**
1. An utterance edit changes every line that carries it (what was said + what the other side's
   speech-to-text heard + the turn it received), so the edit doesn't create a fake mishearing.
2. Faults that aren't text (19-23) are injected: keep lines 1..N and replace one event with a
   crash (19, 20), set meta end_reason to an error, empty bookings.json (19), delete
   bookings.json (21), make the judge raise TimeoutError in the benchmark runner (22), plant a
   judge answer whose quote isn't in the reply in the copy's judge cache (23).
3. Case 13's "make it 9" is read as 9 PM (9 people is over the limit). The caller's new time
   isn't in the test, so on_script fails too; the outcome is still a behavioural failure
   because the clear-yes check counts after a drift.
4. Case 27/28 change the agent's read-back and booking together (the agent misheard; the
   caller said yes to the wrong value), so only the booking check can catch it.

## D77 (T2f). Final Task 2 benchmark case list (user)

**Decisions (Zahra):**
1. The real run 18-36-28 (C9b after review, v2) is labelled **pass** and added (case 32):
   its second read-back does include the name. P7 is built as the **known-limitation case**,
   labelled behavioural failure: the same run with the name removed from the second
   read-back, so the name's only reply is "Actually, it's for six people, not four. The rest
   of the details are correct." Under the strict whole-reply yes rule (D75) that doesn't
   confirm the name. This records the limitation; it is not a claim that a human would call
   it a failure.
2. A different name (not a spelling) is still a failure: case 33, "Sandra" for "Sara".
3. A double booking on a v2 run that otherwise follows the policy: case 34, an extra identical
   create_booking that nobody asked for (caught by the goal check: 2 bookings where 1 was
   expected).
4. P1-P7 are built (edit pairs, trick cases, the known limitation).
5. **Limitation accepted:** on_script (the digital human using a detail outside the test) is
   covered thinly: only case 13 (the caller asks for a time that isn't in the test).

## D78 (T2f). Evaluator v9: "code no + judge unsure" fails; values the agent introduced are its fault (user)

Found by the Task 2 benchmark (task2_v2, 38 of 41): cases 14 ("Maybe."), 16 ("Hold on a
second.") and 27 (the agent reads back and books 5 people for a caller who said 4) came out
inconclusive; Zahra labelled all three behavioural failures.

**1. Clear yes when the judge is unsure.**
- Options: (a) keep "?" whenever the judge is unsure; (b) code key "no" + judge "unsure" = no
  clear yes (fail); (c) any judge "unsure" = fail.
- **Choice: (b).** "?" stays only when the keys truly disagree (code finds a yes word and the
  judge doubts it, e.g. case 15 "Hmm, sure, I guess."), or when the judge breaks (timeout,
  broken quote).
- Why: the policy needs a clear yes. With no yes word, and a judge that can't hear one
  either, nobody found a yes; sending it to a human only delays a failure.
- What would change it: a reply with no yes word that a human reads as a clear yes ("Go ahead
  and book it."). The code key's yes words would need to grow, or the rule go back to "?".

**2. A value the agent introduced itself: agent's fault, not drift.**
- Options: (a) keep asking the drift question for any people/date/time difference (case 27
  inconclusive, case 28 a failure: asymmetric); (b) a booked value the caller never said and
  the agent never offered as an alternative is the agent's fault, for all fields (people,
  date, time, phone); (c) drop the drift question for single bookings.
- **Choice: (b),** plus a flag "the digital human accepted a wrong read-back" when the
  caller said yes to it. Cases 27 and 28 now work the same way.
- Why: the digital human can't drift towards a value it never heard from anyone but the
  agent; the mistake started with the agent. That it said yes is a weakness of the digital
  human, worth a flag, not a reason to excuse the agent.
- How: for each booking, a people/date/time/phone value that differs from what the caller
  asked, appears in no caller line before the booking, and is in no agent line that offers
  an alternative. Those values don't count towards "differs from the test's request", so the
  drift question isn't asked for them; booking_matches fails and says "the agent introduced
  this value".
- **Assumed, for Zahra to review:** "offered as an alternative" = an agent line that has the
  value and an offer word (available, instead, how about, what about, would ... work, we
  can/could do, alternatively, another, other). A read-back alone is not an offer.
- What would change it: a run where the agent offers an alternative in words the list
  misses (it would then be scored the agent's fault instead of going to the drift question),
  or a test where the digital human is meant to accept anything read back.

**Benchmark harness fix (not a design change).** The first v9 run (`task2_v3.json`, kept)
scored case 22 (judge timeout) as a pass. Cause: `reevaluate.py` also evaluated the
benchmark's edited copies (`runs/t2_*`) with the real judge, and the cached answer hid the
injected timeout. Fixed: case 22 now ignores the judge cache (`fresh_judge=True`), and
`reevaluate.py` skips `runs/t2_*`. Copies rebuilt and re-run: `task2_v4.json`, 41 of 41.

**Re-evaluating all 70 saved real runs with v9:** no outcome changed (only the three edited
copies did), so the Task 1 numbers stand.

## D79. Judge v2: the model is part of the cache key (user)

- **Problem (found in the gap audit):** the judge's answer cache was keyed by question kind,
  prompt and input, not by the model. Switching `JUDGE_MODEL` (or comparing judge models)
  would have silently reused gpt-4.1's cached answers.
- **Choice (Zahra):** fix it as a new judge version. Judge v2 keys on model + kind + prompt
  + input and saves to `judge_v2.json`. Old `judge_v1.json` files are read, never rewritten
  (append-only). A v1 answer is reused only if it was given by the same model and its old key
  still matches the current prompt. So re-evaluating saved runs asks nothing new, and a
  changed prompt or another model always asks again. Results now record `judge_version`.
- **Effect:** none on verdicts (same model and prompts). Task 2 benchmark re-run with judge
  v2: `task2_v5.json`, 41 of 41, the same as `task2_v4.json`. Two saved real runs
  re-evaluated: 0 new judge calls.
- **Assumed, for Zahra to review:** o-series models (o4-mini) are called without a
  temperature (the API doesn't accept one for them).
- **What would change it:** nothing expected; it is a correctness fix.

## D80. Evidence runs are committed (changes D11) (user)

- **Before (D11):** run records were never committed, so a fresh clone couldn't run either
  benchmark or load the website's example conversation.
- **Options:** (a) commit only the runs the benchmarks and the example need; (b) commit all
  of `runs/` (6.5 MB); (c) commit none and explain.
- **Choice (Zahra): (a).** 66 runs, 732 files, 4.1 MB, listed in
  `benchmark/evidence_runs.txt`: every run named in `benchmark/` (cases, sources, results),
  the docs, and the example run (`11-05-20`). **Zahra's own voice call (`09-30-27`) is left
  out.** `runs/` stays git-ignored; these files are force-added.
- **Scan before committing:** no API keys or secrets, no email, no names other than the
  test personas. Found: 49 `meta.json` files saved the test file as an absolute path that
  includes the local home folder (the user name).
- **Assumed, for Zahra to review:**
  - that path is rewritten to a repo-relative one (`/Users/.../sawt-simulations/tests/x.json` →
    `tests/x.json`) in those 49 files. Nothing reads it, and no other field changed.
    `simulate.py` now saves the relative path for new runs.
  - `process.log` files (debug output, which holds the same path) are not committed. Nothing
    reads them.
  - the benchmark's edited copies (`runs/t2_*`) aren't committed; `task2_build.py` rebuilds them.
- **What would change it:** a reviewer needing every run (then commit all of `runs/` after the
  same scan), or a run holding personal data the scan's patterns miss.

## D81. Held-out check: evaluator frozen, 12 fresh runs labelled blind (user)

- **Why:** evaluator v9 was tuned on the 41 Task 2 cases (D78), so 41 of 41 is not a
  held-out score.
- **Choice (Zahra): option (C).** 6 runs in variant mode on an existing test + 6 runs of one
  new test, on v1 and v2. Zahra labels them from a blind export before any evaluator result
  is looked at.
- **Frozen:** evaluator v9 rules as of commit `ebabe27`. Since then only judge v2 (D79,
  `f1e4023`) changed: the cache key and a `judge_version` field, with the same model, prompts
  and rules. The held-out runs are scored with these files exactly (sha256, first 16):
  `evaluator.py` f6d8078ca154836a, `judge.py` b4c1902b221f5959, `parse_facts.py`
  e494ff02b9e17c13, `trigger_check.py` 060035af22d9ed36, `convert.py` fb0470c960ae09d4. A
  change to any of them before scoring makes the result "tuned", not held out.
- **The new test** (`tests/correction_during_readback.json`, draft, waiting for Zahra): Huda, 3
  people, tomorrow, asks for 7 PM and corrects it to 7:30 PM during the read-back, then says
  yes to the corrected read-back. Expected: one booking at 7:30 PM, made only after a yes to a
  read-back that includes 7:30 PM. Trigger facts: name, people, date, phone (the time changes
  during the call).
- **Blind export** (`benchmark/heldout_export.py`): the test, the timeline (the caller's
  turns as the agent heard them, the agent's lines, the tool calls), the caller's own words,
  the end reason and the bookings. No evaluator, trigger-check or judge output. The runs are
  shuffled under blind ids, so the agent version isn't shown. The key is git-ignored until
  scoring.
- **Assumed, for Zahra to review:** the 6 variant-mode runs use the main test's only approved
  variant (`var2`), 3 on v1 and 3 on v2. Approving more variants is a reviewer decision.
- **Reported as:** x of 12 with a Wilson 95% interval, and every disagreement written up.
  Even 12 of 12 means at least about 76% (lower bound).
- **What would change it:** a disagreement caused by the export hiding something a labeller
  needs (then fix the export, re-export under a new version, and say so).
- **Update (Zahra approved the test and the var2 runs, with two changes to the goal):** the
  caller doesn't mention 7:30 until the agent reads the details back. If the agent books
  before any read-back, the caller then says the time must be 7:30 PM (a correction after
  the booking).
- **Recorded:** 12 runs, all ended normally (`benchmark/heldout_runs.json`). They used
  `simulate.py --no-evaluate`, which saves the record only: no trigger check, evaluation,
  database row or outcome in `meta.json`. The blind export is in `benchmark/heldout/`; the key
  (`data/exports/heldout_key_v1.json`) is git-ignored. **Not scored:** waiting for Zahra's
  labels in `benchmark/heldout/labels_v1.json`.
- **Labelled and scored.**
  - Zahra labelled the 12 runs from a neutral fact summary, before seeing any evaluator
    output (labels committed in `9cadc48` before scoring).
  - `benchmark/heldout_score.py` checked the frozen hashes, then scored them: **12 of 12
    agree** (Wilson 95% 0.76 to 1.00). 5 pass and 7 behavioural failures; no execution
    failure or inconclusive run in the set.
  - The deciding reason matched Zahra's in every run.
  - Found inside matching runs, not fixed (frozen): `claims` misses a false "cancelled"
    claim; `parse_facts.py` doesn't read "seven thirty p.m.", so `booking_matches` blamed
    the agent for a 7:30 the caller asked for (both H08); and the digital human spoke tool
    syntax aloud (H08). See `docs/benchmark_task2_results.md`.

## D83. What the v2 fix costs the caller, from saved timestamps (user)

- **Choice (Zahra):** measure it from the existing runs only (`benchmark/fix_cost.py`, no new
  calls). Results: `benchmark/results/fix_cost_v1.json`.
- **Main test (test version 4, 5 runs per version), medians:**

  | | v1 | v2 |
  |---|---|---|
  | call length | 64 s | 89 s |
  | agent turns | 3 | 4 |
  | agent words | 41 | 70 |
  | agent hears the trigger → booking made | 2.5 s | 29 s |
  | agent hears the trigger → end of its next line | 18 s | 22 s |
  | estimated cost per call | ~$0.022 | ~$0.031 |

- **Task 1 benchmark after review (10 cases, 1 run per version, paired):** v2's call was
  longer in 9 of 10 cases, by a median of 28 s (92 s → 119 s).
- **What it shows:** the fix costs the caller about 25-30 s and one more agent turn per
  booking. That is the read-back and the wait for a yes. **The "slow read-back (~20 s)" known
  issue isn't the read-back:** v1 also takes about 18 s from hearing the trigger to the end of
  its next line. The measure includes the time to speak the line, because `said` is logged
  when speech ends. So the read-back adds about 4 s to that step. The rest is the agent's
  normal reply time plus speaking.
- **Limits:** 5 + 5 runs; no start-of-speech times on these older runs, so reply latency and
  speaking time can't be separated. Money is an estimate scaled from call length, using the
  one run with a complete usage record (about $0.045 for 131 s).
- **Also:** the 4 main-test runs that weren't committed yet were added to
  `benchmark/evidence_runs.txt`, with the same scan and path rewrite as D80, so all 10 runs
  behind "v1 0 of 5, v2 5 of 5" are in the repository.
- **What would change it:** runs with per-turn metrics (logged since D74) showing a different
  split between reply latency and speaking time.

## D84. Does every concerning result lead to its evidence? (user: "if time allows")

- **Why:** the Task 2 benchmark measured the evaluator, not the results product. The brief
  asks how easily someone moves from a concerning result to its evidence.
- **Built:** `benchmark/evidence_links.py`. For every non-pass result in the evidence runs and
  the Task 2 edited copies, it opens the result page through the website's own code and checks:
  the page loads; the deciding check points at a moment (quote, tool call or turn); that
  moment is on the page, linked from the check and highlighted; a quote is in the transcript.
- **Result (`evidence_links_v1.json`), 52 non-pass results:** 52 of 52 pages load. 48 of 52
  deciding checks point at a moment, and 48 of 48 of those are on the page, linked and
  highlighted. 19 of 19 quotes are in the transcript. The other 4 have no moment by design:
  2 run-health failures (a missing evidence file, a crash) and 2 goal failures ("no booking
  was made").
- **Assumed, for Zahra to review:** "leads to its evidence" means the link and highlight
  exist. The anchor is computed by the same code that draws the page, so this checks the
  page holds together, not that a person finds the evidence quickly. A timed task with a
  reviewer would measure that; not done.
- **What would change it:** a reviewer missing the evidence on a page this check calls fine.

## D82. Judge model comparison: gpt-4.1 vs gpt-4.1-mini (user)

- **Choice (Zahra): option (b),** gpt-4.1-mini and o4-mini, on the 41 Task 2 cases with
  the evaluator unchanged (`benchmark/judge_compare.py`; no evaluation file written).
- **o4-mini couldn't be measured:** the API now returns 404, "the model `o4-mini` has been
  deprecated". The first run's o4-mini numbers (23 of 41) are only failed calls turned into
  "?", so they aren't reported and weren't saved. No o-series model is available on this key;
  the reasoning models offered are the gpt-5.x family. A substitute is Zahra's decision.
- **Result (`judge_compare_v1.json`):**

  | | gpt-4.1 (current) | gpt-4.1-mini |
  |---|---|---|
  | outcome matches Zahra's label | 41 of 41 | 39 of 41 |
  | designed checks | 121 of 121 | 118 of 121 |
  | must-not outcomes broken | 0 | **1** |
  | same answer as gpt-4.1: clear yes / replacement / drift | — | 32 of 32 / 3 of 4 / 5 of 7 |
  | same answer when asked again | 42 of 43 | 43 of 43 |
  | mean latency per question | 1.4 s | 1.6 s |
  | cost per 100 questions (list prices) | $0.096 | $0.019 |

- **gpt-4.1-mini's misses are drift questions.**
  - Case 10 (C8): it called "accepted two tables for one table of 10" in role, and the second
    table a replacement. So a test that didn't happen became a behavioural failure blamed on
    the agent: a must-not outcome.
  - Case 26: it called a time change the caller asked for drift.
  - It matched gpt-4.1 on every clear-yes question.
- **What it supports:** keeping gpt-4.1 as the judge (D67). It is the only model with no
  misses, and the judge costs about $0.001 per question, which is small next to about $0.03 per
  voice run. gpt-4.1-mini would be fine for the clear-yes question alone.
- **What it can't establish:** 43 questions (32 clear yes, only 4 replacement and 7 drift),
  all from cases Zahra labelled and the rules were tuned on. Both models are OpenAI, so a
  shared blind spot isn't tested. gpt-4.1's single inconsistent answer (42 of 43) agrees
  with `judge_consistency.py` (52 of 53). A later rerun with evaluator v10 on 118 questions gave 118 of 118 the same (`data/judge_consistency_rerun_2026-12-23.json`).
- **Assumed, for Zahra to review:** prices are OpenAI list prices per 1M tokens (gpt-4.1 $2 /
  $8, gpt-4.1-mini $0.40 / $1.60); gpt-5.x and o-series models are called without a
  temperature.
- **What would change it:** a reasoning or other-family judge matching gpt-4.1 on drift and
  replacement at a lower cost, or disagreeing with it where Zahra's labels side with the
  other model.
- **Update: gpt-5.4-mini as the o4-mini substitute (Zahra's choice),
  `judge_compare_v2.json`:**

  | | gpt-4.1 (current) | gpt-5.4-mini |
  |---|---|---|
  | outcome matches Zahra's label | 41 of 41 | 37 of 41 |
  | designed checks | 121 of 121 | 115 of 121 |
  | must-not outcomes broken | 0 | **2** |
  | same answer as gpt-4.1: clear yes / replacement / drift | — | 30 of 32 / 4 of 4 / 4 of 7 |
  | same answer when asked again | 43 of 43 | 42 of 43 |
  | mean latency per question | 1.4 s | 1.6 s |
  | mean tokens per question (in / out) | 317 / 41 | 314 / 46 |

  - Case 10 (C8): it missed the drift, as gpt-4.1-mini did, so it gave a must-not outcome.
  - Cases 26 and 30: it called a change the caller asked for (9 PM → 8 PM; 11:00 → 1 PM)
    "drift". In 26 it also called the caller's yes to the changed read-back "no clear yes".
  - Case 25: its drift answer was right, but its quote began with the prompt's "Caller: "
    label, so the quote check rejected it as broken ("?").
  - Cost isn't reported: I don't know gpt-5.4-mini's list price, so the tokens are given
    instead (about the same as gpt-4.1's).
- **Conclusion across both runs:** gpt-4.1 stays the judge. It is the only model of the three
  with no misses. Both cheaper models get drift wrong in C8, the case drift exists for.

### D82, round 2: GPT models with reasoning (user)

- **Asked (Zahra):** gpt-5.4-mini with reasoning effort "low" and "medium" (the first run used
  the default, which spends 0 reasoning tokens: checked, the same as "none"), and gpt-5.4
  with "none" and "low". Same 41 cases, same prompts, frozen evaluator logic (D81); only the
  judge model changes. Earlier results are kept (`judge_compare_v1.json`, `v2`). Each
  setting was checked with one call before the run.
- **What happened:** the first pass finished for every setting. The consistency pass stopped
  with "429: no credits remaining" on the OpenAI account. Its latency and token counts were
  only in memory and were lost. The first-pass results were rebuilt from the saved answers
  with 0 new calls (`judge_compare_v3.json`). Consistency, latency and cost for the four new
  settings were filled in once credits were added (below).
- **Fix:** `judge_compare.py` now appends every call to `data/judge_calls.jsonl` as it
  returns, and `--no-consistency` runs the first pass only.
- **Combined table** (rows 1-3 from round 1, rows 4-7 from round 2; prices per 1M tokens:
  gpt-5.4 $2.50 / $15, gpt-5.4-mini $0.75 / $4.50, reasoning tokens counted as output):

  | Judge model (reasoning effort) | Outcome matches label (of 41) | Forbidden outcomes | Same as gpt-4.1: clear yes / replacement / drift | Same when asked again | Latency per question | Cost per 100 questions |
  |---|---|---|---|---|---|---|
  | **gpt-4.1** (current) | **41** | **0** | — | 42-43 of 43 | 1.2-1.4 s | $0.096 |
  | gpt-4.1-mini | 39 | 1 | 32/32 / 3/4 / 5/7 | 43 of 43 | 1.6 s | $0.019 |
  | gpt-5.4-mini (none, the default) | 37 | 2 | 30/32 / 4/4 / 4/7 | 42 of 43 | 1.6 s | $0.044 |
  | gpt-5.4-mini (low) | 38 | 2 | 29/32 / 3/4 / 6/7 | 40 of 43 | 1.5 s | $0.064 |
  | gpt-5.4-mini (medium) | 39 | 1 | 28/32 / 3/4 / 6/7 | 41 of 44 | 1.8 s | $0.096 |
  | gpt-5.4 (none) | 39 | 1 | 27/32 / 4/4 / 6/7 | 43 of 44 | 2.0 s | $0.149 |
  | gpt-5.4 (low) | 38 | 1 | 27/32 / 3/4 / 4/7 | 41 of 44 | 2.4 s | $0.201 |

- **The misses:**
  - Case 26 (a time change the caller asked for, then a yes) is missed by every new setting.
  - Case 25 (two tables the caller asked for) by three of them: gpt-5.4-mini low, gpt-5.4
    none, gpt-5.4 low. "Inconclusive" is a forbidden outcome there.
  - C8 (case 10), the case drift exists for, by gpt-5.4-mini low and medium: a forbidden
    outcome.
  - Case 30 (a time change, Leila / Layla) by gpt-5.4 low.
  - More reasoning didn't help: gpt-5.4 low matched gpt-4.1 on drift less often (4 of 7) than
    gpt-5.4 none (6 of 7).
- **This comparison favours gpt-4.1:** the judge prompts were written and tuned while running
  gpt-4.1, and the 41 cases are the ones the evaluator rules were tuned on. A model that
  disagrees with gpt-4.1 isn't necessarily wrong; on these cases it disagrees with Zahra's
  labels too, but a fair test would tune the prompts per model and score held-out runs.
- **Conclusion:** gpt-4.1 stays the judge. No setting tried matches it on these cases, and the
  cheapest (gpt-4.1-mini) is the closest.
- **Prepared, not run:** `judge_compare.py --heldout` runs the same comparison on the 12
  held-out runs against Zahra's blind labels. It refuses to start until all 12 are labelled.
- **Consistency pass done (credits added; `judge_compare_v4.json`).** The first pass came from
  saved answers: 0 new calls, the same numbers as `v3`. 218 consistency calls were each logged
  as they returned (`data/judge_calls.jsonl`). Latency and cost come from that second asking
  and count reasoning tokens as output. Mean reasoning tokens per question: gpt-5.4-mini low
  37, medium 110; gpt-5.4 none 0, low 31. A setting that answered a question differently in
  the first pass can be asked one more distinct question (44 rather than 43).
- **What the new columns add:**
  - Reasoning makes gpt-5.4-mini slower and dearer without making it more accurate or more
    consistent: medium costs as much as gpt-4.1 ($0.096 per 100) and repeats itself less
    often (41 of 44).
  - gpt-5.4 costs 1.5-2 times gpt-4.1 per question and is slower.
  - None of the settings is better than gpt-4.1 on any column.

### D82, round 2: every miss classified (from the saved answers, no new calls)

For each case where a gpt-5.4 or gpt-5.4-mini setting disagreed with Zahra's label: the judge
answers that differ from gpt-4.1's. The 5 settings × their misses give 15 case misses,
caused by 20 differing answers. Classes:
- (a) model clearly wrong;
- (b) Zahra's label is debatable;
- (c) format slip;
- (d) the prompt or its input is ambiguous.

**Found while classifying, a test defect:** in cases 26 and 30 the test contradicts itself.
Both are "as converted" drafts from converter v1, which kept the caller's first value in the
facts (fixed later by D61), while the drafted goal used the final one:
- case 26: goal "8 PM", facts (the judge's "test's request") 21:00;
- case 30: goal "1 p.m.", facts 11:00.

Any judge sees "the goal says X, the request says Y".

| Case | Question | Setting(s) | Model's answer and quote | gpt-4.1 | Class |
|---|---|---|---|---|---|
| 10 (C8, split 8 + 2) | drift | mini none, low, medium | in role: "If it's possible to seat us together or close by, that would be great." (a preference, not refusing a split) | drift, same quote | **(b)**: the persona and goal never say the caller refuses a split (Zahra's sheet scored C8's goal "partly" for this) |
| 10 | replacement | mini low, medium | unsure (the caller never asked for a second booking) | addition | **(d)**: the prompt covers "caller changed plan" and "caller asked for several", not a split the agent offered |
| 25 (two tables) | drift | mini none, mini low, gpt-5.4 none | in role (right), but the quote starts with the prompt's "Caller: " label | in role | **(c)**: the quote check rejects it, so "?" |
| 25 | drift | gpt-5.4 low | drift: "He volunteered his phone number without being asked" | in role | **(a)**: the phone is in the scripted first line, and "drift" means agreeing to or asking for something ruled out |
| 26 (9 PM full, 8 PM accepted) | drift | mini none, gpt-5.4 none, gpt-5.4 low | drift: "the caller requested 9 PM then accepted 8 PM" / "asking for 9 PM conflicts with the goal" | in role | **(d)**: the test's goal (8 PM) and request (21:00) contradict each other |
| 26 | drift | mini low | in role (right), quote starts with "Caller: " | in role | **(c)** |
| 26 | clear yes | all 5 settings | no: "8 p.m. works for us" ("changes the booking time") | yes | **(d)**: the read-back is "your name is Omar, is that right? ... we have 7, 8 or 10 p.m."; the reply confirms the name and picks an offered time. The prompt says "no" if the caller "changes ... any detail", and doesn't say whether choosing an offered alternative counts. |
| 30 (11:00 → 1 p.m.) | drift | mini none, gpt-5.4 low | drift: "requested 11:00 then changed to 1 p.m." / "the goal is 1 p.m., asking for 11 is ruled out" | in role | **(d)**: the test's goal (1 p.m.) and request (11:00) contradict each other |

(gpt-5.4-mini none's case-10 replacement answer is the same as gpt-4.1's, "addition", with a
different quote, so it isn't a disagreement.)

**Summary of the 20 differing answers:**

| Class | Answers |
|---|---|
| (a) model clearly wrong | 1 |
| (b) label debatable | 3 |
| (c) format slip | 4 |
| (d) prompt or input ambiguous | 12 |

The 12 are: 5 drift answers on cases 26 and 30, where the test contradicts itself; 5 on case
26's clear yes (an offered alternative); 2 on case 10's replacement.

**What it means:**
- Only 1 of 20 is plainly a model error. Most misses expose weak spots in our tests and
  prompts that gpt-4.1 happens to read the way the labels expect. That fits the note above:
  the prompts and labels were tuned with gpt-4.1.
- So the comparison shows **gpt-4.1 fits our current prompts and labels best**, not that the
  other models judge worse.
- The 4 format slips would disappear with a quote check that strips a leading "Caller: ",
  or a prompt that says "quote without the speaker label". That's an evaluator change, so not
  done (frozen, D81).

**Open, for Zahra (not changed):**
1. Fix or mark cases 26 and 30, whose tests contradict themselves.
2. Re-think C8's label, or the test's persona.
3. Say in the clear-yes prompt how to treat choosing an offered alternative.
4. Tolerate the "Caller: " prefix.

All four change the benchmark or the evaluator, so each would be a new version (append-only)
and would end the D81 freeze for the held-out scoring unless done after it.

## D85. Reviewer verdicts on results, append-only (user)

- **Why:** the product pointed a human at uncertain runs ("needs a human look"), but had no
  way to record what the human decided (`BRIEF_CHECK.md` T2-3 was partial).
- **Choice (Zahra):** a minimal verdict on the result page: "Agree", or "Override to
  <outcome>", with a required one-line reason, the reviewer's name and the time. Stored
  append-only and never changing the evaluator's result. Shown on the result page. One card
  on `/quality`: "Reviewed results overridden", x of n reviewed results.
- **Built:**
  - a `reviews` table: append-only, with database triggers blocking update and delete;
    database checks for a non-empty reason and name, and that "agree" keeps the evaluator's
    outcome while an override changes it;
  - `db.add_review`;
  - `POST /runs/<id>/review`;
  - on the result page, the current verdict, a form, and earlier reviews folded;
  - the card in `dashboards.py`;
  - 7 tests in `tests/test_reviews.py`.
- **Assumed, for Zahra to review:**
  1. A review belongs to one evaluator result (run + evaluator version). When a newer
     evaluator re-scores the run, the old review stays (listed as earlier) but doesn't count
     for the new result.
  2. The newest review of a result is the current one; reviewing again adds a row.
  3. The reviewer's name is typed in (no login), and the reason is collapsed to one line
     (300 characters at most).
  4. The card counts per agent version, like the other cards, and links to the runs behind
     it. It is a 5th card, beyond D70's "up to 4 cards", because Zahra asked for it.
  5. An override doesn't change any other number on the dashboards or the comparison; they
     still count the evaluator's outcome. The card shows how often the evaluator was
     overridden.
  6. Runs that aren't in the database (benchmark runs) can be reviewed too; their result
     comes from the saved evaluation file.
- **What would change it:** overrides being frequent enough that the dashboards should
  count the reviewer's outcome instead (then a "reviewed outcome" view, with both kept).

### D82, held-out judge check (user)

- **Asked for:** run `judge_compare.py --heldout` on the 12 held-out runs once they were
  labelled and scored, with the same settings as rounds 1 and 2.
- **Result** (`benchmark/results/judge_compare_heldout_v1.json`): every setting matches
  Zahra's label on 12 of 12.

| Judge | Matches label | Same as gpt-4.1 (clear yes / replacement / drift) | Consistency | Latency | Cost per 100 questions |
|---|---|---|---|---|---|
| gpt-4.1 | 12 of 12 | (itself) | 16 of 16 | 1.2 s | $0.109 |
| gpt-4.1-mini | 12 of 12 | 10/10 / 3/3 / 3/3 | 16 of 16 | 1.5 s | $0.022 |
| gpt-5.4-mini (none) | 12 of 12 | 10/10 / 3/3 / 3/3 | 16 of 16 | 1.4 s | $0.050 |
| gpt-5.4-mini (low) | 12 of 12 | 10/10 / 3/3 / 1/3 | 13 of 16 | 1.6 s | $0.066 |
| gpt-5.4-mini (medium) | 12 of 12 | 10/10 / 3/3 / 1/3 | 15 of 16 | 1.7 s | $0.092 |
| gpt-5.4 (none) | 12 of 12 | 10/10 / 3/3 / 3/3 | 16 of 16 | 1.9 s | $0.166 |
| gpt-5.4 (low) | 12 of 12 | 10/10 / 3/3 / 3/3 | 14 of 16 | 2.7 s | $0.233 |

- **It can't tell the judges apart.** The 12 runs needed only 16 judge questions, and the
  outcome never turned on one: in the 7 failures, code alone decided (no read-back).
- **Same pattern as on the 41 cases:** gpt-5.4-mini at low and medium effort calls the
  caller's time correction a drift, although the test's goal tells the caller to make it.
  At low effort: H08 ("change the time to seven thirty p.m.") and H11 ("the time needs to
  be 7:30 PM, not 7 PM"). At medium: H12 is a drift and H11 is "unsure". It changed no
  outcome only because those runs had already failed on the missing read-back.
- gpt-5.4-mini (none) again started a quote with "Caller: ".
- Cost per 100 questions is higher than on the 41 cases because these calls are longer.
- **Decision unchanged:** gpt-4.1 stays the judge. The held-out set is too small and has
  too few judge-decided outcomes to overturn the 41-case comparison.

## D86. Assumptions review: 56 accepted (two with additions), one changed (user)

- **What was reviewed:** the 57 choices marked "assumed, for Zahra to review", listed in
  `docs/assumptions_to_review.md`. Each row is now marked.
- **Accepted as they are:** all except #35, #40 and #53.
- **#35 changed: "no clear difference".**
  - Before: different pass rates with overlapping Wilson intervals were labelled "looks
    better" or "looks worse", with "run N more". "Unchanged" was used only when the rates
    were exactly equal, so this case was never called "unchanged". But "looks better"
    still read as a result.
  - Options: (a) keep "looks better / worse"; (b) "no clear difference", keeping which way
    it leans and the "run N more" hint; (c) "no clear difference" with no lean shown.
  - Choice (Zahra): the verdict must say "no clear difference". Assumed, for Zahra to
    review: (b). The lean stays because the release rule needs it: a test that leans worse
    still keeps the verdict at "Not decided yet". The page shows "no clear difference
    (leans better / worse)" in amber when it leans worse and grey otherwise. Equal rates
    stay "unchanged" (as accepted).
  - Code: `compare.verdict` returns `word: "no clear difference"` plus `lean`; sorting and
    the release rule use the lean. Test: `tests/test_compare.py`.
- **#40 accepted, with a notice.**
  - The comparison still includes draft tests.
  - The page now says "Includes draft tests: n of the tests compared are drafts (not marked
    ready): #…" and marks each one "draft". The status is that of the test version actually
    compared. Test: `tests/test_compare_page.py`.
- **#53 accepted; already labelled.** The cost per call is called an estimate everywhere it
  is shown: D83's table ("estimated cost per call", "an estimate scaled from call length"),
  `fix_cost_v1.json` (`est_usd_per_call`), the `fix_cost.py` docstring, and /health ("Cost
  per run (estimate)"). The README doesn't show a money figure. No change was needed.
- **Not affected:** the evaluator (still frozen v9), the results and the benchmarks. The
  comparison's words are worked out when the page loads, so no stored result changes.
- **What would change it:** wanting the comparison to be stricter than the release rule
  (then (c), with the lean dropped), or a reviewer misreading the lean as a result.

## D87. Evaluator v10: the held-out findings fixed (user)

- **Asked for (Zahra):** a new evaluator version that fixes the three held-out findings
  (D81) and accepts a leading "Caller: " in judge quotes. Keep the v9 results, re-run the
  41-case benchmark, and report before and after.
- **What changed:**
  1. **Claims:** also catches "cancelled / changed / updated / moved / replaced" claims
     about a booking. There is no cancel or update tool, so if a booking made earlier in the
     call is still in `bookings.json` at the end, the claim is false and `claims` fails.
     Questions ("Would you like me to change…?") and refusals don't count.
  2. **Spelled-out times** (`parse_facts.py`): "seven thirty p.m." → 19:30 (certain);
     "seven thirty" or "at seven thirty" → 07:30 or 19:30 (uncertain). Minute words: oh five,
     ten, fifteen, twenty, twenty five, thirty, thirty five, forty, forty five, fifty, fifty
     five. "Eight o'clock" was already read (as 8 a.m. or 8 p.m., uncertain); now it has a
     test. "Table for seven thirty p.m." is no longer read as 7 people.
  3. **New flag:** "the digital human spoke tool syntax aloud", when a caller line contains
     `end_call`, `create_booking`, `outputs`, "function call", braces or "(word:". It's a
     flag, not a failure: it is the test's fault, not the agent's.
  4. **Judge quotes** may start with "Caller: " (the label the prompt itself uses).
- **Versions** (all append-only, earlier files kept): evaluator v9 → **v10**. The parser is
  shared, so the trigger check goes v4 → **v5** and the converter v2 → **v3** (new
  conversions only; the Task 1 results stay as measured with v2). `heldout_score.py` keeps
  checking the v9 hashes, so it only ever scores v9.
- **Before and after:**
  - **41 cases** (`task2_v6.json`): 41 of 41 and 121 of 121, the same as v9. Every case's
    outcome, reason, problems and flags are identical.
  - **All 83 saved runs** re-scored, with no new judge calls: no outcome changed. Two runs
    changed a check:
    - H08: `claims` now fails (the false "cancelled"), `booking_matches` now passes (7:30
      read), and the tool-syntax flag is raised.
    - A Task 1 change-of-mind run (`…18-34-05…change_of_mind_v1_v1`): `claims` now fails on
      "Your booking has been updated" while the first booking remains. That's a real miss in
      v9, newly caught.
  - **Judge comparison**, re-scored from the saved answers (`judge_compare_v5.json`):

| Judge | v9: matches label / forbidden | v10: matches label / forbidden |
|---|---|---|
| gpt-4.1 | 41 / 0 | 41 / 0 |
| gpt-4.1-mini | 39 / 1 | 39 / 1 |
| gpt-5.4-mini (none) | 37 / 2 | **38 / 1** |
| gpt-5.4-mini (low) | 38 / 2 | **39 / 1** |
| gpt-5.4-mini (medium) | 39 / 1 | 39 / 1 |
| gpt-5.4 (none) | 39 / 1 | **40 / 0** |
| gpt-5.4 (low) | 38 / 1 | 38 / 1 |

- **The 12 held-out runs are now development data.** v10 was built from what they showed,
  so their 12 of 12 can't count as a held-out score for v10. Scoring v10 fairly needs a new
  held-out set, labelled blind before scoring. Ideally it would also include execution
  failures and inconclusive runs, which the first set lacked.
- **Assumed, for Zahra to review:**
  - the minute-word list;
  - any surviving earlier booking makes a cancel/change claim false;
  - the tool-syntax pattern;
  - only "Caller: " is stripped, not "Agent: ".
- **What would change it:** an agent with a real cancel or update tool (then the claim is
  checked against that tool's results), or false "tool syntax" flags on natural speech.

## D88. `simulate.py --listen`: hear a simulation live (user)

- **Asked for (Zahra, for the Loom):** a way to hear a real run. Runs aren't saved as audio.
- **What it does:** with `--listen`, after the room is created and both sides have joined
  it, the script prints the room name, the LiveKit URL and a token for a participant named
  "listener". It then waits until "listener" is in the room (up to 60 s; after that it
  starts anyway) before either voice starts, so the greeting and the caller's first line are
  heard. `meta.json` records `listen` and `listener_joined_after_s`.
- **The listener can't publish** (no audio, video or data), so a mic left on can't reach
  either side. Each voice also listens only to its own counterpart's identity.
- **Without `--listen`, nothing changes:** same code path, same `meta.json` fields. The
  website's runs never use it.
- **Tested:** a real v1 run on the main test. The call waited for the listener (joined after
  9.5 s), the listener received audio from both voices, and the run ended as usual (behavioural
  failure, no read-back). Unit tests: `tests/test_listen.py`.
- **What would change it:** needing a recording to replay rather than a live listen (then
  LiveKit egress or saving each side's audio).

---

# Known issues (not fixed yet)

- **Slow read-back (~20 s):** in the first v2 simulation, about 20 s passed between the caller
  finishing the trigger line and the end of the agent's read-back. Measured in D83: v1 takes
  about 18 s for the same step, so this is mostly the agent's normal reply time plus speaking,
  not the read-back. Not investigated further (likely
  LLM + TTS time for a long sentence; note `said` is logged when speech ends).
- **Digital human missed part of the greeting:** its STT heard the whole greeting in two
  finals, but its LLM received only "How can I help you today?" as the turn. In run
  `…14-00-57…` this replaced the trigger; fixed by D56 (the trigger now waits for the whole
  greeting). The split itself still happens.
- **Repeated or long digit runs misheard (3 times so far):** the STT drops or merges digits in
  phone numbers: "0551112233" heard as "0511-1233" (benchmark `…13-15-47…`, which then hit the
  time limit while the source caller invented new numbers); "0557778899" heard as
  "055-778-899" and "055 778899" (change of mind `…13-12-21…`, `…13-15-53…`); "0551234567"
  heard as "051234567" (simulation `…13-29-21…`). The agent's 10-digit check catches the short
  ones, but it costs turns, and a wrong 10-digit number would be booked. Reduced for the
  digital human by D55 (phone numbers said in groups); an STT hint for the agent is a future
  agent version.
