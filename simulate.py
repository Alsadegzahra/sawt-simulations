"""Run one simulation: the digital human calls the agent under test in a fresh LiveKit room.

    uv run python simulate.py --test tests/no_confirm_before_booking.json --agent v1
    uv run python simulate.py --test tests/no_confirm_before_booking.json --agent v1 --listen
      (--listen: prints a listener token and waits until you join the room, e.g. on
       meet.livekit.io, before the call starts, so you can hear both voices; D88)
    uv run python simulate.py --test tests/x.json --agent v2 --mode variant --variant var2

Steps (DECISIONS.md D18-D21):
  1. Create a run folder and a fresh LiveKit room.
  2. Connect two participants from this one process: the agent under test and the digital
     human. Each listens only to the other.
  3. The agent says its fixed greeting once the digital human is listening; the digital human
     answers with the test's trigger line, then improvises toward its goal.
  4. Stop on the first of: digital human calls end_call, max turns, time limit.
  5. Close both sessions, delete the room, save meta.json, run the trigger check and the
     policy check, which gives the D20 outcome.
"""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import time
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from livekit import api, rtc
from livekit.agents.voice.room_io import RoomOptions
from livekit.plugins import silero

import config
import evaluator
import trigger_check
import voice
from agent import BookingAgent, agent_settings
from digital_human import group_phones, DigitalHuman, build_instructions
from recorder import RunRecorder

AGENT_ID = "agent-under-test"
DH_ID = "digital-human"


LISTENER_ID = "listener"
LISTEN_WAIT_S = 60  # --listen: how long to wait for the listener before starting anyway


def listener_token(room: str) -> str:
    """A token to hear the call: it can join and subscribe, but not publish (so a stray mic
    can't reach either side)."""
    return (
        api.AccessToken(os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
        .with_identity(LISTENER_ID)
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=False,
                                     can_publish_data=False, can_subscribe=True))
        .to_jwt()
    )


async def wait_for_listener(room: rtc.Room, timeout: float = LISTEN_WAIT_S) -> float | None:
    """Seconds until a participant named "listener" is in `room`, or None after `timeout`."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if LISTENER_ID in room.remote_participants:
            return round(time.monotonic() - start, 1)
        await asyncio.sleep(0.25)
    return None


def token(identity: str, room: str) -> str:
    return (
        api.AccessToken(os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
        .with_identity(identity)
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .to_jwt()
    )


async def wait_until_subscribed(room: rtc.Room, identity: str, timeout: float = 15.0) -> bool:
    """True once `room` receives audio from participant `identity`."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        p = room.remote_participants.get(identity)
        if p and any(
            pub.subscribed and pub.kind == rtc.TrackKind.KIND_AUDIO
            for pub in p.track_publications.values()
        ):
            return True
        await asyncio.sleep(0.1)
    return False


