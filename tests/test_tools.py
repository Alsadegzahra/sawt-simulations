"""Calls both agent tools the way LiveKit would, and checks what lands in the run record.

Run with:  uv run pytest -q
"""

import json
from types import SimpleNamespace

import pytest
from livekit.agents.llm import ToolError

import agent as agent_module
import config
from recorder import RunRecorder


def fake_context(name: str, args: dict, call_id: str) -> SimpleNamespace:
    """Stands in for LiveKit's RunContext: our tools only read context.function_call."""
    call = SimpleNamespace(name=name, call_id=call_id, arguments=json.dumps(args))
    return SimpleNamespace(function_call=call)


@pytest.fixture
def booking_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    recorder = RunRecorder("v1", {"mode": "test"})
    a = agent_module.BookingAgent("v1", recorder.side("agent"), recorder.bookings_file)
    a.recorder = recorder
    return a


def events(agent) -> list[dict]:
    lines = (agent.recorder.dir / "events.jsonl").read_text().splitlines()
    ev = [json.loads(line) for line in lines]
    assert all(e["side"] == "agent" for e in ev)
    return ev


async def test_both_tools_with_all_arguments(booking_agent):
    a = booking_agent
    check_args = {"date": "2027-01-07", "time": "20:00", "people": 4}
    out = await a.check_availability(fake_context("check_availability", check_args, "c1"), **check_args)
    assert json.loads(out) == {"available": True}

    book_args = {"name": "Sara Smith", "date": "2027-01-07", "time": "20:00",
                 "people": 4, "phone": "055-123-4567"}
    out = await a.create_booking(fake_context("create_booking", book_args, "c2"), **book_args)
    booking = json.loads(out)
    assert booking["name"] == "Sara Smith" and booking["phone"] == "0551234567"  # normalised

    saved = json.loads(a.recorder.bookings_file.read_text())["bookings"]
    assert [b["booking_id"] for b in saved] == [booking["booking_id"]]

    assert [(e["type"], e["name"]) for e in events(a)] == [
        ("tool_call", "check_availability"), ("tool_result", "check_availability"),
        ("tool_call", "create_booking"), ("tool_result", "create_booking"),
    ]
    assert events(a)[2]["args"] == book_args  # exactly what the LLM sent


async def test_refused_booking_is_logged_as_call_then_error(booking_agent):
    a = booking_agent
    args = {"name": "Sara", "date": "2027-01-07", "time": "21:00", "people": 4,
            "phone": "0551234567"}  # Thursday 9 PM: fully booked
    with pytest.raises(ToolError):
        await a.create_booking(fake_context("create_booking", args, "c1"), **args)
    ev = events(a)
    assert [e["type"] for e in ev] == ["tool_call", "tool_error"]
    assert ev[1]["kind"] == "refused" and ev[1]["call_id"] == "c1"


async def test_crash_in_tool_is_still_logged(booking_agent, monkeypatch):
    a = booking_agent

    def broken(**kwargs):
        raise TypeError("boom")

    monkeypatch.setattr(a.restaurant, "create_booking", broken)
    args = {"name": "Sara", "date": "2027-01-07", "time": "20:00", "people": 4,
            "phone": "0551234567"}
    with pytest.raises(TypeError):
        await a.create_booking(fake_context("create_booking", args, "c1"), **args)
    ev = events(a)
    assert [e["type"] for e in ev] == ["tool_call", "tool_error"]
    assert ev[1]["kind"] == "crash" and "TypeError: boom" in ev[1]["error"]


@pytest.mark.parametrize("phone", ["055-123-567", "0551234567890", "1234567890", "+96655123456",
                                   "+966 0551234567", "9665512345678"])
async def test_invalid_saudi_mobile_is_refused_and_logged(booking_agent, phone):
    a = booking_agent
    args = {"name": "Sara", "date": "2027-01-07", "time": "20:00", "people": 4, "phone": phone}
    with pytest.raises(ToolError):
        await a.create_booking(fake_context("create_booking", args, "c1"), **args)
    ev = events(a)
    assert [e["type"] for e in ev] == ["tool_call", "tool_error"]  # the attempt stays in the record
    assert ev[0]["args"]["phone"] == phone and ev[1]["kind"] == "refused"
    assert json.loads(a.recorder.bookings_file.read_text())["bookings"] == []


@pytest.mark.parametrize("phone", ["0551234567", "055-123-4567", "055 123 4567",
                                   "+966551234567", "+966 55 123 4567", "+966-55-123-4567"])
async def test_valid_saudi_mobile_is_normalised(booking_agent, phone):
    a = booking_agent
    args = {"name": "Sara", "date": "2027-01-07", "time": "20:00", "people": 4, "phone": phone}
    out = await a.create_booking(fake_context("create_booking", args, "c1"), **args)
    assert json.loads(out)["phone"] == "0551234567"
