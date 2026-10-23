"""Unit tests for the pieces that don't need the network."""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("EDWIN_DATA_DIR", tempfile.mkdtemp())


def test_wake_word():
    from edwin.voice.pipeline import wake_match
    assert wake_match("Edwin, what's the weather?", "edwin") == (True, "what's the weather")
    assert wake_match("hey edwin turn on the lights", "edwin")[0]
    assert wake_match("what time is it, Edwin?", "edwin") == (True, "what time is it")
    assert not wake_match("I talked to Edwina yesterday", "edwin")[0]
    assert not wake_match("the quick brown fox jumped over the lazy dog and edwin said hi to everyone there", "edwin")[0]


def test_speakable():
    from edwin.voice.tts import speakable
    out = speakable("**Done.** See [the docs](https://x.com) — it's 72°F and 40% rain. `code` 🚀 $1,200")
    assert "https" not in out and "*" not in out and "degrees" in out and "percent" in out and "dollars" in out


def test_speech_stream_stops_at_divider():
    from edwin.voice.tts import SpeechStream

    class Hub:
        def __init__(self): self.events = []
        async def emit(self, e, **kw): self.events.append(e)

    class TTS:
        provider = "browser"
        async def synth(self, t): return None

    class E: pass
    e = E(); e.hub = Hub(); e.tts = TTS()

    async def run():
        s = SpeechStream(e, "c1")
        for chunk in ["Good evening", ", sir. The forecast is mild. ", "Rain arrives at 4.", "\n---\n| a | b |\n", "more detail."]:
            await s.feed(chunk)
        await s.flush()
        await asyncio.sleep(0.1)
        return [x["text"] for x in e.hub.events if x["type"] == "speak_text"]
    spoken = asyncio.run(run())
    assert spoken[0].startswith("Good evening, sir"), spoken
    assert any("Rain arrives at 4" in x for x in spoken), spoken
    assert not any("detail" in x or "|" in x for x in spoken), spoken


def test_schedule_parse():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from edwin.tools.scheduler import parse_time
    tz = ZoneInfo("America/New_York")
    assert abs(parse_time("in 10 minutes", tz) - (time.time() + 600)) < 2
    t = parse_time("15:30", tz)
    assert datetime.fromtimestamp(t, tz).strftime("%H:%M") == "15:30"
    assert parse_time("2026-12-25T09:00", tz) is not None
    from edwin.scheduler import next_run
    nr = next_run({"daily": "07:00", "days": ["mon"]}, time.time(), tz)
    assert datetime.fromtimestamp(nr, tz).weekday() == 0


def test_presence_math():
    from edwin.presence import haversine_m, rssi_to_m
    d = haversine_m(35.7, -78.6, 35.71, -78.6)
    assert 1100 < d < 1120
    assert rssi_to_m(-59, -59) == 1.0 and rssi_to_m(-75, -59) > 3


def test_speaker_engine_roundtrip():
    from edwin.voice.speaker import SpeakerEngine
    eng = SpeakerEngine(Path(os.environ["EDWIN_DATA_DIR"]) / "models")
    sr = 16000
    t = np.arange(sr * 3) / sr
    rng = np.random.default_rng(0)

    def voice(f0, formants):
        # crude vowel-ish signal: harmonic source shaped by formant peaks + jitter
        sig = sum(np.sin(2 * np.pi * f0 * k * t * (1 + 0.01 * np.sin(2 * np.pi * 5 * t))) / k for k in range(1, 30))
        spec = np.fft.rfft(sig)
        freqs = np.fft.rfftfreq(len(sig), 1 / sr)
        env = sum(np.exp(-((freqs - f) ** 2) / (2 * 120 ** 2)) for f in formants)
        out = np.fft.irfft(spec * (env + 0.02), len(sig))
        out = out * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) ** 2) + rng.normal(0, 0.002, len(sig))
        return (out / np.abs(out).max() * 0.5).astype(np.float32)

    a1, a2 = voice(110, [700, 1200, 2600]), voice(112, [680, 1180, 2550])
    b1 = voice(220, [400, 2200, 3000])
    ea1, ea2, eb1 = eng.embed(a1), eng.embed(a2), eng.embed(b1)
    assert ea1 is not None and eb1 is not None
    same, diff = float(ea1 @ ea2), float(ea1 @ eb1)
    print("backend", eng.backend, "same", round(same, 3), "diff", round(diff, 3))
    assert same > diff
    people = [{"id": 1, "name": "A", "embedding": SpeakerEngine.build_profile([ea1]).tobytes(), "samples": None},
              {"id": 2, "name": "B", "embedding": SpeakerEngine.build_profile([eb1]).tobytes(), "samples": None}]
    m = eng.identify(ea2, people, threshold=0.3)
    assert m.name == "A", m


def test_markdown_safe():
    import subprocess
    js = Path(__file__).resolve().parent.parent / "edwin" / "web" / "js" / "md.js"
    code = (f"import('{js.as_uri()}').then(m => {{ const o = m.md('<script>x</script> **b** [l](javascript:alert(1))'); "
            "console.log(o.includes('<script>') || o.includes('href=\"javascript') ? 'BAD' : 'OK'); })")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True)
    assert "OK" in out.stdout, out.stdout + out.stderr


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(name, "ok")
