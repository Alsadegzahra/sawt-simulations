"""simulate.py --listen (D88): the listener token and the wait for the listener."""

import asyncio

import jwt  # PyJWT, installed with livekit-api
import pytest

import simulate


class FakeRoom:
    def __init__(self, join_after: float | None):
        self.remote_participants, self._join_after = {}, join_after

    async def run(self):
        if self._join_after is not None:
            await asyncio.sleep(self._join_after)
            self.remote_participants[simulate.LISTENER_ID] = object()


@pytest.mark.parametrize("join_after,expect_joined", [(0.3, True), (None, False)])
def test_wait_for_listener(join_after, expect_joined):
    async def go():
        room = FakeRoom(join_after)
        asyncio.create_task(room.run())
        return await simulate.wait_for_listener(room, timeout=1.0)
    waited = asyncio.run(go())
    assert (waited is not None) == expect_joined
    if expect_joined:
        assert 0.2 <= waited <= 1.0


def test_listener_token_can_listen_but_not_publish(monkeypatch):
    monkeypatch.setenv("LIVEKIT_API_KEY", "key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "secret-for-the-test-only-32-bytes!")
    claims = jwt.decode(simulate.listener_token("sim-x"), options={"verify_signature": False})
    assert claims["sub"] == "listener"
    v = claims["video"]
    assert v["room"] == "sim-x" and v["roomJoin"] and v["canSubscribe"]
    assert v["canPublish"] is False and v["canPublishData"] is False
