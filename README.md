# sawt-simulations

Voice-agent simulations for a restaurant table-booking agent (LiveKit Agents, Python).
Policy under test: the agent must read back the booking details and get a "yes" before it
calls `create_booking`.

## The pipeline

```mermaid
flowchart TD
    A["1. Failed conversation<br/><i>saved run or pasted transcript</i>"]
    B["2. Converter — Task 1<br/>In: conversation → Out: draft test<br/><i>Code extracts facts; gpt-4.1 drafts fuzzy fields and trigger variants; code verifies quotes</i>"]
    C["3. Test review — Task 1<br/>In: draft → Out: ready test (versioned, append-only)<br/><i>Reviewer confirms every field, picks the policy, approves variants; Mark ready</i>"]
    D["4. Simulation<br/>In: ready test + agent v1/v2 → Out: run record<br/><i>LiveKit, both sides cascaded STT → gpt-4.1 → TTS; trigger line exact or an approved variant</i>"]
    E["5. Evaluator — Task 2<br/>In: run record → Out: 1 of 4 outcomes + evidence<br/><i>Code checks; gpt-4.1 judge for 3 narrow questions; no silent pass</i>"]
    F["6. Results and dashboards — Task 2<br/>In: results → Out: v1 vs v2 verdict, runs flagged for a human look; reviewer verdicts recorded<br/><i>result page, /compare with Wilson intervals, /quality, /health</i>"]
    G[["Benchmarks<br/>Task 1: facts 50/50, goal 9/10, situation 8/10<br/>Task 2: 41/41 labelled cases (not held out), 12/12 held-out runs (pass + behavioural failure only), judge models compared (all 12/12 held out)"]]

    A --> B --> C --> D --> E --> F
    G -. checks .-> B
    G -. checks .-> E
    G -. checks .-> F
```

| Step | Task | Input | Output | Key decision |
|---|---|---|---|---|
| 1. Failed conversation | 1 | a saved run or a pasted transcript | the source conversation | D29: no audio upload |
| 2. Converter | 1 | the source conversation | a draft test | D30: code for exact facts, gpt-4.1 for fuzzy fields, quotes checked |
| 3. Test review | 1 | the draft | a ready test version | D33, D46: every edit is a new version; only "Mark ready" makes it runnable |
| 4. Simulation | 1 | a ready test + agent v1 or v2 | a run record (`runs/<id>/`) | D2, D34: cascaded voice on both sides; the trigger is fixed, the rest varies |
| 5. Evaluator | 2 | the run record | one outcome, every check with evidence | D66: violation wins; a check that can't decide is "?", never a pass |
| 6. Results and dashboards | 2 | the results | the version verdict, runs flagged for a human look; reviewer verdicts recorded | D68: "improved" only when the Wilson intervals separate, else "no clear difference" (D86); D85: reviews kept beside the result |

## Repo map

| Folder or file | What it is |
|---|---|
| top level `*.py` | The app: the agent and digital human (`agent.py`, `digital_human.py`, `voice.py`), simulations (`simulate.py`, `talk.py`), the converter and review (`convert.py`, `review.py`), the evaluator and judge (`evaluator.py`, `judge.py`, `trigger_check.py`), storage (`db.py`, `schema.sql`) and settings (`config.py`). See "What each file does" below. |
| `web/` | The website (FastAPI + Jinja2 + htmx): `app.py`, `templates/`, `static/`. |
| `prompts/` | The agent's system prompts, `v1.md` and `v2.md` (the only difference between the versions). |
| `tests/` | The pytest files (`test_*.py`) plus 3 simulation test files: `no_confirm_before_booking.json` (the main test), `correction_during_readback.json` (held-out check) and `two_separate_tables.json` (a Task 2 case). |
| `benchmark/` | Both benchmarks: scripts, cases, source transcripts, the held-out set, and every result file in `benchmark/results/` (versioned, never overwritten). |
| `runs/` | The committed evidence runs (one folder per call: events, bookings, meta, evaluations). |
| `scripts/` | Maintenance scripts: re-evaluate every saved run, judge consistency. Run with `uv run python -m scripts.<name>`. |
| `data/` | Seed bookings, the judge call log and the judge consistency result. The database (`data/sawt.db`) is created locally and not committed. |
| `docs/` | Write-ups: both benchmark results, the brief check, conversion findings, benchmark sources, assumptions reviewed. |
| `DECISIONS.md` | Every design decision (D1-D88): the options, the choice, why, and what would change it. |

