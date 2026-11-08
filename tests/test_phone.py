"""Phone calls against a simulated SignalWire/Twilio media stream: task call, owner call with a voice approval,
barge-in, reminder calls, webhooks, number safety and the μ-law codec."""
import asyncio
import base64
import io
import json
import os
import sys
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin.config import update_settings  # noqa: E402

update_settings({"phone_provider": "signalwire", "signalwire_space": "test.signalwire.com", "phone_account_sid": "proj",
                 "phone_auth_token": "tok", "phone_number": "+19195550100", "owner_phone": "(919) 555-0177",
                 "public_base_url": "https://edwin.example.ts.net", "anthropic_api_key": "sk-test",
                 "follow_up_suggestions": False})

from edwin.app import Edwin  # noqa: E402
from edwin.phone import blocked_reason, normalize_number, twilio_signature_ok, ulaw_decode, ulaw_encode  # noqa: E402

SR = 8000


def tone(sec, amp=0.3, f=300):
    t = np.arange(int(sec * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def silence(sec):
    return (np.random.default_rng(1).normal(0, 0.002, int(sec * SR))).astype(np.float32)


def wav(sec=0.6):
    x = (np.sin(2 * np.pi * 220 * np.arange(int(16000 * sec)) / 16000) * 8000).astype("<i2")
    b = io.BytesIO(); w = wave.open(b, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(x.tobytes()); w.close()
    return b.getvalue()


class FakeWS:
    """Plays the phone company's side of a media stream."""
    def __init__(self, call_id, key, script):
        self.inbox = asyncio.Queue(); self.sent = []; self.closed = False
        self.inbox.put_nowait(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
        self.inbox.put_nowait(json.dumps({"event": "start", "streamSid": "MZ1", "start": {
            "streamSid": "MZ1", "callSid": "CA1", "tracks": ["inbound"],
            "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
            "customParameters": {"call": call_id, "key": key}}}))
        self.script = script
    async def accept(self):
        # a real line carries audio all the time (quiet line noise between words)
        self.feeding = False
        async def hum():
            q = ulaw_encode(silence(0.02))
            while not self.closed:
                if not self.feeding:
                    await self.inbox.put(json.dumps({"event": "media", "streamSid": "MZ1",
                                                     "media": {"track": "inbound", "payload": base64.b64encode(q).decode()}}))
                await asyncio.sleep(0.02)
        self._hum = asyncio.create_task(hum())
    async def receive_text(self):
        return await self.inbox.get()
    async def send_text(self, t):
        self.sent.append(json.loads(t))
        m = self.sent[-1]
        loop = asyncio.get_running_loop()
        if m["event"] == "media":   # audio queues up and plays in real time, like the real thing
            self.play_until = max(getattr(self, "play_until", 0), loop.time()) + len(base64.b64decode(m["media"]["payload"])) / 8000
        elif m["event"] == "mark":  # the phone company reports the mark once that audio has played
            delay = max(0, getattr(self, "play_until", 0) - loop.time())
            loop.call_later(delay, self.inbox.put_nowait, json.dumps({"event": "mark", "streamSid": "MZ1", "mark": m["mark"]}))
        elif m["event"] == "clear":
            self.play_until = loop.time()
    async def close(self): self.closed = True
    async def feed(self, audio):
        self.feeding = True
        b = ulaw_encode(audio)
        for i in range(0, len(b), 160):
            await self.inbox.put(json.dumps({"event": "media", "streamSid": "MZ1",
                                             "media": {"track": "inbound", "payload": base64.b64encode(b[i:i + 160]).decode()}}))
            await asyncio.sleep(0.02)   # real time: 20 ms per frame
        self.feeding = False
    def stop(self):
        self.closed = True
        self.inbox.put_nowait(json.dumps({"event": "stop", "streamSid": "MZ1"}))
    def media_seconds(self):
        return sum(len(base64.b64decode(m["media"]["payload"])) for m in self.sent if m["event"] == "media") / 8000


async def main():
    # ── codec + numbers + signature ──
    x = (0.5 * np.sin(np.linspace(0, 60, 8000))).astype(np.float32)
    err = np.abs(ulaw_decode(ulaw_encode(x)) - x).max()
    assert err < 0.02, err
    assert normalize_number("(919) 555-0134") == "+19195550134" and normalize_number("+44 20 7946 0958") == "+442079460958"
    assert blocked_reason("+1911", False) and blocked_reason("+19005551234", False) and blocked_reason("+442079460958", False)
    assert not blocked_reason("+19195550134", False) and not blocked_reason("+442079460958", True)
    import base64 as b64, hashlib, hmac
    url, params = "https://x.test/api/phone/k/status?c=1", {"CallStatus": "ringing", "CallSid": "CA1"}
    sig = b64.b64encode(hmac.new(b"tok", (url + "CallSidCA1CallStatusringing").encode(), hashlib.sha1).digest()).decode()
    assert twilio_signature_ok("tok", url, params, sig) and not twilio_signature_ok("tok", url, params, "bad")

    e = Edwin()
    ph = e.phone
    events, notes, inbox = [], [], []
    e.hub.broadcast_nowait = lambda ev: events.append(ev)
    async def emit(ev, **kw): events.append(ev)
    e.hub.emit = emit
    async def notify(title, body, priority="normal", push=True, speak=False): notes.append((title, body, speak, push))
    e.notify = notify
    async def inbox_add(t, r, s): inbox.append((t, r))
    e.inbox_add = inbox_add
    async def no_title(*a, **k): pass
    e.agent._auto_title = no_title
    e.stt.available = True
    e.stt.__dict__["available"] = True
    heard = []
    def transcribe(audio, names=None):
        return heard.pop(0) if heard else ""
    e.stt.transcribe = transcribe
    async def synth(text): return (wav(0.5), "audio/wav")
    e.tts.synth = synth
    placed, hung = [], []
    async def create_call(to, twiml_url, status_url, limit): placed.append((to, twiml_url, status_url)); return "CA1"
    async def hangup(sid): hung.append(sid)
    ph.provider.create_call, ph.provider.hangup = create_call, hangup
    assert ph.configured() == "", ph.configured()

    # ── 1) task call: Edwin books a table, the restaurant offers 8 pm instead → needs a decision ──
    replies = [
        ([("text", "Hi, this is Edwin, Sam's AI assistant. I'd like a table for three tonight at seven, please.")], None),
        ([("text", "Thank you. I'll check with Sam and call you back. Goodbye.")],
         {"outcome": "7 pm full, 8 pm offered", "summary": "Seven is fully booked; they can seat three at eight.", "needs_owner_decision": True}),
    ]
    async def create(**kw):
        kw_tools = kw.get("tools")
        assert kw_tools and kw_tools[0]["name"] == "end_call"
        assert "AI assistant" in kw["system"] and "Never agree to pay" in kw["system"]
        blocks, end = replies.pop(0)
        content = [SimpleNamespace(type="text", text=t) for _, t in blocks]
        if end:
            content.append(SimpleNamespace(type="tool_use", name="end_call", input=end))
        return SimpleNamespace(content=content, usage=SimpleNamespace(input_tokens=300, output_tokens=40))
    e.agent._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    type(e.agent).client = property(lambda self: self._client)

    c = await ph.place("task", "919-555-0134", name="Luigi's", task="Book a table for 3 at 7 pm tonight under Sam.")
    assert placed[-1][0] == "+19195550134" and f"/api/phone/{ph.secret()}/twiml?c={c.id}" in placed[-1][1]
    xml = ph.twiml(c)
    assert 'url="wss://edwin.example.ts.net/api/phone/stream"' in xml and f'value="{c.id}"' in xml
    ws = FakeWS(c.id, ph.secret(), [])
    serve = asyncio.create_task(ph.serve_stream(ws))
    heard.append("Hello, Luigi's, how can I help?")
    await asyncio.sleep(0.2); await ws.feed(tone(0.8)); await ws.feed(silence(1.0))
    await asyncio.sleep(1.5)
    heard.append("Seven's full, but we can do eight for three. Does that work?")
    await ws.feed(tone(1.0)); await ws.feed(silence(1.0))
    for _ in range(80):
        if c.ended and inbox: break
        await asyncio.sleep(0.2)
    ws.stop(); await asyncio.wait_for(serve, 10)
    assert c.ended and c.needs_decision and "eight" in c.summary, (c.ended, c.summary)
    assert ws.media_seconds() > 0.8, "Edwin spoke down the line"
    who = [w for w, _ in c.transcript]
    assert who[0] == "Luigi's" and who[1] == "Edwin" and "Luigi's" in who[2:], c.transcript
    assert inbox and "Shall I call back" in inbox[-1][1] and notes[-1][2] is True     # reported, spoken
    assert hung == ["CA1"] and any(ev.get("type") == "call" and ev.get("state") == "ended" for ev in events)

    # ── 2) owner call: you ring Edwin; he answers with the full agent; an approval is answered by voice ──
    c2 = ph.incoming("+19195550177", "CA2")
    assert c2.kind == "owner" and c2.verified
    approvals = []
    async def respond(sid, text, person, source="text", on_text=None, **kw):
        assert sid == c2.session and source == "phone"
        ok = await e.hub.ask_confirm(sid, "Edwin wants to: gmail send", "To: mike@example.com\nSubject: Thursday", timeout=5)
        approvals.append(ok)
        for part in ["Done, sir. ", "I've sent it."]:
            await on_text(part)
        return "Done, sir. I've sent it."
    e.agent.respond = respond
    ws2 = FakeWS(c2.id, ph.secret(), [])
    s2 = asyncio.create_task(ph.serve_stream(ws2))
    await asyncio.sleep(2.2)        # greeting plays; you answer once he's finished
    assert ws2.media_seconds() > 0.3
    heard.append("Email Mike that Thursday works.")
    await ws2.feed(tone(0.8)); await ws2.feed(silence(1.0))
    await asyncio.sleep(1.5)
    assert c2.awaiting_confirm, "Edwin asked for approval out loud"
    assert any("Shall I go ahead" in t for w, t in c2.transcript if w == "Edwin")
    heard.append("Yes, go ahead.")
    await ws2.feed(tone(0.6)); await ws2.feed(silence(1.0))
    for _ in range(30):
        if approvals: break
        await asyncio.sleep(0.2)
    assert approvals == [True], approvals
    # barge-in: talking while Edwin speaks clears his audio
    before = sum(1 for m in ws2.sent if m["event"] == "clear")
    t_say = asyncio.create_task(ph_line_say(ph, c2, "This is a long answer that you will interrupt part way through, sir."))
    await asyncio.sleep(0.3)
    heard.append("Stop, thanks.")
    await ws2.feed(tone(0.5)); await ws2.feed(silence(0.9))
    await asyncio.sleep(0.6)
    assert sum(1 for m in ws2.sent if m["event"] == "clear") > before, "barge-in sends clear"
    ws2.stop(); await asyncio.wait_for(s2, 5)

    # unknown caller → message taker (guest)
    g = ph.incoming("+17045550000", "CA3")
    assert g.kind == "guest"

    # ── 3) reminder calls: ring the owner; missed → normal alert ──
    update_settings({"phone_reminder_calls": True})
    from edwin.scheduler import Scheduler  # noqa
    calls = []
    async def call_owner(opener, reason=""): calls.append(opener); return SimpleNamespace(id="x")
    ph.call_owner = call_owner
    notes.clear()
    job = {"id": 1, "kind": "reminder", "title": "Trash", "spec": json.dumps({"message": "Take the trash out"})}
    await e.scheduler._fire(job)
    assert calls and "Take the trash out" in calls[0], calls
    assert notes and notes[-1][2] is False and notes[-1][3] is False, "no duplicate spoken/pushed alert when calling"
    missed = SimpleNamespace(kind="owner", state="no answer", opener="Good evening, sir. A reminder: Take the trash out.",
                             task="Take the trash out", ended=True, transcript=[], started=0)
    notes.clear(); await ph.report(missed)
    assert notes and notes[-1][0].startswith("Reminder (missed call)")

    # ── 4) webhooks ──
    import httpx
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as cl:
        r = await cl.post(f"/api/phone/{ph.secret()}/incoming", data={"From": "+19195550177", "CallSid": "CA9"})
        assert r.status_code == 200 and "<Stream" in r.text and "<Parameter" in r.text
        assert (await cl.post("/api/phone/wrong/incoming", data={"From": "+1"})).status_code == 404
        r = await cl.post(f"/api/phone/{ph.secret()}/status?c={c.id}", data={"CallStatus": "completed"})
        assert r.status_code == 204
    print("phone: all checks passed")


async def ph_line_say(ph, call, text):
    from edwin.phone import CallLine
    line = CallLine(ph, call)
    await line.say(text)


asyncio.run(main())
