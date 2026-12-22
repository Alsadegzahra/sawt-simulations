# Brief check: every requirement, where it's handled, and its status

Checked against [brief.md](brief.md): the starting point, Task 1, Task 2, and the general
requirements and delivery that apply to them. Task 3 and the bonus Task 4 are out of scope
(Sawt). Rows that depend on Task 3 are marked **n/a**.

Status:
- **done**: built and checked with evidence.
- **partial**: built, but part of the requirement is missing or not yet shown.
- **missing**: not built.

Last checked: 2026-12-22.

## General (whole brief)

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| G1 | "Build one end-to-end product that connects the three core tasks" (Tasks 1-2 here) | `web/`, `simulate.py`, `db.py` | D16, D17, D35, D53 | one website and one database for Task 1; Task 2 views not built | **partial** |
| G2 | Helps a reviewer turn a reported call failure into a repeatable test, exercise the agent, and understand whether a change improved it | Task 1 flow, run history | D35, D53 | the main test: v1 failed 0/3, v2 passed 3/3 | **partial**: the "understand whether a change improved it" part needs the Task 2 results view |
| G3 | "Remain dependable when many simulations run together or something fails partway through" | `run_engine.py` (up to 3 at once, one process per run, a crashed process recorded as an execution failure) | D47, D54 | 6 runs, 3 at once; 15 benchmark runs, 5 at once | **partial**: mostly Task 3 (out of scope); no interruption or recovery test |
| G4 | "For every task you implement, provide a runnable benchmark and its measured results"; the benchmark assesses the product, not only the voice agent | `benchmark/` | D43 | Task 1: source calls and labels only | **missing** for both tasks: no scored result yet (see T1-B*, T2-B1) |
| G5 | "Explain what your evidence establishes" | README DRAFT section, `docs/` | — | — | **partial**: no benchmark results to explain yet |

## Starting point

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| S1 | LiveKit Agents SDK; two agents talking through voice (the agent under test and a digital human) | `simulate.py` (`run_call`), `digital_human.py`, `agent.py` | D2, D18, D21 | every simulation run | done |
| S2 | One simple use case used throughout | restaurant table booking | D1 | all runs and tests | done |
| S3 | Agent instructions and a small tool implementation | `prompts/v1.md`, `prompts/v2.md`, `restaurant.py` | D5, D8, D24 | `tests/test_tools.py` | done |
| S4 | "Your own example of a conversation that went wrong" | `runs/…09-30-27_v1` (Zahra's voice call), `runs/…11-05-20…_v1` (the example's source) | D11 | kept on disk; `runs/` is not committed | **partial**: the example run isn't in the repository, so a reviewer cloning it has no example conversation, and "Load the example" fails without it |
| S5 | A working website whose screens connect to the implementation: prepare tests, start runs, follow progress, review results | `web/` | D16, D46, D47 | Tests, New test, Review, Run (live), run evidence page | **partial**: "review results" is only per-test history and a run page; the results view is Task 2 |
| S6 | Layout, interactions and information hierarchy show product judgment | `web/templates/` | D46, D48 | — | **partial**: not yet reviewed with Zahra (`TODO.md`) |
| S7 | LiveKit Cloud or self-hosted; the app runs locally | LiveKit Cloud via `.env` | — | runs | done |
| S8 | Code, accounts and test materials set up | `README.md` setup, `.env.example` | — | — | done |

