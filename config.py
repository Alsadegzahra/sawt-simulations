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
