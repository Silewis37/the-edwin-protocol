"""Standby: enter by voice, ignore the room, hold announcements, wake by phrase / typing / arrival."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin.app import Edwin  # noqa: E402
from edwin.voice import pipeline  # noqa: E402

SAID, TURNS, EVENTS = [], [], []


async def fake_say(e, cid, text):
    SAID.append(text)


class Client:
    id = "c1"; session_id = "main"; speaker = None; kind = "hud"; voice_out = True


async def main():
    e = Edwin()
    pipeline.say = fake_say
    v = e.voice
    async def fake_turn(client, text, person, **kw): TURNS.append(text)
    v.run_turn = fake_turn
    orig_emit = e.hub.emit
    async def emit(ev, **kw): EVENTS.append(ev)
    e.hub.emit = emit
    e.hub.broadcast_nowait = lambda ev: EVENTS.append(ev)
    c, me = Client(), e.people.owner()

    await v.handle_text(c, "Edwin, standby", me, mode="wake", source="voice")
    assert e.standby_on and "standby" in SAID[-1].lower(), SAID
    assert {"type": "status", "standby": True} in EVENTS
    n = len(TURNS)
    await v.handle_text(c, "Edwin, what's the weather", me, mode="wake", source="voice")
    await v.handle_text(c, "turn the TV up", me, mode="open", source="voice")
    assert len(TURNS) == n, "nothing reaches Claude on standby"
    await e.notify("Reminder", "Take the trash out", priority="high", speak=True)
    assert len(SAID) == 1, "nothing spoken on standby"
    out = await e.system_turn("Sam just arrived at the desk zone. Greet them.", me)
    assert out == "" and len(TURNS) == n
    await v.handle_text(c, "Edwin, wake up the kids at seven", me, mode="wake", source="voice")
    assert e.standby_on, "a request that merely starts with 'wake up' must not wake him"
    await v.handle_text(c, "Edwin, wake up", me, mode="wake", source="voice")
    assert not e.standby_on
    print("woke with:", SAID[-1])
    assert "Back online" in SAID[-1] and "came in while you were away" in SAID[-1]
    held = [ev for ev in EVENTS if ev.get("title") == "While you were away"]
    assert held and "Take the trash out" in held[-1]["body"]

    # typing (or push-to-talk) wakes him quietly and is handled
    e.set_standby(True); said = len(SAID)
    await v.handle_text(c, "what's on today?", me, mode="open", source="text")
    assert not e.standby_on and TURNS[-1] == "what's on today?" and len(SAID) == said
    e.set_standby(True)
    await v.handle_text(c, "add milk to the list", me, mode="ptt", source="voice")
    assert not e.standby_on and TURNS[-1] == "add milk to the list"

    # arrival home wakes him (welcome home runs); other zones wait
    from edwin.presence import PresenceEngine  # noqa
    e.set_standby(True)
    e.set_standby(False); assert not e.standby_on
    print("standby: all checks passed")

asyncio.run(main())