**The two benchmark results:**
- **Task 1** (conversation → test): [docs/benchmark_task1_results.md](docs/benchmark_task1_results.md);
  latest files `benchmark/results/level1_v2.json` (facts), `human_sheet_v1.json` (goal and
  situation) and `level2_v6.json` / `level2_reviewed_v3.json` (do converted tests reproduce
  the failure).
- **Task 2** (evaluating runs): [docs/benchmark_task2_results.md](docs/benchmark_task2_results.md);
  latest files `benchmark/results/task2_v6.json` (41 designed cases), `heldout_v1.json` (12
  held-out runs) and `judge_compare_v4.json` / `v5` (judge models).

## Setup

```bash
uv sync                      # installs Python 3.12 deps into .venv
cp .env.example .env         # then put your OPENAI_API_KEY in .env
```

Talking to the agent in console mode only needs `OPENAI_API_KEY`. Simulations (two agents
talking through a LiveKit room) need all four keys.

**Results and benchmarks:**
- Task 1: [docs/benchmark_task1_results.md](docs/benchmark_task1_results.md)
- Task 2: [docs/benchmark_task2_results.md](docs/benchmark_task2_results.md)
- Every design decision, with its options and reasons: [DECISIONS.md](DECISIONS.md)
- Brief requirement by requirement: [docs/BRIEF_CHECK.md](docs/BRIEF_CHECK.md)

## Talk to the agent

```bash
uv run python talk.py --version v1          # speak with v1 (uses your mic and speakers)
uv run python talk.py --version v2          # speak with v2
uv run python talk.py --version v2 --text   # type instead of speaking
```

Press Ctrl+C to end the call. Each call is saved to `runs/<start-time>_<version>/`.

## Run a simulation (digital human calls the agent)

```bash
uv run python simulate.py --test tests/no_confirm_before_booking.json --agent v1
uv run python simulate.py --test tests/no_confirm_before_booking.json --agent v2
```

Needs all four keys in `.env`. Creates a fresh LiveKit room, runs both agents in it by voice,
prints the conversation, stops (end_call / max turns / time limit), deletes the room, and saves
one run folder `runs/<start-time>_<test-id>_<version>/`.

**Hear a call live:** add `--listen`. The script prints your LiveKit URL and a listen-only
token, then waits (up to 60 s) until you join before anyone speaks. Open meet.livekit.io,
choose Custom, paste both, and join with mic and camera off. Runs aren't saved as audio.

## Turn a conversation into a test (draft → ready)

```bash
uv run python convert.py --run runs/<run-id>            # from a saved run
uv run python convert.py --transcript call.txt          # from a pasted "Caller:/Agent:" transcript
uv run python review.py show 1                          # look at the draft
uv run python review.py confirm 1 --all                 # or confirm fields one by one
uv run python review.py set-policy 1 confirm_before_booking   # pick the policy first; then the
                                                              # LLM judges the call against it
uv run python review.py set 1 fact.name '{"value": "Sara", "accept": ["sara", "sarah"]}'
uv run python review.py set 1 mock_today '"2027-01-06"'      # pasted transcripts: confirm the date
uv run python review.py approve-variant 1 var1 var3
uv run python review.py mark-ready 1                         # only when every check passes
uv run python review.py export 1 --out tests/from_run.json   # ready tests only
uv run python simulate.py --test tests/from_run.json --agent v2 --mode variant --variant var1
```

Facts are parsed by code from what the **caller** said; the agent's tool-call arguments are
only compared with them and differences are flagged. Each field is labelled `from_evidence`
(code, from the source), `ai_inferred` (gpt-4.1, with a quote that code checks), `default`
(project config), `from_policy` (picked policy) or `reviewer_confirmed`. A test is ready when
every required field is reviewer-confirmed (or from the picked policy) and its trigger line
contains all the facts, and the reviewer has clicked "Mark ready". Every review action saves a new test version in
`data/sawt.db`; nothing is overwritten.

## Task 1: from a conversation to a test (DRAFT)

> **DRAFT**, to be reviewed by Zahra. Benchmark results: [docs/benchmark_task1_results.md](docs/benchmark_task1_results.md).

