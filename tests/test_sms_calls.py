"""Two-way texts (who's texting, PINs, unknown numbers, photos, replies), call screening (pick up / block),
call notes, calls in another language, and the new phone tools."""
import asyncio
import base64
import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()
os.environ["EDWIN_STT_PROVIDER"] = "browser"
os.environ["EDWIN_TTS_PROVIDER"] = "none"

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.phone import Call  # noqa: E402
from edwin.sms import plain  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402


async def main():
    e = Edwin()
    s = e.settings
    e.people.upsert("Sam", "owner")
    e.people.upsert("Jess", "member")
    e.access.set_profile("Jess", {"preset": "partner", "phones": ["(919) 555-0101"], "pin": "4821", "verify": "pin"})
    s.phone_provider, s.phone_account_sid, s.phone_auth_token = "twilio", "AC42", "tok"
    s.phone_number, s.owner_phone = "+19195550100", "(919) 555-0199"
    s.public_base_url = "https://edwin.example.ts.net"
    sent, redirects = [], []

    def handler(req: httpx.Request):
        if req.url.path.endswith("/Messages.json"):
            f = parse_qs(req.content.decode())
            sent.append((f["To"][0], f["Body"][0]))
            return httpx.Response(201, json={"sid": "SM1"})
        if "/Calls/" in req.url.path:
            redirects.append(parse_qs(req.content.decode()))
            return httpx.Response(200, json={})
        if req.url.host == "api.twilio.com" and "/Media/" in req.url.path:
            assert req.headers["authorization"] == "Basic " + base64.b64encode(b"AC42:tok").decode()
            return httpx.Response(200, content=b"\xff\xd8jpegdata", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)
    await e.http.aclose()
    e.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    turns = []

    async def respond(sid, text, person, **kw):
        turns.append((sid, text, person.name, kw))
        return "**Sure.** Your 10:30 is the dentist.\n---\n| table | not texted |"
    e.agent.respond = respond
    notes = []

    async def notify(title, body, **kw):
        notes.append((title, body))
        return ["hud"]
    e.notify = notify

    async def quick(prompt, system="", max_tokens=0):
        if "Translate" in prompt:
            return "We have a table for six at seven thirty."
        if "call notes" in prompt:
            return '{"summary": "Booked a table for six at 7:30 under Sam.", "actions": ["Add it to the calendar"]}'
        return ""
    e.agent.quick = quick

    assert plain("**Hi** [site](https://x.y)\n- one\n---\nhidden") == "Hi site (https://x.y)\n• one"

    # ── owner (caller ID is enough without a PIN) ──
    out = await e.sms.incoming("+19195550199", "What's on today?")
    assert out == "Sure. Your 10:30 is the dentist." and sent[-1] == ("+19195550199", out), sent
    assert turns[-1][0] == "sms-19195550199" and turns[-1][2] == "Sam" and turns[-1][3]["source"] == "sms"
    assert "TEXT MESSAGE" in e.dynamic_context(e.people.owner(), "sms-19195550199")

    # ── owner with a PIN: first text must carry it, then the phone stays verified ──
    s.phone_pin, s.owner_phone_verify = "1234", "pin"
    e.db.kv_set("sms_unlock", {})
    n = len(turns)
    out = await e.sms.incoming("+19195550199", "what's the weather")
    assert "PIN" in out and len(turns) == n
    await e.sms.incoming("+19195550199", "1234 what's the weather")
    assert turns[-1][1] == "what's the weather"
    await e.sms.incoming("+19195550199", "and tomorrow?")
    assert turns[-1][1] == "and tomorrow?"

    # ── a family member (verify by PIN in profile) and a PIN texted from an unknown phone ──
    out = await e.sms.incoming("+19195550101", "hi")
    assert "PIN" in out
    out = await e.sms.incoming("+19195550101", "4821")
    assert "verified" in out and "Jess" in out
    await e.sms.incoming("+19195550101", "add milk to the list")
    assert turns[-1][2] == "Jess"
    await e.sms.incoming("+12025550000", "4821 it's me on my work phone")
    assert turns[-1][2] == "Jess" and turns[-1][1] == "it's me on my work phone"

    # ── strangers: passed on to the owner, one auto-reply a day, no model call ──
    n, m = len(turns), len(sent)
    out = await e.sms.incoming("+13365550000", "Hi Sam, it's the plumber, running late")
    assert "passed your message on" in out and len(turns) == n and len(sent) == m + 1
    assert any("plumber" in b for _, b in notes)
    out = await e.sms.incoming("+13365550000", "be there at 3")
    assert out == "" and len(sent) == m + 1
    # a known contact shows by name
    e.contacts.save(e.people.owner().id, {"name": "Bob the Plumber", "phones": ["336-555-0001"]})
    await e.sms.incoming("+13365550001", "On my way")
    assert notes[-1][0] == "Text from Bob the Plumber", notes[-1]

    # ── photos (MMS) go to the model as images ──
    s.phone_pin, s.owner_phone_verify = "", ""
    await e.sms.incoming("+19195550199", "what is this?", [("https://api.twilio.com/2010-04-01/Accounts/AC42/Messages/MM1/Media/ME1", "image/jpeg")])
    img = turns[-1][3]["images"][0]
    assert img["type"] == "image" and base64.b64decode(img["source"]["data"]).startswith(b"\xff\xd8")

    # ── blocked numbers are ignored; the webhook answers at once ──
    s.phone_blocked = ["(336) 555-0000"]
    m = len(sent)
    assert await e.sms.incoming("+13365550000", "hello?") == "" and len(sent) == m
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        key = e.phone.secret()
        r = await c.post(f"/api/phone/{key}/incoming", data={"From": "+13365550000", "CallSid": "CA9"})
        assert "<Reject" in r.text
        r = await c.post(f"/api/phone/{key}/sms", data={"From": "+19195550199", "Body": "ping", "NumMedia": "0"})
        assert r.status_code == 200 and "<Response>" in r.text
        await asyncio.sleep(0.05)
        assert turns[-1][1] == "ping"
        assert (await c.post("/api/phone/wrong/sms", data={"From": "x"})).status_code in (401, 403, 404)
        info = (await c.get("/api/phone")).json()
        assert info["sms_url"].endswith("/sms") and info["blocked"] == ["(336) 555-0000"]
        assert any(t["direction"] == "in" for t in info["texts"])

    # ── sms_send tool ──
    ctx = ToolContext(edwin=e, session_id="main", person=e.people.owner())
    T = e.tools.tools
    assert not T["sms_send"].needs_confirmation({"to": "me", "message": "x"}, "ask")
    assert T["sms_send"].needs_confirmation({"to": "Jess", "message": "x"}, "auto")
    r = await T["sms_send"].handler({"to": "Jess", "message": "Running late"}, ctx)
    assert "+19195550101" in r and sent[-1] == ("+19195550101", "Running late")
    r = await T["sms_send"].handler({"to": "Bob the Plumber", "message": "Thanks"}, ctx)
    assert sent[-1][0] == "+13365550001", r
    # lockdown: only the owner may be texted
    e.set_lockdown(True)
    r = await T["sms_send"].handler({"to": "Jess", "message": "x"}, ctx)
    assert r.is_error and "Lockdown" in r.content
    await T["sms_send"].handler({"to": "me", "message": "fine"}, ctx)
    assert sent[-1] == ("+19195550199", "fine")
    e.set_lockdown(False)

    # ── call screening ──
    s.phone_blocked = []
    c = e.phone.incoming("+17045550123", "CA77")
    assert c.kind == "guest" and c.screening and c.public()["screening"]
    await asyncio.sleep(0)
    assert any(t == "Screening a call" for t, _ in notes)

    class WS:
        async def send_text(self, t):
            pass

        async def close(self):
            pass
    c.ws, c.stream_sid, c.answered = WS(), "MZ1", 1.0
    hung = []
    orig_hangup = e.phone.provider.hangup

    async def hangup(sid):
        hung.append(sid)
    e.phone.provider.hangup = hangup
    await e.phone.pickup(c)
    tw = redirects[-1]["Twiml"][0]
    assert "<Dial" in tw and "+19195550199" in tw and 'callerId="+19195550100"' in tw
    assert c.ended and c.transferred and c.outcome == "put through to you" and not hung
    # block from the card
    c2 = e.phone.incoming("+17045550999", "CA78")
    c2.ws, c2.stream_sid = WS(), "MZ2"
    num = await e.phone.block(c2)
    assert num == "+17045550999" and e.phone.is_blocked("704-555-0999") and c2.ended and c2.outcome == "blocked"
    assert hung == ["CA78"]
    e.phone.provider.hangup = orig_hangup

    # ── a call in Spanish: Edwin speaks it, the HUD shows English, notes are kept ──
    s.call_notes = True
    c3 = Call(id="t1", kind="task", number="+19195550555", name="Taquería El Sol", task="Book a table for six",
              language="Spanish", session="call-t1", answered=1.0)
    e.phone.calls["t1"] = c3
    assert "Speak Spanish" in e.phone.brief_system(c3)
    c3.transcript.append(("Taquería El Sol", "Tenemos mesa para seis a las siete y media."))
    e.phone.translate_line(c3, 0)
    await asyncio.sleep(0.05)
    assert c3.public()["transcript"][0][2] == "We have a table for six at seven thirty."
    await e.phone.finish(c3, outcome="booked")
    rows = e.phone.notes(5)
    assert rows[0]["name"] == "Taquería El Sol" and rows[0]["actions"] == ["Add it to the calendar"]
    assert rows[0]["language"] == "Spanish" and "six" in rows[0]["summary"]
    r = await T["call_notes"].handler({"query": "taquer"}, ctx)
    assert "Add it to the calendar" in r
    # STT gets the language; TTS picks a Spanish voice
    from edwin.phone import language_code, language_voice
    assert language_code("Spanish") == "es" and language_voice("spanish").startswith("es-")
    assert "language" in T["phone_call"].input_schema["properties"]

    await e.http.aclose()
    print("sms + calls OK")


asyncio.run(main())
