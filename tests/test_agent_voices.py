"""Each agent can have its own voice (ElevenLabs voice ID, Microsoft or OpenAI voice name), used whenever that agent
speaks: on the HUD, on its own page and on phone calls. Blank = the normal voice from Settings → Voice."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

from edwin.app import Edwin  # noqa: E402
from edwin.config import update_settings  # noqa: E402
from edwin.modes import clean  # noqa: E402
from edwin.voice.tts import SpeechStream  # noqa: E402


class FakeResp:
    content = b"mp3"

    def raise_for_status(self):
        pass


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()

    # ── cleaning: only known engines, only sane IDs ──
    c = clean({"name": "Coding", "voices": {"elevenlabs": " JBFqnCBsd6RMkjVDRZzb ", "edge": "en-US-GuyNeural",
                                             "bogus": "x", "openai": "<script>"}})
    assert c["voices"] == {"elevenlabs": "JBFqnCBsd6RMkjVDRZzb", "edge": "en-US-GuyNeural"}, c
    assert "voices" not in clean({"name": "Home", "voices": {"elevenlabs": ""}})

    # ── saved with the modes, resolved for the engine in use ──
    modes = [dict(m) for m in e.modes.all()]
    for m in modes:
        if m["name"] == "Coding":
            m["voices"] = {"elevenlabs": "forgeVoice123", "edge": "en-US-GuyNeural"}
    e.modes.save_all(modes)
    forge = e.modes.get("Coding")
    e.apply_settings({"tts_provider": "elevenlabs", "elevenlabs_api_key": "k", "elevenlabs_voice_id": "edwinVoice"})
    assert e.modes.voice(forge) == "forgeVoice123"
    assert e.modes.voice(e.modes.get("Business")) == "" and e.modes.voice(None) == ""
    e.modes.set_active(owner, "Coding")
    assert e.modes.voice_for(owner, "main") == "forgeVoice123"
    e.apply_settings({"tts_provider": "openai"})
    assert e.modes.voice_for(owner, "main") == ""          # no OpenAI voice set for Forge → normal voice
    e.apply_settings({"tts_provider": "elevenlabs"})

    # an agent's own page / Discord channel uses that agent's voice, whatever is active on the HUD
    e.modes.set_active(owner, "")
    e.modes.set_channel_agent("agent-forge", forge)
    assert e.modes.voice_for(owner, "agent-forge") == "forgeVoice123"
    assert e.modes.voice_for(owner, "main") == ""

    # ── synthesis calls ElevenLabs with the agent's voice, or the normal one ──
    urls = []

    async def post(url, **kw):
        urls.append(url)
        return FakeResp()
    e.http.post = post
    assert (await e.tts.synth("Hi", voice="forgeVoice123"))[0] == b"mp3"
    await e.tts.synth("Hi")
    assert urls[0].endswith("/forgeVoice123") and urls[1].endswith("/edwinVoice"), urls

    # ── a speech stream carries the voice through to every sentence ──
    urls.clear()
    s = SpeechStream(e, "hud-1", voice="forgeVoice123")
    await s.feed("Running the tests now. All green.")
    await s.flush()
    await s._worker
    assert urls and all(u.endswith("/forgeVoice123") for u in urls), urls

    # ── ElevenLabs: steady settings, and each sentence gets the one before it as context ──
    bodies = []

    async def post2(url, **kw):
        bodies.append(kw["json"])
        return FakeResp()
    e.http.post = post2
    s = SpeechStream(e, "hud-1")
    await s.feed("Good evening, sir. The suit is ready.")
    await s.flush()
    await s._worker
    assert len(bodies) == 2, bodies
    assert "previous_text" not in bodies[0] and bodies[1]["previous_text"] == "Good evening, sir.", bodies
    vs = bodies[0]["voice_settings"]
    assert bodies[0]["model_id"] == "eleven_turbo_v2_5" and vs["stability"] == 0.6 and vs["style"] == 0.0, bodies[0]
    e.apply_settings({"elevenlabs_model": "nope", "elevenlabs_stability": 7})
    from edwin.voice.tts import eleven_body
    b = eleven_body(e.settings, "x")
    assert b["model_id"] == "eleven_turbo_v2_5" and b["voice_settings"]["stability"] == 1.0, b
    print("agent voices OK")


asyncio.run(main())