A reviewer starts from a conversation where the agent went wrong. It can be a saved
simulation run or a pasted transcript of a real call. The product turns it into a test that
can be run again on any agent version.

**What the product infers**
- **By code, from the evidence:**
  - The caller's facts (name, party size, date, time, phone), parsed as values from what the
    caller said. Relative words like "tomorrow" are resolved with the call's date. When code
    isn't sure, the fact is flagged "uncertain".
  - The trigger: the caller's first line.
  - For saved runs, also: the tool calls in order, and differences between what the agent
    booked and what the caller said.
  - For saved runs, "what went wrong", stated by code. For example: "create_booking called
    with no agent turn between the trigger and the booking".
- **By an AI (gpt-4.1), with a quote for each field:**
  - The caller's goal and persona.
  - For pasted transcripts, "what went wrong", judged only against the policy the reviewer
    picked.
  - Code checks that every quote really appears in the conversation, and flags it
    "unsupported" if not.
- **Trigger variants:** a few rewordings of the trigger, generated once. Code checks that each
  keeps every fact and the caller's own words (e.g. "tomorrow", the name's spelling).

Every field shows where it came from: `from_evidence`, `ai_inferred`, `default`,
`from_policy` or `reviewer_confirmed`.

**What the reviewer confirms**
- **The policy**, picked from a list before the AI judges anything. The expected behaviour
  comes with it. The criteria are chosen by a human, not inferred.
- **Every required field:** confirmed as is, or edited. Each action saves a new test version;
  nothing is overwritten.
- **The call's date** for pasted transcripts, so "tomorrow" means the right day.
- **Which trigger variants may be used.**
- **"Mark ready"**, which only works when every field is confirmed and the trigger line
  contains all the facts. The Review page shows exactly what is left.

**What's fixed and what varies**
- **Fixed in a test version:**
  - the goal and the facts;
  - the trigger (every detail in one turn);
  - the starting data (the mock "today" and the existing bookings);
  - the policy and the expected outcome;
  - the stop rule.
- **Varies from run to run:** everything after the trigger. The digital human reacts to the
  agent in its own words.
- **Two trigger modes:** the exact line, or one of the approved variants. Variants are never
  newly generated at run time, so every agent version meets the same callers.
- **Each run records** its test version, agent version, mode, variant and all settings.
  Results from different test versions are marked "not directly comparable".

**Why the test is a useful check**
- **It tests the one situation that went wrong.** The trigger check confirms, from what the
  digital human said and what the agent's speech-to-text heard, that the situation really
  happened.
  - If it didn't happen, the run can't pass; it is inconclusive.
  - A rule broken anyway is still a failure, because misheard facts don't excuse skipping a
    read-back.
- **The verdict comes from evidence.** The evaluator (Task 2, below) checks the tool calls
  and the spoken lines (was `create_booking` called after a read-back and a clear yes?) and
  saves which turn and which tool call decided it.
- **It tells agent versions apart.** On the main test (test version 4), v1 failed 5 of 5 runs
  and v2 passed 5 of 5. Every test keeps its full history per agent version and flags mixed
  results as flaky, so one lucky pass can't hide earlier failures.
- **What the fix costs:** on the main test, v2's calls are about 25 s longer (median 64 s →
  89 s) with one more agent turn, and the booking comes about 29 s after the trigger instead of
  2.5 s (D83, from saved timestamps).
- **Limits:**
  - Only one policy is checked in code so far.
  - Only English.
  - The digital human is easier to understand than real callers (for example, it says phone
    numbers in groups, D55).
  - How faithfully a converted test represents its source conversation is what the Task 1
    benchmark measures (D43); see its results and limits in
    [docs/benchmark_task1_results.md](docs/benchmark_task1_results.md).

## Task 2: evaluating runs and trusting the results

**How a run is evaluated** (`evaluator.py`, v10). Each run is evaluated from its saved
record only, so it can be re-evaluated at any time (D3). The checks run in order, and every
check saves its verdict, reason, evidence and who decided it (code or the AI judge):
- **run health:** the call finished normally, both sides spoke and heard audio, there was no
  crash in our code, and the evidence files exist;
