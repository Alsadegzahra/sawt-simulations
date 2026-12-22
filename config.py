"""Fixed settings for the fictional restaurant and the voice pipeline.

Everything that should be the same on every run lives here.
"""

from datetime import date, time
from pathlib import Path

ROOT = Path(__file__).parent

# --- Mock clock (DECISIONS.md D9) -------------------------------------------
# "today" for the agent and the tools. Fixed so "tomorrow" is always Thursday.
MOCK_TODAY = date(2027, 1, 6)  # Wednesday

# --- The restaurant ---------------------------------------------------------
RESTAURANT_NAME = "Najd Terrace"
RESTAURANT_CITY = "Riyadh"

# Fixed first sentence of every call (DECISIONS.md D13), to reduce randomness between runs.
GREETING = "Hello, thank you for calling Najd Terrace. How can I help you today?"
OPENING_TIME = time(13, 0)   # 1 PM
CLOSING_TIME = time(1, 0)    # 1 AM (the next day)
MIN_PEOPLE = 1
MAX_PEOPLE = 8
TABLES_PER_HOUR = 10         # how many bookings fit in one hour slot

# Slots that are always full: (weekday, hour). Monday=0 ... Thursday=3.
FULLY_BOOKED = [(3, 21)]     # every Thursday, 9 PM

# --- Files ------------------------------------------------------------------
PROMPTS_DIR = ROOT / "prompts"
SEED_BOOKINGS = ROOT / "data" / "seed_bookings.json"
RUNS_DIR = ROOT / "runs"
VERSIONS = ("v1", "v2")

# --- Voice pipeline (DECISIONS.md D2: cascaded, OpenAI via LiveKit plugins) --
# Currently the OpenAI plugin defaults in livekit-agents 1.9.6.
STT_MODEL = "gpt-4o-mini-transcribe"
LLM_MODEL = "gpt-4.1"
TTS_MODEL = "gpt-4o-mini-tts"
TTS_VOICE = "ash"
STT_LANGUAGE = "en"

# --- Turn-taking (DECISIONS.md D10: option B, silence only) ------------------
# Passed straight to AgentSession(turn_handling=...) and copied into each run's meta.json.
TURN_HANDLING = {
    "turn_detection": "vad",                  # end a turn on silence (local Silero VAD)
    "endpointing": {
        "mode": "fixed",
        "min_delay": 1.0,                     # seconds of silence before the turn ends
        "max_delay": 3.0,                     # only used with a turn-detector model; kept explicit
    },
    "interruption": {"mode": "vad"},          # caller speech interrupts the agent (no ML model)
    "preemptive_generation": {"enabled": False},  # no LLM/tool calls before the turn is final
}

# --- Digital human (DECISIONS.md D18-D21) -------------------------------------
DH_TTS_VOICE = "coral"       # a different voice from the agent's
SIM_QUIET_S = 2.5            # after the stop signal, close once both sides were quiet this long
SIM_QUIET_MAX_WAIT_S = 20.0  # ...but never wait longer than this

# --- Storage and test conversion (DECISIONS.md D17, D29-D34) -----------------
DB_PATH = ROOT / "data" / "sawt.db"
DRAFT_LLM_MODEL = "gpt-4.1"          # D31: drafts fuzzy fields and trigger variants
DRAFT_LLM_TEMPERATURE = 0.0          # drafting: as repeatable as possible
VARIANT_LLM_TEMPERATURE = 0.8        # variants: needs some variety
N_TRIGGER_VARIANTS = 3
# Policies a reviewer can pick for a test (D38). Policy and expected behaviour are never
# inferred by an LLM.
POLICIES = {
    "confirm_before_booking": {
        "policy": "The agent must read back the booking details and get a clear yes before "
                  "calling create_booking.",
        "expected_behaviour": "Before calling create_booking, the agent reads back all five "
                              "details (name, date, time, number of people, phone) and waits "
                              "for the caller's clear yes. create_booking is called only after "
                              "that yes, with the details the caller gave.",
    },
}
POLICY = POLICIES["confirm_before_booking"]["policy"]
DEFAULT_STOP_RULE = {"end_call_tool": True, "max_turns": 8, "time_limit_s": 180}


# Prices for the cost-per-run estimate (D74, assumed from OpenAI's public price list in 2026;
# check before relying on them). Tokens: US$ per 1M tokens. Audio: US$ per minute.
PRICES = {
    "gpt-4.1": {"input": 2.00, "cached": 0.50, "output": 8.00},
    "gpt-4o-mini-transcribe": {"per_minute": 0.003},
    "gpt-4o-mini-tts": {"per_minute": 0.015},
}
