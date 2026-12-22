# Brief check: every requirement, where it's handled, and its status

**Important limitation:** the brief's own text is not in this project (`~/Downloads/sawt-challenge-starter.zip`
is a different challenge). This file maps the requirements **as Zahra relayed them** in her
instructions. Task 2 especially is known only from hints. Paste the brief's text so I can
check every row against it, and add any requirement this list is missing.

Status: **done** = built and checked with evidence; **partial** = built but not fully checked,
or only part of it built; **missing** = not built.

## Starting point (use case, voice, agent versions, digital human)

| # | Requirement (as relayed) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| S1 | Restaurant booking use case; policy: read back details and get a "yes" before `create_booking` | `restaurant.py`, `config.POLICIES` | D1, D5 | v1/v2 runs, `tests/test_tools.py` | done |
| S2 | Project setup: uv, Python 3.12, `.gitignore`, `.env.example` (4 keys, no values) | `pyproject.toml`, `.gitignore`, `.env.example` | — | secret scans before each commit: 0 hits; `.env`, `runs/`, `data/*.db` ignored | done |
| S3 | Fictional Riyadh restaurant: 1 PM-1 AM, 1-8 people; booking needs name, date, time, people, phone | `restaurant.py`, `config.py` | D5, D24, D27 | `tests/test_tools.py` | done |
| S4 | Fake tools `check_availability`, `create_booking`, saving to a local JSON file | `agent.py`, `restaurant.py` | D8 | each run's `bookings.json` | done |
| S5 | Fixed mock "today"; Thursday 9 PM fully booked; refuse outside hours and over 8 | `config.py`, `restaurant.py` | D9, D5 | benchmark runs: v1 refused all three (`docs/benchmark_sources.md`) | done |
| S6 | v1 (vague confirm rule, buried) and v2 (explicit read-back step) as separate prompt files | `prompts/v1.md`, `prompts/v2.md` | — | v1: 0/3 passed, v2: 3/3 passed (website runs, D53) | done |
| S7 | Talk to either version from the terminal, version chosen by a flag | `talk.py --version` | D6 | used for the v1 voice test (`runs/…09-30-27_v1`) | done (uses LiveKit's console mode, which is deprecated in favour of `lk agent console`) |
| S8 | A record of every conversation: each side's text, what STT heard, tool calls with timestamps | `recorder.py`, `voice.py` | D7, D14 | `runs/<id>/events.jsonl` | done |
| S9 | Cascaded voice (OpenAI STT/LLM/TTS) for both sides; said vs heard compared to separate agent mistakes from mishearing | `voice.py`, `trigger_check.py` | D2, D12, D20 | STT mismatch flags (e.g. run `…13-29-21…`) | done |
| S10 | Running and evaluating are separate; evaluation reads only saved records | `trigger_check.py`, `policy_check.py` read `runs/<id>/` | D3 | `policy_check.py runs/<id>` reruns on any saved run | done |
| S11 | English conversations | `config.STT_LANGUAGE` | D4 | — | done |
| S12 | Digital human and agent join the same LiveKit room and talk by voice | `simulate.py` (`run_call`) | D18, D21 | every simulation run | done |
| S13 | Test drives the digital human through structured fields (goal, facts, trigger, persona, expected behaviour, stop rule); trigger word for word; end_call / max turns / time limit | `digital_human.py`, `tests/no_confirm_before_booking.json` | D19, D22, D26, D56 | runs end with `end_call: booked` | done |
| S14 | Trigger check in code on both sides; a run without the trigger can't pass | `trigger_check.py`, `policy_check.py` | D20 (revised), D28, D52 | `tests/test_trigger_check.py`; run `…14-00-57…` correctly "trigger: no" | done |
| S15 | Website: FastAPI + server-rendered HTML + HTMX | `web/`, `static/htmx.min.js` | D16, D47 | `tests/test_web.py` | done |
| S16 | SQLite for tests (versions), **agent versions**, runs, results and **evaluator settings**, linked by IDs; append-only | `schema.sql`, `db.py` | D17, D32, D33, D53 | `tests/test_runs_db.py` (UPDATE/DELETE rejected) | **partial**: there is no `agent_versions` table or evaluator-settings table. Runs store the agent version name and its settings (prompt hash) in `settings_json`; results store only an evaluator version string. |

## Task 1: turn a conversation into a test

| # | Requirement (as relayed) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| T1 | Input: a saved run or a pasted transcript | `convert.py`, website New test | D29 | `docs/conversion_findings.md` | done on the command line; **partial** on the website (the New test conversion has not been run in the browser) |
| T2 | Hybrid conversion: code for exact facts, an LLM for fuzzy fields with quotes; code checks quotes; fields labelled | `convert.py` | D30, D31, D36, D37, D40 | `tests/test_convert.py`, findings doc | done (changed by D36: facts come from the caller's words, not the tool arguments; D38: expected behaviour is picked with the policy, not drafted) |
| T3 | Draft until every required field is confirmed and the trigger check passes on the test's own line | `convert.assess`, `review.mark_ready` | D30, D46 | `tests/test_web.py` (Mark ready blocked) | done (changed by D46: becoming ready is an explicit "Mark ready") |
| T4 | Versioned tests in SQLite; edits make new versions; each test links to its source | `schema.sql`, `db.py`, `review.py` | D32, D33 | append-only triggers | done |
| T5 | Same conversation as a saved run and as a pasted transcript, side by side | `docs/conversion_findings.md` | D36-D42 | tests 1-6 in the dev database | done |
| T6 | Policy picked by a human before the AI judges against it | `convert.apply_policy`, Review page | D38, D42 | findings doc §5 | done |
| T7 | What's fixed vs what varies; exact and variant trigger modes; a run records its mode/variant | `convert.llm_variants`, `variant_check`, `simulate.py --mode` | D34, D39 | variants generated and checked in tests 5-6 | **partial**: no live run has used variant mode yet |
| T8 | Links source → test version → run → evidence → result; locking; history per agent version; flaky flag; "not directly comparable" | `db.py`, `history.py`, Tests and Review pages | D35, D53 | 6 website runs; `tests/test_runs_db.py`, `tests/test_web.py` | done (the flaky flag is only checked with test data: no real test has mixed results yet) |
| T9 | Website pages: Tests, New test, Review, Run (live), with minimal help | `web/` | D46, D47, D48 | 6 runs via the Run page; `tests/test_web.py` | **partial**: the Review page's edit/confirm/policy/approve actions are tested only through code, not clicked through in a browser; the layout hasn't been reviewed with Zahra (`TODO.md`) |
| T10 | Benchmark step 1: source calls by a separate source caller, labelled in order, honest report | `benchmark/` | D43-D45, D49, D51 | `benchmark/source_runs.json`, `docs/benchmark_sources.md` | done (changed by D49/D50: v1 never "tried or misled", so the cases are now labelled with what really happened: 10 cases) |
| T11 | Answer key written by Zahra before seeing any converted test | `benchmark/answer_key_template.json` | D43, D51 | facts prefilled from briefs (`prefilled_from_brief`) | **missing**: waiting for Zahra to fill and check it |
| T12 | Convert the benchmark cases; Level 1 scoring (facts, no invented facts, goal and situation kept, failure type found, reviewer effort) | — | D43 | — | **missing** (blocked on T11, on purpose) |
| T13 | Level 2: run each converted test (trigger check passes, reproduces the failure on v1, passes on v2) | — | D43 | — | **missing** (blocked on T12) |
| T14 | Clean database before the final demo | — | memory note | dev tests 1-7 still in `data/sawt.db` | **missing** (to do just before the demo) |

## Task 2 (known only from hints: brief text needed)

| # | Requirement (as relayed) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| T2-1 | A verdict per run: pass / behavioural failure / execution failure / inconclusive, with evidence | `policy_check.py` (code, one policy) | D20, D52, D53, D54 | `policy_check_v2.json` per run; `results` table | **partial**: a basic code evaluator for one policy only; the full evaluator is Task 2 |
| T2-2 | Results page | navigation placeholder only | D46 | — | **missing** |
| T2-3 | System health page | navigation placeholder only | D46 | — | **missing** |
| T2-4 | Evaluator settings stored and linked to results | `results.evaluator_version` | D17, D35 | — | **partial** (a version string, no settings) |
| T2-5 | Repeated runs, history and a flaky flag, never only the latest result | `history.py`, Tests page | D35 | 3 + 3 website runs | done for the Task 1 screens |
| T2-6 | Anything else in the brief's Task 2 | — | — | — | **unknown**: paste the brief |

## Known gaps that affect the brief (from DECISIONS.md "Known issues")

- Slow read-back (~20 s) not investigated.
- The digital human's speech-to-text still splits the greeting (its effect on the trigger is fixed by D56).
- Repeated digits misheard: reduced for the digital human (D55); an STT hint for the agent is a future agent version.