## Task 1: turn a failed conversation into a targeted voice test

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| T1-1 | A policy-following mistake (e.g. no confirmation before booking), fixed by a prompt update | v1 vs v2 prompts | D1 | v1: 0/3 passed, v2: 3/3 passed | done |
| T1-2 | On the website, a reviewer can add a recorded conversation or transcript and turn it into a saved digital-human test | New test page → `convert.convert` | D29 | conversion works on the command line (tests 1-6) | **partial**: (a) the website conversion has never been run, only the page renders; (b) "recorded conversation" means a saved simulation run here; uploading an audio recording was rejected (D29) |
| T1-3 | The UI shows what the reviewer sees, what they can change, and how they know the test is ready | Review page: labels, quotes, readiness list, Mark ready | D46, D48 | `tests/test_web.py` | **partial**: the buttons are tested through the HTTP test client, not clicked through by a person; the layout isn't reviewed |
| T1-4 | A simple, concrete failure from the use case | booking without a read-back and a yes | D1 | — | done |
| T1-5 | Identify the caller's goal, relevant context, the behaviour to test, the expected outcome | fields `goal`, `fact.*`, `mock_today`, `seed_bookings`, `policy`, `expected_behaviour`; computed `expected_outcome` | D30, D34, D38 | Review page | done |
| T1-6 | The reviewer can inspect and adjust the test before running it | confirm / edit / policy / variants, each a new version; only ready tests run | D33, D46 | `tests/test_web.py` | done (same caveat as T1-3) |
| T1-7 | The digital human exercises the situation and responds to the agent it meets | fixed trigger, then a free LLM caller; trigger check on both sides | D19, D20, D56 | "trigger happened: yes" in the latest runs | done |
| T1-8 | Decide what stays fixed and what may vary; not a replay of both sides | fixed: goal, facts, trigger, starting data, policy, stop rule; varies: everything after the trigger; exact and variant modes | D34, D39 | live variant run `…17-51-14…_v1` (var2: trigger said and heard, behavioural failure) | done |
| T1-9 | Run against two agent versions with a meaningful difference | v1, v2 | D53 | 3 + 3 website runs (test #7 version 1) | done |
| T1-10 | Keep the source conversation, test definition, expected behaviour and run evidence connected | source → test version → run → `runs/<id>/` → result | D35, D53 | `tests/test_runs_db.py`; links on the Review and run pages | done |
| T1-11 | Make clear which version was tested | agent version and test version on each run and result | D35, D53 | Tests page per agent version; run page header | done |
| T1-12 | Keep earlier results when the test is rerun or edited | append-only tables; runs on older versions marked "not directly comparable" | D33, D35, D53 | test #7: 8 runs on versions 1 and 4 | done |
| T1-13 | Explain what was inferred, what the reviewer confirmed, and why the test is a useful check | README "Task 1 (DRAFT)" | — | — | **partial**: still a draft, not reviewed |
| T1-B1 | Benchmark: several conversations that exposed different failures | `benchmark/` | D43, D44, D49 | 15 source calls; failures found: no read-back in several situations, a double booking, plus a correct-refusal control case | done |
| T1-B2 | Criteria defined before measuring | answer key and Level 1/2 criteria | D43, D51, D57 | `benchmark/answer_key_template.json`, filled by Zahra and validated | done |
| T1-B3 | Convert each case into a test and assess goal, facts and situation | `benchmark/run_benchmark.py` | D43, D57 | 10 conversions; facts scored by code (converter v2: 50 of 50, 0 invented) | **partial**: goal and situation scores wait for Zahra's sheet |
| T1-B4 | A runnable benchmark with measured results and limits; show the cases, how they were assessed, the overall results, and examples that worked or missed | `benchmark/run_benchmark.py`, `docs/benchmark_task1_results.md` | D43, D57-D60 | Level 1 and Level 2 results with examples and limits | **partial**: interim; the human scores, reviewer effort and the final write-up are missing |

## Task 2: evaluate conversations and make results trustworthy

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| T2-1 | Define how each conversation is evaluated | `policy_check.py` (code check for one policy) | D20, D52, D53, D54 | `policy_check_v2.json` per run | **partial**: one deterministic check only |
| T2-2 | The expected behaviour and evaluation criteria can be inspected before a run | Review page shows the policy and expected behaviour | D38 | — | **partial**: the evaluator's actual rules (what counts as a read-back and a yes) are only in code and docs, not shown in the UI |
| T2-3 | A chosen mix of deterministic checks, model-assisted judgments and human review | deterministic only | — | — | **partial**: there is no model-assisted judgment of runs and no human review of results |
| T2-4 | Explain pass / behavioural failure / execution failure / inconclusive | `policy_check.py` docstring, "?" help on the website | D20, D48, D54 | `tests/test_label_sources.py` | done (the rules are "assumed" in D54, waiting for Zahra's review) |
| T2-5 | Ground conclusions in conversation and tool evidence: why it passed or failed, where the evidence comes from, uncertainty | the result stores why, the tool call, the turn and the flags; run page | D53 | run page for `…13-52-02…_v1` | **partial**: uncertainty only shows as STT-mismatch flags; the evaluator gives no confidence level and doesn't show uncertain matches |
| T2-6 | A completed session is not automatically a success | the outcome comes from the evidence, not the end reason | D20, D53 | v1 runs that ended "end_call: booked" are behavioural failures | done |
| T2-7 | Missing evidence or a failed evaluator never silently becomes a pass | from the website: a crash becomes an execution failure; no booking or no trigger check → inconclusive | D53, D54 | `tests/test_label_sources.py` | **partial**: from the command line, if the evaluator crashes the run gets no result row, so it doesn't appear in the database (not a pass, but silently missing); the evaluator-crash case has no test |
| T2-8 | Evaluation settings and test versions attached to results | each result has an evaluator version; each run has a test version and settings | D17, D35, D53 | `results.evaluator_version`, `runs.settings_json` | **partial**: no evaluator settings stored, only a version label; no `agent_versions` table (D17 listed one) |
| T2-9 | A later successful retry doesn't erase an earlier failure | append-only; full history; flaky flag | D35, D53 | `tests/test_runs_db.py`, `tests/test_web.py` | done |
| T2-10 | A results view and dashboards for agent behaviour: metrics, charts, filters, drilldowns | navigation placeholder "Results (soon)" | D46 | — | **missing** |
| T2-11 | Dashboards for the health of the system running the tests | placeholder "System health (soon)" | D46 | — | **missing** |
| T2-12 | Move easily from a concerning result to its evidence | Tests → Review → run page (transcript, tool calls, outcome) | D46 | links work | **partial**: no results list to start from; the run page doesn't highlight the deciding turn in the transcript |
| T2-13 | Show a comparison between agent versions, and what it supports and cannot establish | per-agent history on the Tests and Review pages | D35 | v1 0/3 vs v2 3/3 | **partial**: no comparison view, no statement of what 3 runs can and can't show, no sample-size warning |
| T2-14 | Investigate a problem from the Task 3 swarm | — | — | — | **n/a** (Task 3 out of scope); a substitute problem could be the double booking or the repeated-digit mishearing |
| T2-B1 | A benchmark of the evaluation and results product: what success means, measurement, results, limits | — | — | — | **missing** |

## Delivery

| # | Requirement (brief) | Status |
|---|---|---|
| L1 | Repository link | **missing**: nothing pushed yet; no remote set |
| L2 | A 5-minute Loom video: problem and priorities, website walkthrough, creating a targeted test from the example conversation with a real voice run, evaluation and dashboards (version comparison, agent vs simulation failure, a limitation of the evaluator), and each benchmark's design and results | **missing**; the "evaluation and dashboards" part needs T2-10 to T2-13 |
| L3 | Clean database before the demo | **missing** (to do just before recording; dev tests 1-7 are in `data/sawt.db`) |

## Changes from the previous version of this file

- **Checked against the real brief.** New rows: G1-G5, S4-S6, T1-B1 to T1-B4, T2-2, T2-3,
  T2-5 to T2-7, T2-12 to T2-14, T2-B1, L1, L2.
- **Downgraded to partial:**
  - S4: the example conversation isn't in the repository.
  - T1-2: an audio recording can't be uploaded, and the website conversion has never been run.
  - T2-7: an evaluator crash from the command line leaves no result.
- **Now done:** T1-8. The main test ran live in variant mode: run `…17-51-14…_v1`, test #7
  version 4, var2.
