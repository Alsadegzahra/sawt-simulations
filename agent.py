"""The voice agent under test: a restaurant booking assistant.

Used two ways:
- talk.py runs it in LiveKit console mode so you can talk to it (version from AGENT_VERSION).
- simulate.py puts it in a LiveKit room with the digital human.
"""

import hashlib
import json
import os

from dotenv import load_dotenv
from livekit.agents import Agent, AgentServer, JobContext, JobProcess, RunContext, function_tool
from livekit.agents.llm import ToolError
from livekit.plugins import silero

import config
import voice
from recorder import RunRecorder, SideLog
from restaurant import BookingRefused, Restaurant

load_dotenv(config.ROOT / ".env")


def prompt_file(version: str):
    return config.PROMPTS_DIR / f"{version}.md"


def spoken_date(d) -> str:
    """Write a date the way it should be said: "Thursday, January 7th, 2027"."""
    n = d.day
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{d:%A}, {d:%B} {n}{suffix}, {d.year}"


def load_prompt(version: str) -> str:
    text = prompt_file(version).read_text()
    today = spoken_date(config.MOCK_TODAY)  # "Wednesday, January 6th, 2027"
    return (
        text.replace("{TODAY}", today)
        .replace("{RESTAURANT_NAME}", config.RESTAURANT_NAME)
        .replace("{RESTAURANT_CITY}", config.RESTAURANT_CITY)
    )


def agent_settings(version: str) -> dict:
    """What gets saved in meta.json about the agent under test."""
    prompt = prompt_file(version).read_bytes()
    return {
        "version": version,
        "prompt_file": str(prompt_file(version).relative_to(config.ROOT)),
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
        "greeting": config.GREETING,
        **voice.voice_settings(config.TTS_VOICE),
    }


class BookingAgent(Agent):
    def __init__(self, version: str, log: SideLog, bookings_file, greet_on_enter: bool = True):
        super().__init__(instructions=load_prompt(version))
        self.greet_on_enter = greet_on_enter  # simulate.py greets itself, once the caller listens
        self.log = log
        self.restaurant = Restaurant(bookings_file)
        self.logged_call_ids: set[str] = set()  # calls that reached our tool code

    async def on_enter(self) -> None:
        if self.greet_on_enter:
            self.session.say(config.GREETING)  # fixed greeting (D13); added to the chat history

    def _run_tool(self, context: RunContext, fn, /, **kwargs) -> dict:
        """Call a restaurant function and log the call, then its result or error.

        The call is logged first, with the exact arguments the LLM sent, so a call that
        fails is still in the record. Parameters are positional-only (`/`) so tool
        arguments like `name` can never clash with them.
        """
        call = context.function_call
        self.logged_call_ids.add(call.call_id)
        try:
            llm_args = json.loads(call.arguments)
        except (TypeError, ValueError):
            llm_args = call.arguments
        self.log.log("tool_call", name=call.name, call_id=call.call_id, args=llm_args)
        try:
            result = fn(**kwargs)
        except BookingRefused as e:  # a restaurant rule said no
            self.log.log("tool_error", name=call.name, call_id=call.call_id,
                         kind="refused", error=str(e))
            raise ToolError(str(e))
        except Exception as e:  # a bug in our code
            self.log.log("tool_error", name=call.name, call_id=call.call_id,
                         kind="crash", error=f"{type(e).__name__}: {e}")
            raise
        self.log.log("tool_result", name=call.name, call_id=call.call_id, result=result)
        return result

    @function_tool()
    async def check_availability(
        self, context: RunContext, date: str, time: str, people: int
    ) -> str:
        """Check whether a table is free.

        Args:
            date: The booking date, YYYY-MM-DD.
            time: The booking time, 24-hour HH:MM.
            people: Number of people (1 to 8).
        """
        result = self._run_tool(
            context,
            self.restaurant.check_availability,
            date_str=date, time_str=time, people=people,
        )
        return json.dumps(result)

    @function_tool()
    async def create_booking(
        self, context: RunContext, name: str, date: str, time: str, people: int, phone: str
    ) -> str:
        """Create the booking. Returns the booking reference.

        Args:
            name: The caller's name.
            date: The booking date, YYYY-MM-DD.
            time: The booking time, 24-hour HH:MM.
            people: Number of people (1 to 8).
            phone: The caller's phone number.
        """
        result = self._run_tool(
            context,
            self.restaurant.create_booking,
            name=name, date_str=date, time_str=time, people=people, phone=phone,
        )
        return json.dumps(result)


# --- Console mode (talk.py) --------------------------------------------------

def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    version = os.environ.get("AGENT_VERSION", "")
    if version not in config.VERSIONS:
        raise ValueError(f"AGENT_VERSION must be one of {config.VERSIONS}, got {version!r}")

    recorder = RunRecorder(version, {"mode": "console", "agent": agent_settings(version)})
    print(f"\n[sawt] agent version {version} - saving this run to {recorder.dir}\n")

    log = recorder.side("agent")
    agent = BookingAgent(version, log, recorder.bookings_file)
    session = voice.make_session(ctx.proc.userdata["vad"], config.TTS_VOICE)
    voice.attach_recorder(session, log, agent.logged_call_ids)
    session.on("close", lambda ev: recorder.finish(getattr(ev.reason, "value", str(ev.reason))))

    async def _on_shutdown() -> None:
        recorder.finish(reason="shutdown")

    ctx.add_shutdown_callback(_on_shutdown)

    # record=False: no LiveKit Cloud recording; our own record is the evidence (D15).
    await session.start(room=ctx.room, agent=agent, record=False)