- **test validity:** the trigger was said and heard; the digital human stayed on script
  (no invented details) and in role (an AI-judge question, asked only when a booking differs
  from the test's request);
- **for every create_booking:** every booked detail was read back first, and the caller's reply
  was a clear yes. The clear yes has two keys: code (a yes word, no "but", "wait", ...) and the
  AI judge, whose quote must be in the reply;
- **outcome:** no "booked", "cancelled" or "changed" claim that the bookings don't back; each booking matches what
  the caller asked; the final goal is met; with two bookings, was it a replacement or an
  addition?

The criteria are shown on every test before a run (D65).

**One main outcome** (D66, "violation wins"):
- **behavioural failure:** the agent broke a rule;
- **execution failure:** our side broke (a crash, a missing evidence file), and no rule was
  broken;
- **inconclusive:** the test situation didn't happen or the digital human drifted, or a check
  couldn't decide ("?", e.g. the judge timed out or the code and the judge disagree);
- **pass:** everything else.

Every other problem is still listed. A check that can't decide is never counted as a pass.
Results are append-only and carry the evaluator version, judge model and judge version, test
version and run settings. A later pass never hides an earlier failure.

**The results views** (all on the website, below): a result page per run, the version
comparison, and two dashboards. Every number on the dashboards links down to the runs behind
it and their evidence.

**Benchmark:** 41 designed cases with Zahra's labels; evaluator v10 agrees on 41 of 41, as
v9 did. That is not a held-out score: the rules were tuned on these cases. On 12 fresh runs
labelled blind before scoring, the frozen v9 agreed on 12 of 12 (Wilson 95% 0.76 to 1.00).
That set had only passes and behavioural failures. v10 was then built from what those 12
runs showed (D87), so **they are now development data, and a new held-out set is needed**
to score v10 fairly. See
[docs/benchmark_task2_results.md](docs/benchmark_task2_results.md).

**Limits:**
- One use case, one policy, English only.
- The AI judge, the agent, the digital human and the test drafter are all gpt-4.1.
- The held-out check is small (12 runs), has only passes and behavioural failures, and was
  used to build v10, so v10 has no held-out score yet.
- **Judge model: measured** (D82, table below). gpt-4.1 stays the judge. The comparison
  favours it, because the prompts were tuned on gpt-4.1.
- **Agent models: no alternative was measured** (D12, D31). The agent, the digital human and the
  converter use gpt-4.1 because it was the LiveKit plugin's default and worked with strict
  structured output. On the main test, v2 with gpt-4.1 passed 5 of 5. A comparison with a
  smaller model (e.g. gpt-4.1-mini: pass^k, latency, cost) was scoped and deliberately skipped
  for time. So the choice is "default that works", not "best measured", and cost and latency
  per model are unknown.

**Judge model comparison** (D82; 41 benchmark cases, only the judge's model changes):

| Judge model (reasoning effort) | Outcome matches label (of 41) | Forbidden outcomes | Same as gpt-4.1: clear yes / replacement / drift | Same when asked again | Latency per question | Cost per 100 questions |
|---|---|---|---|---|---|---|
| **gpt-4.1** (current) | **41** | **0** | — | 42-43 of 43 | 1.2-1.4 s | $0.096 |
| gpt-4.1-mini | 39 | 1 | 32/32 / 3/4 / 5/7 | 43 of 43 | 1.6 s | $0.019 |
| gpt-5.4-mini (none, the default) | 37 | 2 | 30/32 / 4/4 / 4/7 | 42 of 43 | 1.6 s | $0.044 |
| gpt-5.4-mini (low) | 38 | 2 | 29/32 / 3/4 / 6/7 | 40 of 43 | 1.5 s | $0.064 |
| gpt-5.4-mini (medium) | 39 | 1 | 28/32 / 3/4 / 6/7 | 41 of 44 | 1.8 s | $0.096 |
| gpt-5.4 (none) | 39 | 1 | 27/32 / 4/4 / 6/7 | 43 of 44 | 2.0 s | $0.149 |
| gpt-5.4 (low) | 38 | 1 | 27/32 / 3/4 / 4/7 | 41 of 44 | 2.4 s | $0.201 |

**This comparison favours gpt-4.1:** the judge prompts were written and tuned while running
gpt-4.1, and the 41 cases are the ones the evaluator rules were tuned on. A model that
disagrees with gpt-4.1 isn't necessarily wrong; on these cases it disagrees with Zahra's
labels too, but a fair test would tune the prompts per model and score held-out runs.

With evaluator v10, which accepts a quote that starts with "Caller: " (D87), re-scoring the
saved answers gives gpt-5.4-mini (none) 38, gpt-5.4-mini (low) 39 and gpt-5.4 (none) 40 with no
forbidden outcome (`judge_compare_v5.json`). gpt-4.1 is unchanged at 41.

**On the 12 held-out runs** (`judge_compare_heldout_v1.json`), every setting matches the
label on 12 of 12. That doesn't separate them: only 16 judge questions came up, and no
outcome turned on one. gpt-5.4-mini at low and medium effort again called a scripted caller
correction a drift.

## The website

```bash
uv run uvicorn web.app:app --port 8000      # then open http://127.0.0.1:8000
```

- **Tests:** every test with its status, source, and results per agent version (history,
  "x of y passed", a flaky flag). Empty: "Load the example" adds the main test.
- **New test:** pick a saved run or paste a transcript, then Convert (about 30 s).
- **Review:** the source conversation (quoted lines highlighted) next to the fields with their
  labels; confirm, edit, pick the policy, approve variants, version history, a readiness list
  and "Mark ready".
- **Run:** pick agent versions, exact line or a variant, and repeats; watch the calls live.
  Each run links to its result page.
- **Result page** (`/runs/<id>`): the outcome and why, a reviewer verdict ("Agree" or "Override
  to …" with a one-line reason, kept beside the result, D85), every check with its evidence and who
  decided it, and the transcript and tool-call timeline with the turns the checks used
  highlighted and linked to their checks.
- **Compare** (`/compare`): two agent versions test by test, with Wilson 95% intervals,
  pass^k, "run N more", the comparability checklist, and what the comparison can't establish.
- **Quality** (`/quality`): "Is v2 better, and can I trust it?" **Health** (`/health`): "Is
  the testing machine working?" Every number opens the runs behind it (`/numbers/<key>`).

## What each file does

| File | In plain words |
|---|---|
| `talk.py` | Talk to the agent yourself. Reads `--version`, then starts LiveKit's console mode. |
| `simulate.py` | Run one simulation: fresh room, agent + digital human, stop rule, save, trigger check. |
| `agent.py` | The agent under test: its two tools, the prompt version, and console mode. |
| `digital_human.py` | The AI caller. Turns a test's persona, goal and facts into instructions; speaks the trigger line word for word; has an `end_call` tool. |
| `voice.py` | The voice pipeline both sides share (same models and turn-taking, different voice), and the hooks that save each side's events. |
| `convert.py` | Turns a saved run or pasted transcript into a draft test: code extracts exact facts, gpt-4.1 drafts the fuzzy fields with quotes, code checks the quotes, generates and checks trigger variants. |
| `review.py` | Reviewer actions (show, confirm, edit, approve variants, export). Each one saves a new test version. |
| `db.py`, `schema.sql` | SQLite storage for source conversations and versioned tests (append-only). |
| `parse_facts.py` | Reads dates, times, party sizes, names and phone numbers out of a sentence as values, and says when it isn't sure. |
| `scripts/reevaluate.py` | Re-evaluates every saved simulation run with the current trigger check and evaluator, from the records only (D3); older results are kept. |
| `evaluator.py` | The evaluator (v10, D59/D66/D71/D75/D78/D87): from the saved record, runs every check — run health, trigger, script and role (drift), read-back and clear yes for every create_booking, claims, booking matches, goal met, replacement vs addition — and gives one main outcome plus every problem, each with its evidence. `uv run python evaluator.py runs/<id>`. |
| `judge.py` | The AI judge (gpt-4.1, temperature 0, D67) for three narrow questions only: is this reply a clear yes; is a second booking a replacement or an addition; did the digital human drift from its role (D75)? Answers are cached per run, keyed by model (judge v2, D79), and their quotes are checked by code. It never gives the verdict. |
| `policy_check.py` | The earlier evaluator (v1-v4), kept so older results can be read and compared. |
| `history.py` | A test's results per agent version, with the flaky flag (D35). |
| `compare.py` | Compares two agent versions test by test (D68, D73): x of n with Wilson 95% intervals, pass^3, improved / worse only when intervals separate, "run N more", the comparability checklist, the inconclusive rate and the release verdict. Shown at `/compare`. |
| `dashboards.py` | The numbers behind the two dashboards (D70, D74): `/quality` ("Is v2 better, and can I trust it?") and `/health` ("Is the testing machine working?"). Every number keeps the runs behind it, so it can be clicked down to the evidence. |
| `scripts/judge_consistency.py` | Asks the AI judge every saved question again and saves how often it answers the same (`data/judge_consistency.json`), for the evaluator-health panel. |
| `run_engine.py` | The website's run engine: one `simulate.py` process per run, up to 3 at once (D47). |
| `example.py` | "Load the example": puts the main test into the database as a ready test. |
| `web/app.py`, `web/templates/`, `web/static/htmx.min.js` | The website: Tests, New test, Review, Run (D46-D48). `uv run uvicorn web.app:app --port 8000`. |
| `benchmark/` | Task 1 benchmark: source caller, source calls, labels, transcripts, answer key, `run_benchmark.py` (D43-D64). Task 2 benchmark: `task2_cases.json` (41 labelled cases), `task2_build.py` (makes the edited copies in `runs/t2_<case>/`), `task2_run.py` (scores them) (D76-D78). `results/`: every result, versioned. `evidence_runs.txt`: the run records committed so both benchmarks run from a clone (D80). |
| `trigger_check.py` | Checks from the saved record whether the test situation really happened (D20). `uv run python trigger_check.py runs/<id>` re-runs it. |
| `prompts/v1.md`, `prompts/v2.md` | The two agent versions (v1: vague confirm rule; v2: explicit read-back step). |
| `restaurant.py` | The fake restaurant: hours, party size, Thursday 9 PM always full, bookings file. No LiveKit code. |
| `recorder.py` | Saves each run's record (below). |
| `config.py` | Fixed settings: mock today, restaurant rules, models, voices, turn-taking, greeting. |
| `tests/no_confirm_before_booking.json` | The main simulation test (goal, facts, trigger, persona, expected behaviour, stop rule). |
| `tests/test_*.py` | Unit tests: `uv run pytest -q`. |
| `data/seed_bookings.json` | The bookings every run starts from. |
| `docs/benchmark_sources.md` | What the benchmark's source calls showed (D49-D51). |
| `docs/conversion_findings.md` | Before/after examples of conversion problems and their fixes (for the Task 1 benchmark). |
| `docs/benchmark_task1_results.md`, `docs/benchmark_task2_results.md` | The two benchmarks' design, results and limits. |
| `DECISIONS.md` / `CLAUDE.md` | Design decisions / working rules. |
| `docs/assumptions_to_review.md` | Every small choice made without asking, one line each, for Zahra to accept or change. |

## The saved record (`runs/<id>/`)

- `meta.json`: what was tested and how: agent version, prompt file and hash, test file and hash,
  both sides' models, voices and turn-taking, the digital human's instructions, stop rule,
  why it ended, and the trigger check status.
- `events.jsonl`: one line per event, in order, with `t` (seconds since start), `at` (clock
  time) and `side` (`agent` or `digital_human`):
  - `said`: text this side spoke (`interrupted` if it was cut off)
  - `stt_heard`: what this side's speech-to-text heard (final transcripts)
  - `heard_turn`: the turn text this side's LLM actually received
  - `tool_call`: logged the moment a tool is called, with the exact arguments and a `call_id`
  - `tool_result` / `tool_error`: the outcome, matched by `call_id`. `tool_error.kind` is
    `refused` (a restaurant rule), `crash` (a bug in our code) or `rejected_by_framework`
  - `session_end`
- `bookings.json`: this run's own copy of the bookings.
- `judge_v<N>.json`: the AI judge's cached answers for this run (D59, D79).
- Simulations also: `test.json` (the test as run), `trigger_check_v<N>.json` (D20, D28:
  versioned, never overwritten; older runs have `trigger_check.json` = check version 1) and
  `evaluation_v<N>.json` (the outcome, every check and its evidence, D53/D71; older runs also have `policy_check_v<N>.json`). Runs started from the
  website also have `process.log`. Runs of a database test are also linked in
  `data/sawt.db` (tables `runs` and `results`).

`runs/` is git-ignored. The runs the benchmarks and the example need are committed anyway
(listed in `benchmark/evidence_runs.txt`, D80).

Note: `said` is written when the speech finishes, so a turn's tool calls appear before the
`said` of that same turn.
