# sawt-simulations

Voice-agent simulations for a restaurant table-booking agent (LiveKit Agents, Python).
Policy under test: the agent must read back the booking details and get a "yes" before it
calls `create_booking`.

## Setup

```bash
uv sync                      # installs Python 3.12 deps into .venv
cp .env.example .env         # then put your OPENAI_API_KEY in .env
```

Console mode only needs `OPENAI_API_KEY`. The LiveKit keys will be needed later, when agents
talk to each other through a LiveKit room.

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
  Each run links to its evidence page (transcript, tool calls, outcome).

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
| `policy_check.py` | The basic evaluator: from the saved record, did the agent book without a read-back and a yes? Gives one of the 4 outcomes with the evidence (D20, D53). `uv run python policy_check.py runs/<id>`. |
| `history.py` | A test's results per agent version, with the flaky flag (D35). |
| `run_engine.py` | The website's run engine: one `simulate.py` process per run, up to 3 at once (D47). |
| `example.py` | "Load the example": puts the main test into the database as a ready test. |
| `web/app.py`, `web/templates/`, `static/htmx.min.js` | The website: Tests, New test, Review, Run (D46-D48). `uv run uvicorn web.app:app --port 8000`. |
| `benchmark/` | Task 1 benchmark: source caller, source calls, labels, transcripts, answer-key template (D43-D51). |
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
| `DECISIONS.md` / `CLAUDE.md` | Design decisions / working rules. |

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
- Simulations also: `test.json` (the test as run), `trigger_check_v<N>.json` (D20, D28:
  versioned, never overwritten; older runs have `trigger_check.json` = check version 1) and
  `policy_check_v<N>.json` (the outcome and its evidence, D53). Runs started from the
  website also have `process.log`. Runs of a database test are also linked in
  `data/sawt.db` (tables `runs` and `results`).

Note: `said` is written when the speech finishes, so a turn's tool calls appear before the
`said` of that same turn.
