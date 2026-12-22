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
  - **Status:** the trigger check and flags are built; the pass/fail verdict itself belongs
    to the evaluator (Task 2).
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

---

# Known issues (not fixed yet)

- **Slow read-back (~20 s):** in the first v2 simulation, about 20 s passed between the caller
  finishing the trigger line and the end of the agent's read-back. Not investigated yet (likely
  LLM + TTS time for a long sentence; note `said` is logged when speech ends).
- **Digital human missed part of the greeting:** its STT heard the whole greeting in two
  finals, but its LLM received only "How can I help you today?" as the turn. No effect so far;
  cause unknown.
