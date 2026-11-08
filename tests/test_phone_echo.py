"""Phone echo: Edwin's own voice coming back down the line must not cut him off or be taken as the other person."""
import asyncio
import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

import numpy as np  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.phone import Call, CallLine, ulaw_encode  # noqa: E402

RNG = np.random.default_rng(1)


def frame(db: float) -> str:
    """One 20 ms μ-law frame at roughly this loudness (speech-like noise)."""
    amp = np.sqrt(10 ** (db / 10))
    x = (RNG.standard_normal(160) * amp).clip(-1, 1).astype(np.float32)
    return base64.b64encode(ulaw_encode(x)).decode()


class WS:
    def __init__(self): self.sent = []
    async def send_text(self, t): self.sent.append(json.loads(t))


async def feed(line, db, seconds, jitter=0.0):
    """Real-time pacing (20 ms per frame), like the phone company sends it."""
    for _ in range(int(seconds * 50)):
        await line.on_media(frame(db + (RNG.uniform(-jitter, jitter) if jitter else 0)))
        await asyncio.sleep(0.02)


async def main():
    e = Edwin()
    ws = WS()
    c = Call(id="c1", kind="task", number="+19195550134", direction="outbound", name="The restaurant",
             task="Book a table", session="call-c1", ws=ws, stream_sid="MZ1")
    line = CallLine(e.phone, c)
    heard = []

    async def on_utt(audio):
        heard.append(len(audio))
    line.on_utterance = on_utt

    # quiet line: learn the noise floor
    await feed(line, -62, 1.0, 2)
    # Edwin talks; his echo comes back loud (speakerphone): about -22 dB, 40 dB above the line noise
    line.play_until, line.play_start = time.time() + 5, time.time()
    c.marks.add("s-1")
    await feed(line, -22, 3.0, 4)
    clears = [m for m in ws.sent if m["event"] == "clear"]
    assert not clears, "echo cut Edwin off"
    assert not heard, "echo was taken as the other person speaking"
    # the person really talks over him (much louder, sustained) → he stops and listens
    await feed(line, -8, 0.4, 3)
    assert [m for m in ws.sent if m["event"] == "clear"], "a real interruption should stop him"
    assert line.utt_started_playing
    await feed(line, -62, 0.9, 2)
    await asyncio.sleep(0.05)
    assert heard, "their words were captured"
    # not talking: normal speech is picked up quickly
    heard.clear()
    line.play_until = 0
    await feed(line, -30, 0.5, 4)
    await feed(line, -62, 0.9, 2)
    await asyncio.sleep(0.05)
    assert heard and not line.utt_started_playing

    # echo text filter
    line.said = [(time.time(), "Hi, this is Sam's AI assistant. I'd like a table for three at seven tonight, please.")]
    line.utt_started_playing = True
    assert line.is_echo("a table for three at seven tonight please")
    assert line.is_echo("This is Sam's AI assistant.")
    assert not line.is_echo("Sorry, we're fully booked at seven.")
    assert not line.is_echo("Yes")
    line.said.append((time.time(), "Shall I go ahead and send it?"))
    assert not line.is_echo("Yes, go ahead.") and not line.is_echo("No, don't go ahead with it")
    line.utt_started_playing = False
    assert line.is_echo("Hi this is Sam's AI assistant I'd like a table for three")
    assert not line.is_echo("for three")                      # short, after he finished: a real reply
    assert not line.is_echo("Seven works, what name is it under?")

    # end to end: an echoed sentence is dropped — not written as the restaurant, not answered, nothing cancelled
    line2 = CallLine(e.phone, c)
    line2.said = list(line.said)
    line2.utt_started_playing = True
    e.stt.__dict__["available"] = True
    e.stt.transcribe = lambda audio, names=None: "I'd like a table for three at seven tonight"
    answered = []

    async def respond(text):
        answered.append(text)
    line2.respond = respond
    busy = asyncio.create_task(asyncio.sleep(5))
    line2.busy = busy
    before = len(c.transcript)
    await line2.on_utterance(np.zeros(8000, np.float32))
    assert len(c.transcript) == before and not answered and not busy.cancelled()
    # a genuine reply goes through
    e.stt.transcribe = lambda audio, names=None: "We're full at seven, but eight is free."
    line2.utt_started_playing = False
    await line2.on_utterance(np.zeros(8000, np.float32))
    await asyncio.sleep(0.1)
    assert c.transcript[-1] == ("The restaurant", "We're full at seven, but eight is free.") and answered
    busy.cancel()
    print("phone echo: all checks passed")

asyncio.run(main())
