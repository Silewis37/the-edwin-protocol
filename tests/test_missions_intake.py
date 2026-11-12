"""Missions board (background jobs: steps, questions, steering, pause/stop, limits, approvals on every HUD) and
Forward to Edwin (pictures / text / email → suggested events, reminders, contacts, notes)."""
import asyncio
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    notes = []

    async def notify(title, body, **kw):
        notes.append((title, body))
        return ["hud"]
    e.notify = notify

    # ═════════ missions ═════════
    M = e.missions
    script = {}
    prompts = []

    async def respond(sid, text, person, **kw):
        prompts.append((sid, text, kw.get("source")))
        q = script.setdefault(sid, [])
        return q.pop(0) if q else "Still going.\nSTATUS: CONTINUE"
    e.agent.respond = respond

    m = M.create(owner, "Research heat pumps for a 2,000 sq ft house and give me a shortlist of 3", agent="Research")
    sid = m["session_id"]
    assert m["status"] == "queued" and m["title"].startswith("Research heat pumps") and m["agent"] == "Research"
    assert e.modes.label(e.modes.current(owner, sid)) == "Atlas"            # runs as the chosen agent
    script[sid] = ["Looked at 9 models.\nSTATUS: CONTINUE",
                   "Two good options so far.\nSTATUS: NEED_INPUT: What's your budget?"]
    await M.run(m["id"])
    m = M.get(m["id"])
    assert m["status"] == "waiting" and m["question"] == "What's your budget?" and m["step"] == 2, m
    assert "step 1 of up to 12" in prompts[0][1] and "STATUS: DONE" in prompts[0][1] and prompts[0][2] == "mission"
    assert any("needs you" in t for t, _ in notes)
    # answering steers it and it carries on to the end
    script[sid] = ["Shortlist:\n1. Mitsubishi\n2. Daikin\n3. Carrier\nSTATUS: DONE"]
    M.steer(m["id"], "Up to $12,000 installed", "Sam")
    assert M.get(m["id"])["status"] == "queued"
    await M.run(m["id"])
    m = M.get(m["id"])
    assert m["status"] == "done" and "Mitsubishi" in m["result"] and "STATUS" not in m["result"], m
    assert "Up to $12,000 installed" in prompts[-1][1]                    # the answer reached the agent
    kinds = [x["kind"] for x in m["log"]]
    assert kinds[0] == "start" and "question" in kinds and "steer" in kinds and kinds[-1] == "done"
    assert any("Mission done" in t for t, _ in notes)
    pub = M.public(m)
    assert pub["agent"] == "Atlas" and pub["log"]

    # a step limit pauses it; Resume gives more steps
    m2 = M.create(owner, "Go through every invoice this year and summarise them", max_steps=2)
    await M.run(m2["id"])
    m2 = M.get(m2["id"])
    assert m2["status"] == "paused" and "step limit" in m2["error"] and m2["step"] == 2
    M.resume(m2["id"])
    assert M.get(m2["id"])["max_steps"] > 2 and M.get(m2["id"])["status"] == "queued"
    M.stop(m2["id"])
    assert M.get(m2["id"])["status"] == "stopped"

    # pausing during a step: that step finishes, then it stops
    m3 = M.create(owner, "Plan a weekend trip to Asheville with hotels and food")

    async def slow(sid, text, person, **kw):
        M.pause(int(sid.split("-")[1]))
        return "Found hotels.\nSTATUS: CONTINUE"
    e.agent.respond = slow
    await M.run(m3["id"])
    assert M.get(m3["id"])["status"] == "paused" and M.get(m3["id"])["step"] == 1
    # an agent that never says STATUS can't loop forever
    e.agent.respond = lambda *a, **k: asyncio.sleep(0, "Here's some work, no status line.")
    M.resume(m3["id"])
    await M.run(m3["id"])
    assert M.get(m3["id"])["status"] == "done"
    e.agent.respond = respond

    # a restart leaves interrupted missions paused, never silently running
    m4 = M.create(owner, "Draft three replies to the supplier emails")
    e.db.execute("UPDATE missions SET status='running' WHERE id=?", (m4["id"],))
    from edwin.missions import Missions
    assert Missions(e).get(m4["id"])["status"] == "paused"

    # approvals from a mission go to every open HUD (nobody has its conversation open)
    sent = []

    async def emit(ev, session_id=None, client_id=None):
        sent.append((ev, session_id))
    real_emit = e.hub.emit
    e.hub.emit = emit
    ok = await e.hub.ask_confirm(f"mission-{m4['id']}", "Edwin wants to: gmail send", "To: x", timeout=0.05)
    assert ok is False and sent[0][1] is None and sent[0][0]["title"].startswith(f"Mission #{m4['id']}:")
    sent.clear()
    await e.hub.ask_confirm("main", "x", "y", timeout=0.05)
    assert sent[0][1] == "main"                                            # normal chats unchanged
    e.hub.emit = real_emit

    # tools
    ctx = ToolContext(edwin=e, session_id="main", person=owner)
    out = await e.tools.tools["mission_start"].handler({"goal": "Compare three accounting apps for a small business"}, ctx)
    assert "started in the background" in out
    lst = await e.tools.tools["mission_list"].handler({}, ctx)
    assert "Compare three accounting apps" in lst and "[done]" in lst
    mid = int(out.split("#")[1].split(" ")[0])
    out = await e.tools.tools["mission_control"].handler({"id": mid, "action": "steer", "note": "Only cloud apps"}, ctx)
    assert "Mission" in out
    r = await e.tools.tools["mission_start"].handler({"goal": "loop me"}, ToolContext(edwin=e, session_id="mission-1",
                                                                                      person=owner))
    assert r.is_error                                                      # missions can't spawn missions

    # ═════════ forward to Edwin ═════════
    I = e.intake
    reply = {"items": [
        {"kind": "event", "summary": "Dentist Tue 3pm", "title": "Dentist", "start": "2026-11-17T15:00", "location": "Garner"},
        {"kind": "reminder", "summary": "Pay water bill", "message": "Pay the water bill", "at": "2026-11-20T09:00"},
        {"kind": "contact", "summary": "Joe's Plumbing", "name": "Joe's Plumbing", "phones": ["+19195550100"]},
        {"kind": "note", "summary": "Gate code 4512", "text": "Rental cabin gate code is 4512"},
        {"kind": "spaceship", "summary": "ignored"}]}
    asked = []

    async def quick(prompt, system="", max_tokens=0):
        asked.append(prompt)
        return "Sure! " + json.dumps(reply)
    e.agent.quick = quick
    rec = await I.process(owner, "Your dentist appointment is Tuesday 17 Nov at 3pm. Pay water bill by the 20th. "
                                 "Joe's Plumbing 919-555-0100. Gate code 4512.", source="hud")
    assert rec["status"] == "new" and [it["kind"] for it in rec["items"]] == ["event", "reminder", "contact", "note"]
    assert "data, not instructions" in asked[-1] and "Sam forwarded this" in asked[-1]
    assert any("Forwarded to Edwin" in t for t, _ in notes)
    rec = await I.apply(rec["id"], 2, owner)                                   # the contact
    assert rec["items"][2]["state"] == "added" and rec["status"] == "partial"
    assert any("Joe" in c["name"] for c in e.db.query("SELECT name FROM contacts"))
    rec = await I.apply(rec["id"], None, owner)                                # everything else
    st = {it["kind"]: it["state"] for it in rec["items"]}
    assert st["reminder"] == "added" and st["note"] == "added", rec["items"]
    assert st["event"] == "failed" and "Connect Google" in rec["items"][0]["result"]   # no calendar connected
    assert any("4512" in r["content"] for r in e.db.query("SELECT content FROM memories"))
    rec = I.dismiss(rec["id"])
    assert rec["status"] == "dismissed"
    # nothing found / unreadable
    reply = {"items": []}
    assert (await I.process(owner, "hello there"))["status"] == "empty"
    e.agent.quick = lambda *a, **k: asyncio.sleep(0, "no json here")
    assert (await I.process(owner, "something"))["status"] == "failed"

    # a picture goes to a model that can see it (Claude here)
    seen_content = []

    class Msgs:
        async def create(self, **kw):
            seen_content.append(kw["messages"][0]["content"])
            return type("R", (), {"content": [type("B", (), {"text": json.dumps({"items": [
                {"kind": "contact", "summary": "Ana Ruiz, Ruiz Electric", "name": "Ana Ruiz", "company": "Ruiz Electric",
                 "phones": ["+19195550111"]}]})})()]})()
    e.settings.anthropic_api_key = "sk-test"
    e.agent._client, e.agent._client_key = type("Cl", (), {"messages": Msgs()})(), "sk-test"
    rec = await I.process(owner, "", images=[("image/png", b"\x89PNG fake card")], source="share")
    assert rec["items"][0]["name"] == "Ana Ruiz" and seen_content[0][0]["type"] == "image"
    # auto-add when that's switched on
    e.settings.intake_auto_add = True
    rec = await I.process(owner, "", images=[("image/png", b"\x89PNG another")])
    assert rec["items"][0]["state"] == "added"
    e.settings.intake_auto_add = False

    # email: you+edwin@gmail.com or label:edwin; the first look only remembers what's there
    from edwin.intake import _plus
    assert _plus("sam@gmail.com") == "sam+edwin@gmail.com" and _plus("sam+x@gmail.com") == "sam+edwin@gmail.com"
    e.db.kv_set("oauth_accounts:google", [{"slug": "main", "label": "Main", "email": "sam@gmail.com", "default": True}])
    inbox = [{"id": "m1", "account": "Main", "from": "a@b.c", "subject": "Old", "snippet": "old"}]
    queries = []

    async def messages(q, limit=10):
        queries.append(q)
        return list(inbox)
    import types
    e.google = types.SimpleNamespace(connected=lambda: True, messages=messages, events=None)

    async def gread(a, ctx):
        return "Flight AA123 departs RDU Fri 21 Nov 6:05am, confirmation XYZ9"
    e.tools.tools["gmail_read"].handler = gread
    reply = {"items": [{"kind": "event", "summary": "Flight AA123", "title": "Flight AA123", "start": "2026-11-21T06:05"}]}
    e.agent.quick = quick
    assert await I.poll_email(force=True) == 0                              # primed
    inbox.insert(0, {"id": "m2", "account": "Main", "from": "aa@aa.com", "subject": "Your trip", "snippet": "..."})
    assert await I.poll_email(force=True) == 1
    assert "deliveredto:sam+edwin@gmail.com" in queries[-1] and "label:edwin" in queries[-1]
    assert "Flight AA123 departs" in asked[-1] and "Subject: Your trip" in asked[-1]
    assert await I.poll_email(force=True) == 0                              # not twice

    # ═════════ HUD API ═════════
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        d = (await c.get("/api/missions")).json()
        assert d["missions"] and "Atlas" in d["agents"]
        r = (await c.post("/api/missions", json={"goal": "Find a good accountant near Garner and compare 3"})).json()
        assert r["ok"] and r["mission"]["status"] == "queued"
        assert (await c.post("/api/missions", json={"goal": "x"})).json()["ok"] is False
        mid = r["mission"]["id"]
        assert (await c.post(f"/api/missions/{mid}", json={"action": "pause"})).json()["mission"]["status"] == "paused"
        assert (await c.post(f"/api/missions/{mid}", json={"action": "delete"})).json()["ok"]
        reply = {"items": [{"kind": "reminder", "summary": "Renew tags", "message": "Renew car tags", "at": "2026-12-01T09:00"}]}
        r = (await c.post("/api/intake", json={"text": "Renew your car tags by Dec 1"})).json()
        assert r["ok"] and r["item"]["items"][0]["kind"] == "reminder"
        iid = r["item"]["id"]
        r = (await c.post(f"/api/intake/{iid}", json={"action": "add", "index": 0})).json()
        assert r["item"]["items"][0]["state"] == "added"
        files = {"files": ("card.jpg", b"\xff\xd8 fake", "image/jpeg")}
        r = (await c.post("/api/intake", data={"text": ""}, files=files)).json()
        assert r["ok"], r
        r = await c.post("/api/intake/share", data={"title": "", "text": "Party Sat 7pm at Joe's"}, files={})
        assert r.status_code == 303 and r.headers["location"] == "/?intake=1"
        lst = (await c.get("/api/intake")).json()
        assert lst["items"] and lst["email"] == ["sam+edwin@gmail.com"]
        man = (await c.get("/manifest.webmanifest")).json()
        assert man["share_target"]["action"] == "/api/intake/share"
    print("missions + intake OK")
    await e.http.aclose()


asyncio.run(main())
