"""Calling an agent by name ("Forge, run the tests") opens a chat for that agent (settings.agent_new_chat:
new | reuse | off), the HUD is told to follow it, and "Edwin, …" goes back to the chat that was open before."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402


def events(c) -> list[dict]:
    out = []
    while not c.send_queue.empty():
        out.append(json.loads(c.send_queue.get_nowait()))
    return out


def opened(c) -> list[dict]:
    return [ev for ev in events(c) if ev["type"] == "thread_opened"]


def tagged(e, agent: str) -> list[str]:
    return [s["id"] for s in e.sessions.list() if s["meta"].get("agent") == agent]


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    M, V = e.modes, e.voice
    ran = []                                   # (session the turn ran in, text)

    async def respond(sid, text, person, **kw):
        ran.append((sid, text))
        e.sessions.append(sid, "user", text)
        return "ok"
    e.agent.respond = respond

    c = e.hub.add("hud")
    other = e.hub.add("hud")                    # another HUD window: never moved
    other.session_id = "elsewhere"

    def start(sid: str = "orig"):
        M.set_active(owner, "")
        c.session_id = sid
        e.sessions.ensure(sid, "Original chat")
        events(c), events(other)

    assert e.settings.agent_new_chat == "new"

    # ── new: a fresh chat on every call-out, both tagged Forge ──
    start()
    await V.run_turn(c, "Forge, run the tests", owner)
    first = c.session_id
    assert first != "orig" and ran[-1] == (first, "run the tests") and M.active_name(owner) == "Coding"
    ev = opened(c)
    assert ev == [{"type": "thread_opened", "thread_id": first, "agent": "Coding", "ts": ev[0]["ts"]}]
    assert not opened(other) and other.session_id == "elsewhere"
    title = next(s["title"] for s in e.sessions.list() if s["id"] == first)
    assert title == "Forge · run the tests", title
    await V.run_turn(c, "Forge, now the linter", owner)
    second = c.session_id
    assert second not in (first, "orig") and ran[-1] == (second, "now the linter")
    assert [x["thread_id"] for x in opened(c)] == [second]
    assert set(tagged(e, "Coding")) == {first, second}
    # "Edwin, …" goes back to the chat from before the call-outs (not the first Forge chat, not a new one)
    await V.run_turn(c, "Edwin, what time is it?", owner)
    assert c.session_id == "orig" and ran[-1] == ("orig", "what time is it?") and M.active_name(owner) == ""
    assert opened(c)[0]["thread_id"] == "orig"
    n = len(e.sessions.list())
    await V.run_turn(c, "Edwin, and the date?", owner)      # already Edwin: nothing moves
    assert c.session_id == "orig" and len(e.sessions.list()) == n and not opened(c)

    # agent → agent: "Edwin, …" still goes back to the original chat
    start()
    await V.run_turn(c, "Forge, fix it", owner)
    await V.run_turn(c, "Ledger, invoice it", owner)
    assert M.active_name(owner) == "Business" and M.thread_agent(c.session_id) == "Business"
    await V.run_turn(c, "Edwin, thanks", owner)
    assert c.session_id == "orig"

    # voice call-outs move the chat too (and keep a wake word in front)
    start()
    assert V.callout("Atlas, compare heat pumps", owner, voice=True, client=c) == "Edwin, compare heat pumps"
    assert c.session_id != "orig" and M.thread_agent(c.session_id) == "Research" and opened(c)

    # temporary chats stay temporary
    start("tmp-abc")
    await V.run_turn(c, "Forge, quick question", owner)
    assert c.session_id == "tmp-abc" and M.active_name(owner) == "Coding" and not opened(c)

    # ── reuse: one Forge chat, reopened the second time ──
    e.settings.agent_new_chat = "reuse"
    before = set(tagged(e, "Coding"))
    start()
    await V.run_turn(c, "Forge, run the tests", owner)
    mine = c.session_id
    assert mine != "orig" and mine not in before and opened(c)
    await V.run_turn(c, "Edwin, hi", owner)
    assert c.session_id == "orig"
    await V.run_turn(c, "Forge, again", owner)
    assert c.session_id == mine and ran[-1] == (mine, "again") and opened(c)[-1]["thread_id"] == mine
    assert set(tagged(e, "Coding")) - before == {mine}
    await V.run_turn(c, "Forge, once more", owner)            # already in Forge's chat: stays, no event
    assert c.session_id == mine and not opened(c)

    # ── off: the request stays in the current chat ──
    e.settings.agent_new_chat = "off"
    start()
    n = len(e.sessions.list())
    await V.run_turn(c, "Forge, run the tests", owner)
    await V.run_turn(c, "Forge, again", owner)
    assert c.session_id == "orig" and ran[-1] == ("orig", "again") and M.active_name(owner) == "Coding"
    assert len(e.sessions.list()) == n and not opened(c)
    await V.run_turn(c, "Edwin, hi", owner)
    assert c.session_id == "orig" and M.active_name(owner) == ""

    # ── the HUD: the setting in the mode editor's API; opening an agent's chat makes that agent active ──
    e.settings.agent_new_chat = "new"
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as h:
        assert (await h.get("/api/modes")).json()["new_chat"] == "new"
        assert (await h.post("/api/modes", json={"new_chat": "reuse"})).json()["ok"]
        assert e.settings.agent_new_chat == "reuse"
        assert not (await h.post("/api/modes", json={"new_chat": "sometimes"})).json()["ok"]
        assert e.settings.agent_new_chat == "reuse"
        s = (await h.get("/api/sessions")).json()["sessions"]
        assert next(x for x in s if x["id"] == first)["meta"]["agent"] == "Coding"
    M.set_active(owner, "")
    c.session_id = first
    server._resume_thread_agent(c)
    assert M.active_name(owner) == "Coding"
    c.session_id = "orig"                                       # an untagged chat leaves the agent alone
    server._resume_thread_agent(c)
    assert M.active_name(owner) == "Coding"

    # auto-titles keep the agent's name in front
    async def quick(*a, **kw):
        return "Test Run"
    e.agent.quick = quick
    await e.agent._auto_title(first, "run the tests")
    assert next(x["title"] for x in e.sessions.list() if x["id"] == first) == "Forge · Test Run"

    print("agent new chat OK")
    await e.http.aclose()


asyncio.run(main())
