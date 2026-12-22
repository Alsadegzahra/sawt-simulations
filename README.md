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

## What each file does

| File | In plain words |
|---|---|
| `talk.py` | Talk to the agent yourself. Reads `--version`, then starts LiveKit's console mode. |
| `simulate.py` | Run one simulation: fresh room, agent + digital human, stop rule, save, trigger check. |
| `agent.py` | The agent under test: its two tools, the prompt version, and console mode. |
| `digital_human.py` | The AI caller. Turns a test's persona, goal and facts into instructions; speaks the trigger line word for word; has an `end_call` tool. |
| `voice.py` | The voice pipeline both sides share (same models and turn-taking, different voice), and the hooks that save each side's events. |
| `trigger_check.py` | Checks from the saved record whether the test situation really happened (D20). `uv run python trigger_check.py runs/<id>` re-runs it. |
| `prompts/v1.md`, `prompts/v2.md` | The two agent versions (v1: vague confirm rule; v2: explicit read-back step). |
| `restaurant.py` | The fake restaurant: hours, party size, Thursday 9 PM always full, bookings file. No LiveKit code. |
| `recorder.py` | Saves each run's record (below). |
| `config.py` | Fixed settings: mock today, restaurant rules, models, voices, turn-taking, greeting. |
| `tests/no_confirm_before_booking.json` | The main simulation test (goal, facts, trigger, persona, expected behaviour, stop rule). |
| `tests/test_*.py` | Unit tests: `uv run pytest -q`. |
| `data/seed_bookings.json` | The bookings every run starts from. |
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
- Simulations also: `test.json` (the test as run) and `trigger_check_v<N>.json` (D20, D28:
  versioned, never overwritten; older runs have `trigger_check.json` = check version 1).

Note: `said` is written when the speech finishes, so a turn's tool calls appear before the
`said` of that same turn.