async def wait_until_quiet(agent_session, dh_session) -> bool:
    """After the stop signal, wait until nobody is speaking and the agent isn't preparing a
    reply, continuously for SIM_QUIET_S, so the last line isn't cut off. Gives up after
    SIM_QUIET_MAX_WAIT_S (returns False) so a run can never hang here."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + config.SIM_QUIET_MAX_WAIT_S
    quiet_since = None
    while loop.time() < deadline:
        busy = (
            agent_session.agent_state in ("thinking", "speaking")
            or dh_session.agent_state in ("thinking", "speaking")
            or agent_session.user_state == "speaking"
            or dh_session.user_state == "speaking"
        )
        now = loop.time()
        if busy:
            quiet_since = None
        elif quiet_since is None:
            quiet_since = now
        elif now - quiet_since >= config.SIM_QUIET_S:
            return True
        await asyncio.sleep(0.1)
    return False


def choose_first_line(test: dict, mode: str, variant_id: str | None) -> tuple[str, str | None]:
    """The digital human's first line: the exact trigger, or a saved approved variant (D34).
    Variants are never generated here, so every agent version faces the same callers."""
    if mode == "exact":
        if variant_id:
            raise SystemExit("--variant only makes sense with --mode variant")
        return test["trigger"]["first_line"], None
    variants = {v["id"]: v["text"] for v in test.get("trigger_variants", [])}
    if not variants:
        raise SystemExit("this test has no approved trigger variants")
    if variant_id not in variants:
        raise SystemExit(f"--variant must be one of {sorted(variants)}")
    return variants[variant_id], variant_id


TRIGGER_PAUSE_S = 1.0  # D56: pause between the end of the greeting and the trigger


async def run_call(recorder: RunRecorder, version: str, make_caller, caller_side: str,
                   caller_voice: str, stop_rule: dict, listen: bool = False) -> str:
    """One call in a fresh LiveKit room: the agent under test and a caller agent, both connected
    from this process (D21). `make_caller(log, stop)` builds the caller (the test's digital human,
    or the benchmark's source caller); it must call `stop(reason)` when it hangs up and expose
    `logged_call_ids`. Returns why the call ended; the record is saved through `recorder`."""
    load_dotenv(config.ROOT / ".env")
    url = os.environ["LIVEKIT_URL"]
    room_name = f"sim-{recorder.run_id}"
    recorder.update_meta(room=room_name)
    print(f"[sawt] run {recorder.run_id}\n[sawt] room {room_name}")

    loop = asyncio.get_running_loop()
    stopped: asyncio.Future[str] = loop.create_future()

    def stop(reason: str) -> None:
        if not stopped.done():
            stopped.set_result(reason)

    lkapi = api.LiveKitAPI(url, os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
    agent_room, caller_room = rtc.Room(), rtc.Room()
    sessions = []
    reason = "error"
    try:
        await lkapi.room.create_room(api.CreateRoomRequest(name=room_name, empty_timeout=60))
        await agent_room.connect(url, token(AGENT_ID, room_name))
        await caller_room.connect(url, token(DH_ID, room_name))
        if listen:  # D88: let a person join to hear the call, before anyone speaks
            print(f"[sawt] listen: open https://meet.livekit.io -> Custom, then paste\n"
                  f"[sawt]   LiveKit URL: {url}\n[sawt]   Token: {listener_token(room_name)}\n"
                  f"[sawt] waiting up to {LISTEN_WAIT_S} s for \"{LISTENER_ID}\" to join "
                  "(join with mic and camera off)...", flush=True)
            waited = await wait_for_listener(agent_room)
            print(f"[sawt] listener joined after {waited} s; starting the call" if waited is not None
                  else f"[sawt] no listener after {LISTEN_WAIT_S} s; starting the call anyway",
                  flush=True)
            recorder.update_meta(listen=True, listener_joined_after_s=waited)

        vad_model = silero.VAD.load()
        agent_log, caller_log = recorder.side("agent"), recorder.side(caller_side)

        # Caller first, so it is listening before the agent greets.
        dh = make_caller(caller_log, stop)
        caller_session = voice.make_session(vad_model, caller_voice)
        voice.attach_recorder(caller_session, caller_log, dh.logged_call_ids)

        agent = BookingAgent(version, agent_log, recorder.bookings_file, greet_on_enter=False)
        agent_session = voice.make_session(vad_model, config.TTS_VOICE)
        voice.attach_recorder(agent_session, agent_log, agent.logged_call_ids)
        sessions = [agent_session, caller_session]

        caller_turns = 0

        def on_item(side: str):
            def handler(ev) -> None:
                nonlocal caller_turns
                if getattr(ev.item, "role", None) != "assistant":
                    return
                print(f"  {side:>13}: {ev.item.text_content}")
                if side == caller_side:
                    caller_turns += 1
                    if caller_turns >= stop_rule["max_turns"]:
                        stop("max_turns")
            return handler

        agent_session.on("conversation_item_added", on_item("agent"))
        caller_session.on("conversation_item_added", on_item(caller_side))
        for side, s in (("agent", agent_session), (caller_side, caller_session)):
            s.on("close", lambda ev, side=side: stop(
                f"{side} session closed: {getattr(ev.reason, 'value', ev.reason)}"
                + (f" ({ev.error})" if ev.error else "")))

        opts = dict(close_on_disconnect=False)
        await caller_session.start(agent=dh, room=caller_room, record=False,
                               room_options=RoomOptions(participant_identity=AGENT_ID, **opts))
        await agent_session.start(agent=agent, room=agent_room, record=False,
                                  room_options=RoomOptions(participant_identity=DH_ID, **opts))

        caller_listening = await wait_until_subscribed(caller_room, AGENT_ID)
        recorder.update_meta(caller_listening_before_greeting=caller_listening)
        greeting = agent_session.say(config.GREETING)
        if hasattr(dh, "say_trigger"):  # the digital human speaks only after the whole greeting
            await greeting.wait_for_playout()
            await asyncio.sleep(TRIGGER_PAUSE_S)  # let the last words reach the caller
            asyncio.create_task(dh.say_trigger())

        try:
            reason = await asyncio.wait_for(stopped, timeout=stop_rule["time_limit_s"])
        except TimeoutError:
            reason = "time_limit"
        if "session closed" not in reason:
            quiet = await wait_until_quiet(agent_session, caller_session)
            recorder.update_meta(ended_quietly=quiet)
        if hasattr(dh, "trigger_interrupted"):
            recorder.update_meta(trigger_interrupted=dh.trigger_interrupted)
    except Exception as e:
        reason = f"error: {type(e).__name__}: {e}"
        raise
    finally:
        for s in sessions:
            try:
                await s.aclose()
            except Exception:
                pass
        for r in (agent_room, caller_room):
            await r.disconnect()
        try:
            await lkapi.room.delete_room(api.DeleteRoomRequest(room=room_name))
        except Exception:
            pass
        await lkapi.aclose()
        recorder.finish(reason)
    return reason


def record_in_db(run_dir: Path, verdict: dict) -> None:
    """Append the run (test version, agent version, mode/variant, settings) and its result."""
    import db
    meta = json.loads((run_dir / "meta.json").read_text())
    conn = db.connect()
    if not db.has_run(conn, meta["run_id"]):
        db.add_run(conn, meta)
    db.add_result(conn, meta["run_id"], verdict)
    print(f"[sawt] recorded in {config.DB_PATH.name}: run + result ({verdict['evaluator']})")


async def simulate(test_path: Path, version: str, mode: str = "exact",
                   variant_id: str | None = None, evaluate: bool = True,
                   listen: bool = False) -> Path:
    test = json.loads(test_path.read_text())
    stop_rule = test["stop_rule"]
    first_line, variant_id = choose_first_line(test, mode, variant_id)
    first_line = group_phones(first_line)  # D55: the caller says phone numbers in groups
    starting = test.get("starting_data")
    if starting:  # the test's own mock date (D34); one simulation per process
        config.MOCK_TODAY = date.fromisoformat(starting["mock_today"])

    recorder = RunRecorder(f"{test['id']}_{version}", {
        "mode": "simulation",
        # repo-relative when inside the repo, so no local home path is saved (D80)
        "test_file": (str(Path(test_path).resolve().relative_to(config.ROOT))
                      if Path(test_path).resolve().is_relative_to(config.ROOT) else str(test_path)),
        "test_id": test["id"],
        "test_version": test["version"],
        "test_sha256": hashlib.sha256(test_path.read_bytes()).hexdigest(),
        "db_test_id": test.get("db_test_id"),
        "test_status": test.get("status"),
        "trigger_mode": mode,
        "trigger_variant_id": variant_id,
        "trigger_text": first_line,
        "agent": agent_settings(version),
        "digital_human": {
            "first_line": first_line,
            "instructions": build_instructions(test, first_line),
            "phone_numbers_in_groups": True,  # D55
            **voice.voice_settings(config.DH_TTS_VOICE),
        },
        "stop_rule": stop_rule,
        "starting_data_from": "test" if starting else "project config",
    }, seed_bookings=starting["seed_bookings"] if starting else None)
    shutil.copy(test_path, recorder.dir / "test.json")

    reason = await run_call(
        recorder, version,
        make_caller=lambda log, stop: DigitalHuman(test, log, on_end_call=stop, first_line=first_line),
        caller_side="digital_human", caller_voice=config.DH_TTS_VOICE, stop_rule=stop_rule,
        listen=listen)

    if not evaluate:  # held-out runs (D81): saved only; scored after the human labels them
        recorder.update_meta(evaluation_deferred=True)
        print(f"[sawt] ended: {reason}\n[sawt] not evaluated (--no-evaluate)\n"
              f"[sawt] saved to {recorder.dir}")
        return recorder.dir
    result = trigger_check.check_and_save(recorder.dir)
    recorder.update_meta(trigger_happened=result["trigger_happened"],
                         stt_mismatches=len(result["stt_mismatches"]))
    verdict = evaluator.check_and_save(recorder.dir)
    recorder.update_meta(outcome=verdict["outcome"], evaluator=verdict["evaluator"])
    if test.get("db_test_id"):  # a test from the database: link run and result there (D53)
        record_in_db(recorder.dir, verdict)
    print(f"[sawt] ended: {reason}")
    print(f"[sawt] trigger happened: {result['trigger_happened']}" +
          (f" - {'; '.join(result['reasons'])}" if result["reasons"] else ""))
    print(f"[sawt] outcome (D66): {verdict['outcome']} - {verdict['why']}")
    for f in verdict["flags"]:
        print(f"[sawt] flag: {f}")
    print(f"[sawt] saved to {recorder.dir}")
    return recorder.dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one voice simulation.")
    parser.add_argument("--test", required=True, type=Path)
    parser.add_argument("--agent", required=True, choices=config.VERSIONS)
    parser.add_argument("--mode", choices=["exact", "variant"], default="exact",
                        help="exact trigger line, or a saved approved variant (D34)")
    parser.add_argument("--variant", help="variant id, e.g. var1 (with --mode variant)")
    parser.add_argument("--no-evaluate", action="store_true",
                        help="save the run only: no trigger check, evaluation or database "
                             "result (held-out runs, labelled by a human first, D81)")
    parser.add_argument("--listen", action="store_true",
                        help="print a listener token and wait (up to 60 s) for a participant "
                             "named 'listener' to join before the call starts (D88)")
    args = parser.parse_args()
    asyncio.run(simulate(args.test, args.agent, args.mode, args.variant,
                         evaluate=not args.no_evaluate, listen=args.listen))


if __name__ == "__main__":
    main()
