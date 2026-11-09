"""Agents on Discord (one bot, every agent), each agent's own page, hand-offs between agents — and none of it ever
changes the HUD's active agent. Also the ntfy topic check."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402


class Ch:                         # a Discord text channel stand-in (not a real TextChannel → no webhook)
    def __init__(self, cid, name="general"):
        self.id, self.name, self.sent = cid, name, []

    async def send(self, text):
        self.sent.append(text)

    def typing(self):
        class T:
            async def __aenter__(s):
                return s

            async def __aexit__(s, *a):
                return False
        return T()


class Msg:
    def __init__(self, ch, content, author_id=111, mentions=()):
        self.channel, self.content, self.mentions, self.attachments, self.webhook_id = ch, content, list(mentions), [], None
        self.author = type("A", (), {"id": author_id, "bot": False, "display_name": "Sam", "name": "sam"})()
        self.guild = type("G", (), {"name": "Home"})()
        self.replies = []

    async def reply(self, text, mention_author=False):
        self.replies.append(text)


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    M = e.modes
    M.set_active(owner, "Business")                          # the HUD has Ledger active

    # ── a conversation bound to one agent ──
    M.set_channel_agent("dc-1-forge", M.get("Coding"))
    assert M.label(M.current(owner, "dc-1-forge")) == "Forge"
    assert M.label(M.current(owner, "main")) == "Ledger"      # HUD conversations still follow the active agent
    M.set_channel_agent("dc-1", None)
    assert M.current(owner, "dc-1") is None                   # bound to Edwin himself
    ctx_note = e.dynamic_context(owner, "dc-1-forge")
    assert "answered by Forge" in ctx_note and "separate from the HUD" in ctx_note and "Ledger" in ctx_note
    assert M.find("forge")[1]["name"] == "Coding" and M.find("Edwin") == (True, None) and not M.find("Bob")[0]
    assert M.by_slug("forge")[1]["name"] == "Coding" and M.by_slug("edwin") == (True, None)

    # mode_set inside a bound conversation switches who answers there, never the HUD
    ms = e.tools.tools["mode_set"]
    out = await ms.handler({"name": "Atlas"}, ToolContext(edwin=e, session_id="dc-1-forge", person=owner))
    assert "HUD is unchanged" in out and M.label(M.current(owner, "dc-1-forge")) == "Atlas"
    assert M.active_name(owner) == "Business"
    M.set_channel_agent("dc-1-forge", M.get("Coding"))

    # ── Discord routing: one bot, every agent ──
    D = e.discord
    e.settings.discord_channel_agents = {"500": "Ledger"}
    assert D.route("Forge - why is the build red?", "9", False, False)[1:] == (M.get("Coding"), "why is the build red?")
    assert D.route("ledger ~ invoices due", "9", False, False)[1]["name"] == "Business"
    assert D.route("Coding agent, hi", "9", False, False)[1]["name"] == "Coding"
    assert D.route("Edwin - weather?", "500", False, False)[1:] == (None, "weather?")     # Edwin trigger is Edwin
    assert D.route("what's our cash?", "500", False, False)[1]["name"] == "Business"     # agent's own channel
    assert D.route("random chatter", "9", False, False)[0] is False                      # ignored elsewhere
    assert D.route("hello", "500", True, False)[1]["name"] == "Business"                 # @mention in Ledger's channel
    assert D.route("hello", "9", True, False)[1] is None                                 # @mention elsewhere → Edwin
    assert D.route("Forged ahead today", "9", False, False)[0] is False                  # not "Forge -"
    e.settings.discord_agents = False
    assert D.route("Forge - hi", "9", False, False)[0] is False
    e.settings.discord_agents = True

    # handle(): the right agent answers, in its own conversation, and the HUD's agent doesn't move
    seen = []

    async def respond(sid, text, person, **kw):
        seen.append((sid, M.label(M.current(person, sid))))
        return f"answer from {M.label(M.current(person, sid))}"
    real_respond = e.agent.respond
    e.agent.respond = respond
    D.client = type("C", (), {"user": type("U", (), {"id": 999})()})()
    e.settings.discord_users = {"111": "Sam"}
    ch = Ch(42)
    m1 = Msg(ch, "Forge - fix the flaky test")
    await D.handle(m1)
    assert seen[-1] == ("dc-42-forge", "Forge"), seen
    assert m1.replies and m1.replies[0].startswith("**Forge** · answer from Forge")      # no webhook → name tag
    m2 = Msg(ch, "Edwin - and the weather?")
    await D.handle(m2)
    assert seen[-1] == ("dc-42", "Edwin") and m2.replies[0] == "answer from Edwin"
    m3 = Msg(Ch(500, "money"), "what's due this week?")
    await D.handle(m3)
    assert seen[-1] == ("dc-500-ledger", "Ledger")
    assert M.active_name(owner) == "Business"
    assert e.sessions.meta("dc-42-forge")["discord_channel"] == "42"
    # the bot ignores agent posts (webhooks), so agents never answer each other in a loop
    m4 = Msg(ch, "Forge - hi")
    m4.webhook_id = 5
    n = len(seen)
    await D.handle(m4)
    assert len(seen) == n

    # ── hand-offs: Ledger asks Forge; on Discord Forge's answer is posted as Forge ──
    posted = []

    async def post_as(cid, mode, text, reply_to=None):
        posted.append((cid, M.label(mode), text))
    D.post_as = post_as
    ask = e.tools.tools["ask_agent"]
    out = await ask.handler({"agent": "Forge", "request": "write a CSV export script"},
                            ToolContext(edwin=e, session_id="dc-500-ledger", person=owner))
    assert seen[-1] == ("dc-500-ledger~forge", "Forge")
    assert posted == [("500", "Forge", "answer from Forge")] and "answered in the channel already" in out
    # outside Discord the answer comes back to the asking agent, credited
    out = await ask.handler({"agent": "Atlas", "request": "compare two libraries"},
                            ToolContext(edwin=e, session_id="main", person=owner))
    assert "Atlas's answer" in out and "answer from Atlas" in out
    r = await ask.handler({"agent": "Ledger", "request": "x"}, ToolContext(edwin=e, session_id="main", person=owner))
    assert r.is_error                                          # Ledger is active on the HUD: that's "you"
    r = await ask.handler({"agent": "Forge", "request": "x"}, ToolContext(edwin=e, session_id="a~b~c", person=owner))
    assert r.is_error and "hand-offs" in r.content
    assert M.active_name(owner) == "Business"
    e.agent.respond = real_respond

    # ── each agent's own page ──
    from edwin import server
    server.edwin = e
    server._bind_agent_page("ag-forge-sam")
    assert M.label(M.current(owner, "ag-forge-sam")) == "Forge"
    server._bind_agent_page("ag-edwin")
    assert M.current(owner, "ag-edwin") is None
    # typing "Edwin, …" on Forge's page doesn't switch the HUD
    got = []

    async def respond2(sid, text, person, **kw):
        got.append(text)
        return "ok"
    e.agent.respond = respond2

    class Cl:
        id, session_id, voice_out, speak_typed = "c9", "ag-forge-sam", False, False
    await e.voice.run_turn(Cl(), "Edwin, status?", owner)
    assert got[-1] == "Edwin, status?" and M.active_name(owner) == "Business"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        r = await c.get("/agent/forge")
        assert r.status_code == 200 and "agent_page.js" in r.text
        assert (await c.get("/agent/nobody")).status_code == 404
        man = (await c.get("/agent/ledger/manifest.webmanifest")).json()
        assert man["short_name"] == "Ledger" and man["start_url"] == "/agent/ledger" and man["theme_color"] == "#FFB547"
        svg = await c.get("/api/agents/forge/icon.svg")
        assert svg.headers["content-type"].startswith("image/svg") and "#5CF2B0" in svg.text
        png = await c.get("/api/agents/forge/icon.png")
        assert png.status_code in (200, 307)
        info = (await c.get("/api/agents/atlas")).json()
        assert info["label"] == "Atlas" and info["reactor"] == "atom"
        lst = (await c.get("/api/agents")).json()
        assert lst["agents"][0]["label"] == "Edwin" and any(a["page"] == "/agent/forge" for a in lst["agents"])

        # ── ntfy: a topic with dots greys out ntfy's Subscribe button; Test explains and suggests a fix ──
        e.settings.ntfy_topic = "the-e.d.w.i.n.-protocol-zktjy01"
        r = (await c.post("/api/integrations/ntfy/test")).json()
        assert not r["ok"] and "'.'" in r["message"] and "the-edwin-protocol-zktjy01" in r["message"], r
        e.settings.ntfy_topic = "the-edwin-protocol-zktjy01"
        sent = []

        def h(req):
            sent.append(req)
            return httpx.Response(200, json={})
        old_http = e.http
        e.http = httpx.AsyncClient(transport=httpx.MockTransport(h))
        r = (await c.post("/api/integrations/ntfy/test")).json()
        assert r["ok"] and sent[0].url.path == "/the-edwin-protocol-zktjy01"
        await e.http.aclose()
        e.http = old_http
    print("agent channels OK")
    await e.http.aclose()


asyncio.run(main())
