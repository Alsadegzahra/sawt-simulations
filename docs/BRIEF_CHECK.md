# Brief check: every requirement, where it's handled, and its status

Checked against the take-home brief (kept locally, not in the repository): the starting point, Task 1, Task 2, and the general
requirements and delivery that apply to them. Task 3 and the bonus Task 4 are out of scope
(Sawt). Rows that depend on Task 3 are marked **n/a**.

Status:
- **done**: built and checked with evidence.
- **partial**: built, but part of the requirement is missing or weak (said in the row).
- **missing**: not built or not done yet.

Last checked: 2026-12-23 (after evaluator v10, judge v2, the held-out check and the assumptions review).

## General (whole brief)

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| G1 | "Build one end-to-end product that connects the three core tasks" (Tasks 1-2 here) | `web/`, `simulate.py`, `evaluator.py`, `db.py` | D16, D17, D35, D53 | one website and one database: tests → runs → results → comparison and dashboards | done (Tasks 1-2) |
| G2 | Helps a reviewer turn a reported call failure into a repeatable test, exercise the agent, and understand whether a change improved it | Task 1 flow, `/compare`, `/quality` | D35, D53, D68 | main test (version 4): v1 failed 5 of 5, v2 passed 5 of 5; the Wilson intervals separate | done |
| G3 | "Remain dependable when many simulations run together or something fails partway through" | `run_engine.py` (up to 3 at once, one process per run, a crashed process recorded as an execution failure) | D47, D54 | many batches of 3-5 runs at once | **partial**: mostly Task 3 (out of scope); no interruption or recovery test |
| G4 | "For every task you implement, provide a runnable benchmark and its measured results"; the benchmark assesses the product, not only the voice agent | `benchmark/`, `docs/benchmark_task*_results.md` | D43, D76-D80 | Task 1: facts 50 of 50, goal 9 of 10 yes, situation 8 of 10 yes, Level 2 runs. Task 2: 41 of 41 cases | done; runnable from a clone since D80 (the Task 2 benchmark's edited cases need an OpenAI key for the judge) |
| G5 | "Explain what your evidence establishes" | both benchmark docs (limits sections), the comparison's "what it can't establish" box | D68 | — | **partial**: the held-out check is small (12 runs, 12 of 12 with v9), has only passes and behavioural failures, and was then used to build v10 (D87), so v10 needs a new held-out set |

## Starting point

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| S1 | LiveKit Agents SDK; two agents talking through voice (the agent under test and a digital human) | `simulate.py` (`run_call`), `digital_human.py`, `agent.py` | D2, D18, D21 | every simulation run | done |
| S2 | One simple use case used throughout | restaurant table booking | D1 | all runs and tests | done |
| S3 | Agent instructions and a small tool implementation | `prompts/v1.md`, `prompts/v2.md`, `restaurant.py` | D5, D8, D24 | `tests/test_tools.py` | done |
| S4 | "Your own example of a conversation that went wrong" | `runs/…11-05-20…_v1`, committed (D80) | D11, D80 | the example run is in the repository (not yet clicked through from a clone) | done |
| S5 | A working website whose screens connect to the implementation: prepare tests, start runs, follow progress, review results | `web/` | D16, D46, D47, D72-D74 | Tests, New test, Review, Run (live), result page, Compare, Quality, Health | done |
| S6 | Layout, interactions and information hierarchy show product judgment | `web/templates/` | D46, D48, D70 | — | **done**: restyled to the pipeline page and cut to the D70 layout (question title, verdict first, the rest folded), at Zahra's direction; an end-to-end check of every step passed (2026-12-23) |
| S7 | LiveKit Cloud or self-hosted; the app runs locally | LiveKit Cloud via `.env` | — | runs | done |
| S8 | Code, accounts and test materials set up | `README.md` setup, `.env.example` | — | — | done |

## Task 1: turn a failed conversation into a targeted voice test

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| T1-1 | A policy-following mistake (e.g. no confirmation before booking), fixed by a prompt update | v1 vs v2 prompts | D1 | main test: v1 0 of 5, v2 5 of 5 | done |
| T1-2 | On the website, a reviewer can add a recorded conversation or transcript and turn it into a saved digital-human test | New test page → `convert.convert` | D29 | conversion used for the benchmark's 10 cases | **partial**: (a) the website path isn't confirmed end to end by a person (the benchmark used the same code from the command line); (b) "recorded conversation" means a saved simulation run here; uploading audio was rejected (D29) |
| T1-3 | The UI shows what the reviewer sees, what they can change, and how they know the test is ready | Review page: labels, quotes, readiness list, Mark ready | D46, D48 | `tests/test_web.py` | **partial**: tested through the HTTP test client; the layout isn't reviewed |
| T1-4 | A simple, concrete failure from the use case | booking without a read-back and a yes | D1 | — | done |
| T1-5 | Identify the caller's goal, relevant context, the behaviour to test, the expected outcome | fields `goal`, `fact.*`, `mock_today`, `seed_bookings`, `policy`, `expected_behaviour`; computed `expected_outcome` | D30, D34, D38 | Review page | done |
| T1-6 | The reviewer can inspect and adjust the test before running it | confirm / edit / policy / variants, each a new version; only ready tests run | D33, D46 | `tests/test_web.py` | done (same caveat as T1-3) |
| T1-7 | The digital human exercises the situation and responds to the agent it meets | fixed trigger, then a free LLM caller; trigger check on both sides | D19, D20, D56, D62 | "trigger happened" on every result | done |
| T1-8 | Decide what stays fixed and what may vary; not a replay of both sides | fixed: goal, facts, trigger, starting data, policy, stop rule; varies: everything after the trigger; exact and variant modes | D34, D39 | variant-mode runs | done |
| T1-9 | Run against two agent versions with a meaningful difference | v1, v2 | D53 | main test 5 + 5 runs; 10 benchmark tests on both | done |
| T1-10 | Keep the source conversation, test definition, expected behaviour and run evidence connected | source → test version → run → `runs/<id>/` → result | D35, D53 | `tests/test_runs_db.py`; links on the Review and result pages | done |
| T1-11 | Make clear which version was tested | agent version and test version on each run and result | D35, D53 | Tests page per agent version; result page header | done |
| T1-12 | Keep earlier results when the test is rerun or edited | append-only tables; runs on older versions marked "not directly comparable" | D33, D35, D53 | test #7: runs on versions 1 and 4 | done |
| T1-13 | Explain what was inferred, what the reviewer confirmed, and why the test is a useful check | README "Task 1" section | — | — | **partial**: marked DRAFT, not reviewed by Zahra |
| T1-B1 | Benchmark: several conversations that exposed different failures | `benchmark/` | D43, D44, D49 | 15 source calls; 10 cases with different failures, plus 2 controls | done |
| T1-B2 | Criteria defined before measuring | answer key and Level 1/2 criteria | D43, D51, D57 | `benchmark/answer_key_template.json`, filled by Zahra before conversion | done |
| T1-B3 | Convert each case into a test and assess goal, facts and situation | `benchmark/run_benchmark.py`, `human_sheet_v1.json` | D43, D57, D61 | facts 50 of 50 (converter v2), 0 invented; goal 9 yes + 1 partly; situation 8 yes + 2 partly | done |
| T1-B4 | A runnable benchmark with measured results and limits; show the cases, how they were assessed, the overall results, and examples that worked or missed | `docs/benchmark_task1_results.md` | D43, D57-D64 | Level 1, human scores, Level 2 (as converted and after review), re-scored with v7-v9 | **partial**: reviewer effort not counted; Level 2 is 1 run per version per test |

## Task 2: evaluate conversations and make results trustworthy

| # | Requirement (brief) | Where | Decisions | Evidence | Status |
|---|---|---|---|---|---|
| T2-1 | Define how each conversation is evaluated | `evaluator.py` v10: run health, trigger, on script, in role, read-back and clear yes per attempt, claims, booking matches, goal, replacement | D59, D66, D75, D78 | `evaluation_v9.json` per run | done |
| T2-2 | The expected behaviour and evaluation criteria can be inspected before a run | criteria table on the Review and Run pages | D65 | — | done |
| T2-3 | A chosen mix of deterministic checks, model-assisted judgments and human review | code checks; AI judge for 3 narrow questions (clear yes, replacement, drift); "needs a human look" when the keys disagree or the judge is unsure; reviewer verdicts on the result page | D59, D67, D85 | Task 2 benchmark cases 15, 22, 23; `tests/test_reviews.py` | done: "needs a human look" on uncertain runs; a reviewer verdict (agree / override, with a reason, name and time) is stored append-only beside the result (D85) |
| T2-4 | Explain pass / behavioural failure / execution failure / inconclusive | evaluator PRIORITY text, README Task 2, "?" help | D66 | — | done |
| T2-5 | Ground conclusions in conversation and tool evidence: why it passed or failed, where the evidence comes from, uncertainty | every check stores reason, evidence, quote, turn, tool call, who decided, and why it's unsure | D59, D72 | result page | done |
| T2-6 | A completed session is not automatically a success | the outcome comes from the evidence, not the end reason | D20, D53 | v1 runs that ended "end_call: booked" are behavioural failures | done |
| T2-7 | Missing evidence or a failed evaluator never silently becomes a pass | a crashing check gives "?"; an unreadable record gives an execution failure; a judge error or broken quote gives "?" | D66, D75 | Task 2 benchmark cases 19-23: none passed | done |
| T2-8 | Evaluation settings and test versions attached to results | evaluator version, judge model and judge version, test version, run settings | D17, D35, D53, D79 | `results` table, `evaluation_v<N>.json` | done |
| T2-9 | A later successful retry doesn't erase an earlier failure | append-only; full history; flaky flag | D35, D53 | `tests/test_runs_db.py`, `tests/test_web.py` | done |
| T2-10 | A results view and dashboards for agent behaviour: metrics, charts, filters, drilldowns | `/quality`, `/numbers/<key>`, result page | D70, D74 | — | done |
| T2-11 | Dashboards for the health of the system running the tests | `/health` | D70, D74 | — | **partial**: latency and cost per run are logged only since D74, so those cards rest on 2 runs |
| T2-12 | Move easily from a concerning result to its evidence | dashboard number → its runs → result page → check → highlighted turns in the timeline | D72, D74 | — | done |
| T2-13 | Show a comparison between agent versions, and what it supports and cannot establish | `/compare`: Wilson intervals, pass^k, "run N more", comparability checklist, "what it can't establish" box | D68, D69, D73 | main test v1 0 of 5 vs v2 5 of 5 | done |
| T2-14 | Investigate a problem from the Task 3 swarm | — | — | — | **n/a** (Task 3 out of scope); the demo investigates a problem found in Task 1 instead |
| T2-B1 | A benchmark of the evaluation and results product: what success means, measurement, results, limits | `benchmark/task2_*`, `docs/benchmark_task2_results.md` | D76-D79 | 41 labelled cases: 41 of 41 outcomes, 121 of 121 designed checks, 0 must-not broken | **partial**: the 41 cases aren't held out; 12 fresh runs labelled blind agree 12 of 12 with v9 (D81), but only passes and behavioural failures, and they are development data for v10 (D87); the results pages are checked for evidence links (D84), not timed with a reviewer |

## Delivery

| # | Requirement (brief) | Status |
|---|---|---|
| L1 | Repository link | **missing**: no remote set; nothing pushed |
| L2 | A 5-minute Loom video covering the story, the website, a targeted test with a real voice run, evaluation and dashboards (version comparison, agent vs simulation failure, an evaluator limitation), and each benchmark | **missing** |
| L3 | Clean database before the demo | **missing** (to do just before recording) |

## Changes from the previous version of this file

- **Task 2 rows updated** to what's built: T2-1 to T2-13 and T2-B1 (the results view,
  dashboards, comparison and Task 2 benchmark were missing before).
- **Now done:** G1, G2, G4, S4 (the example run is committed, D80), S5, T1-B3.
- **Still partial:** G3, G5, T1-2, T1-3, T1-13, T1-B4, T2-11, T2-B1.
- **Now done (D85):** T2-3, reviewer verdicts are recorded.
