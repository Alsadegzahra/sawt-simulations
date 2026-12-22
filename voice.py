"""The voice pipeline shared by both sides (agent under test and digital human).

Both use the same cascaded OpenAI setup and turn-taking (DECISIONS.md D2, D10, D12); only the
TTS voice differs. attach_recorder() hooks a session's events into the run record.
"""

import copy

from livekit.agents import AgentSession, vad
from livekit.agents.llm import ChatMessage
from livekit.plugins import openai

import config
from recorder import SideLog


def make_session(vad_model: vad.VAD, tts_voice: str) -> AgentSession:
    return AgentSession(
        stt=openai.STT(model=config.STT_MODEL, language=config.STT_LANGUAGE),
        llm=openai.LLM(model=config.LLM_MODEL),
        tts=openai.TTS(model=config.TTS_MODEL, voice=tts_voice),
        vad=vad_model,
        turn_handling=config.TURN_HANDLING,
    )


def voice_settings(tts_voice: str) -> dict:
    """What gets saved in meta.json for one side."""
    return {
        "stt": config.STT_MODEL,
        "stt_language": config.STT_LANGUAGE,
        "llm": config.LLM_MODEL,
        "tts": config.TTS_MODEL,
        "tts_voice": tts_voice,
        "vad": "silero",
        "turn_handling": copy.deepcopy(config.TURN_HANDLING),
    }


def _timing(item: ChatMessage) -> dict:
    """LiveKit's per-turn timing (ChatMessage.metrics), or nothing if it isn't there."""
    try:
        m = {k: v for k, v in dict(item.metrics or {}).items() if isinstance(v, (int, float))}
    except Exception:
        return {}
    return {"metrics": m} if m else {}


def attach_recorder(session: AgentSession, log: SideLog, logged_call_ids: set[str]) -> None:
    """Log what this side's STT heard, what its LLM received, what it said, and tool calls.

    `logged_call_ids` holds tool calls the side's own tool code already logged; any other call
    (e.g. rejected by LiveKit before our code ran) is logged here so none goes missing.
    """

    @session.on("user_input_transcribed")
    def _on_transcribed(ev) -> None:
        if ev.is_final:  # DECISIONS.md D14
            log.log("stt_heard", text=ev.transcript)

    @session.on("conversation_item_added")
    def _on_item(ev) -> None:
        item = ev.item
        if not isinstance(item, ChatMessage):
            return
        timing = _timing(item)  # per-turn timing for the latency dashboards (D74)
        if item.role == "user":
            log.log("heard_turn", text=item.text_content, **timing)
        elif item.role == "assistant":
            log.log("said", text=item.text_content, interrupted=item.interrupted, **timing)

    @session.on("function_tools_executed")
    def _on_tools_executed(ev) -> None:
        for call, output in zip(ev.function_calls, ev.function_call_outputs):
            if call.call_id in logged_call_ids:
                continue
            logged_call_ids.add(call.call_id)
            log.log("tool_call", name=call.name, call_id=call.call_id,
                    args=call.arguments, source="framework")
            if output is None:
                continue
            if output.is_error:
                log.log("tool_error", name=call.name, call_id=call.call_id,
                        kind="rejected_by_framework", error=output.output)
            else:
                log.log("tool_result", name=call.name, call_id=call.call_id,
                        result=output.output, source="framework")

    @session.on("close")
    def _on_close(ev) -> None:
        try:  # model usage for the cost-per-run estimate (D74); never break the run for it
            log.log("usage", usage=[u.model_dump() if hasattr(u, "model_dump") else vars(u)
                                    for u in session.usage.model_usage])
        except Exception as e:
            log.log("usage", usage=[], error=f"{type(e).__name__}: {e}")
        log.log("session_end", reason=getattr(ev.reason, "value", str(ev.reason)))
