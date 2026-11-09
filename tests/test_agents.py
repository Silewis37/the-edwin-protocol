"""Agents: names (call signs), the 3 most recent around the reactor, and calling an agent by name to switch to it."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    M = e.modes
    assert M.get("Coding")["agent"] == "Forge" and M.get("Tutor")["agent"] == "Sage"
    assert M.label(None) == "Edwin" and M.label(M.get("Business")) == "Ledger"

    # recent agents: the active one first, then the last ones used
    assert M.recent(owner)[0] == ""
    for n in ("Coding", "Business", "Research"):
        M.set_active(owner, n)
    assert M.recent(owner) == ["Research", "Business", "Coding"]
    M.set_active(owner, "Coding")
    assert M.recent(owner) == ["Coding", "Research", "Business"]
    M.set_active(owner, "")
    assert M.recent(owner) == ["", "Coding", "Research"]

    # call-outs
    m, rest = M.callout("Forge, run the tests please", owner)
    assert m["name"] == "Coding" and rest == "run the tests please"
    m, rest = M.callout("hey Ledger what's our cash position?", owner)
    assert m["name"] == "Business" and rest == "what's our cash position?"
    m, rest = M.callout("what's the weather, Atlas?", owner)
    assert m["name"] == "Research" and rest == "what's the weather"
    m, rest = M.callout("Home agent, lights off", owner)
    assert m["name"] == "Home" and rest == "lights off"
    assert M.callout("Turn the home lights off", owner)[0] is None          # plain words don't switch
    assert M.callout("I forged ahead", owner)[0] is None
    # agent names wake Edwin when call-outs are on
    assert "Forge" in e.wake_names() and "Forge" not in e.wake_names(agents=False)
    e.settings.agent_callout = False
    assert M.callout("Forge, run the tests", owner)[0] is None and "Forge" not in e.wake_names()
    e.settings.agent_callout = True

    # typed: switches and passes on the request; voice: keeps a wake word in front
    seen = []

    async def respond(sid, text, person, **kw):
        seen.append(text)
        return "ok"
    e.agent.respond = respond

    class Cl:
        id, session_id, voice_out, speak_typed = "c1", "s1", False, False
    await e.voice.run_turn(Cl(), "Ledger, draft the invoice email", owner)
    assert seen[-1] == "draft the invoice email" and M.active_name(owner) == "Business"
    assert e.voice.callout("Atlas, compare heat pumps", owner, voice=True) == "Edwin, compare heat pumps"
    assert M.active_name(owner) == "Research"
    assert "you are the agent called Atlas" in e.dynamic_context(owner, "s9")
    await e.voice.run_turn(Cl(), "Forge", owner)
    assert "called by name as Forge" in seen[-1] and M.active_name(owner) == "Coding"

    # "Edwin, …" while an agent is active goes back to Edwin; a reply after a switch is told who it is now
    assert M.active_name(owner) == "Coding"
    e.sessions.set_meta("s5", speaker_agent="Forge")
    await e.voice.run_turn(Cl(), "Edwin, what time is it?", owner)
    assert M.active_name(owner) == "" and seen[-1] == "what time is it?"
    assert e.voice.callout("Edwin what's up", owner, voice=True) == "Edwin what's up"     # already Edwin: no change
    assert "not one of the agents" in e.dynamic_context(owner, "s5")
    M.set_active(owner, "Coding")
    assert e.voice.callout("hey Edwin, lights", owner, voice=True) == "hey Edwin, lights" and M.active_name(owner) == ""
    # designs: every built-in agent looks different
    looks = {(m.get("reactor"), m.get("color")) for m in M.all() if m["name"] in ("Coding", "Business", "Research", "Home", "Tutor", "Fun mode", "Analyst")}
    assert len(looks) == 7 and M.get("Coding")["reactor"] == "hex" and M.get("Research")["reactor"] == "atom"
    M.set_active(owner, "Coding")

    # renaming agents: unique, and never the assistant's own name
    mods = M.all()
    mods[[x["name"] for x in mods].index("Coding")]["agent"] = "Ledger"
    try:
        M.save_all(mods)
        raise AssertionError("duplicate agent name accepted")
    except ValueError:
        pass
    mods[[x["name"] for x in mods].index("Coding")]["agent"] = "Edwin"
    try:
        M.save_all(mods)
        raise AssertionError("assistant name accepted")
    except ValueError:
        pass
    mods[[x["name"] for x in mods].index("Coding")]["agent"] = "Jarvis Jr"
    M.save_all(mods)
    assert M.callout("Jarvis Jr, refactor this", owner)[0]["name"] == "Coding"

    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        d = (await c.get("/api/modes")).json()
        assert [r["label"] for r in d["recent"]][:1] == ["Jarvis Jr"] and d["recent"][0]["color"] == "#5CF2B0"
        assert d["callout"] is True and len(d["recent"]) == 3
        assert (await c.post("/api/modes", json={"callout": False})).json()["ok"] and not e.settings.agent_callout
    print("agents OK")
    await e.http.aclose()


asyncio.run(main())
