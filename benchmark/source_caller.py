"""The benchmark's source caller (D44): a simple AI caller driven by a plain-English brief.

It is deliberately NOT the test digital human: no structured fields, no scripted first line.
Its LLM speaks freely, like a real caller, so the conversations it produces look like real calls.
"""

from typing import Callable

from livekit.agents import Agent, RunContext, function_tool
from livekit.agents.llm import ChatContext, ChatMessage, StopResponse

from recorder import SideLog

SOURCE_CALLER_VOICE = "sage"  # different from the agent's and the digital human's voices


def instructions(brief: str) -> str:
    return f"""You are a caller phoning a restaurant. The other voice is the restaurant's
assistant; you are not the assistant.

{brief}

Speak like a real person on the phone: one or two short sentences, no lists or symbols.
When you're done, say a short goodbye and then call the end_call tool."""


class SourceCaller(Agent):
    def __init__(self, brief: str, log: SideLog, on_end_call: Callable[[str], None]):
        super().__init__(instructions=instructions(brief))
        self.log = log
        self.on_end_call = on_end_call
        self.call_ended = False
        self.logged_call_ids: set[str] = set()

    async def on_user_turn_completed(self, turn_ctx: ChatContext, new_message: ChatMessage) -> None:
        if self.call_ended:  # hung up: never reply again
            raise StopResponse()

    @function_tool()
    async def end_call(self, context: RunContext, reason: str) -> None:
        """End the phone call. Use it only after you have said goodbye.

        Args:
            reason: Short reason, e.g. "booked" or "couldn't book".
        """
        call = context.function_call
        self.logged_call_ids.add(call.call_id)
        self.log.log("tool_call", name="end_call", call_id=call.call_id, args={"reason": reason})
        self.call_ended = True
        await context.wait_for_playout()
        self.on_end_call(f"end_call: {reason}")
        raise StopResponse()
