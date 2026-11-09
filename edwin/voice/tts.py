"""Text-to-speech providers + a streaming sentence speaker.

Providers: edge (free Microsoft neural voices) · elevenlabs · openai · browser (the HUD speaks) · none.
The SpeechStream turns streaming model text into sentences and speaks them in order as they arrive,
so Edwin starts talking ~1 second after the model starts answering.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import TYPE_CHECKING, Awaitable, Callable

if TYPE_CHECKING:
    from ..app import Edwin

log = logging.getLogger("edwin.tts")

EDGE_VOICES = {
    "en-GB-RyanNeural": "Ryan — British male (default, butler)",
    "en-GB-ThomasNeural": "Thomas — British male, deeper",
    "en-GB-SoniaNeural": "Sonia — British female",
    "en-GB-LibbyNeural": "Libby — British female, bright",
    "en-US-GuyNeural": "Guy — American male",
    "en-US-AndrewNeural": "Andrew — American male, warm",
    "en-US-ChristopherNeural": "Christopher — American male, calm",
    "en-US-AriaNeural": "Aria — American female",
    "en-US-JennyNeural": "Jenny — American female",
    "en-AU-WilliamNeural": "William — Australian male",
    "en-IE-ConnorNeural": "Connor — Irish male",
}


def speakable(text: str) -> str:
    """Strip markdown/URLs/emoji so TTS sounds natural."""
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_#>|~]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", t)
    t = t.replace("&", " and ").replace("°F", " degrees").replace("°C", " degrees Celsius").replace("%", " percent")
    t = re.sub(r"\$(\d[\d,]*(?:\.\d+)?)", r"\1 dollars", t)
    return re.sub(r"\s+", " ", t).strip()


class TTS:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.error = ""

    @property
    def provider(self) -> str:
        return self.edwin.settings.tts_provider

    async def synth(self, text: str, language: str = "") -> tuple[bytes, str] | None:
        """Returns (audio bytes, mime) or None if the browser should speak instead. language (e.g. "Spanish") picks
        a native Edge voice for phone calls in that language; ElevenLabs/OpenAI voices speak it as they are."""
        s = self.edwin.settings
        lang_voice = ""
        if language:
            from ..phone import language_voice
            lang_voice = language_voice(language)
        p = self.provider
        text = text.strip()
        if not text or p in ("browser", "none"):
            return None
        try:
            if p == "edge":
                import edge_tts
                com = edge_tts.Communicate(text, lang_voice or s.tts_voice or "en-GB-RyanNeural", rate=s.tts_rate or "+0%",
                                           pitch=s.tts_pitch or "+0Hz")
                buf = bytearray()
                async for chunk in com.stream():
                    if chunk["type"] == "audio":
                        buf.extend(chunk["data"])
                return (bytes(buf), "audio/mpeg") if buf else None
            if p == "elevenlabs" and s.elevenlabs_api_key and s.elevenlabs_voice_id:
                r = await self.edwin.http.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{s.elevenlabs_voice_id}",
                    params={"output_format": "mp3_44100_128"},
                    headers={"xi-api-key": s.elevenlabs_api_key},
                    json={"text": text, "model_id": "eleven_flash_v2_5"}, timeout=30)
                r.raise_for_status()
                return r.content, "audio/mpeg"
            if p == "openai" and s.openai_api_key:
                r = await self.edwin.http.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": f"Bearer {s.openai_api_key}"},
                    json={"model": "gpt-4o-mini-tts", "voice": s.openai_tts_voice or "onyx", "input": text,
                          "response_format": "mp3",
                          "instructions": "Speak like a composed, dry-witted British butler. Brisk and clear."},
                    timeout=30)
                r.raise_for_status()
                return r.content, "audio/mpeg"
        except Exception as ex:
            self.error = f"{p} TTS failed: {ex}"
            log.warning(self.error)
        return None  # falls back to browser speech


SENTENCE_END = re.compile(r"(.+?[.!?…:;])(\s+|$)|(.+?\n)", re.S)


class SpeechStream:
    """Feed streaming text; speaks complete sentences in order to one client."""

    def __init__(self, edwin: "Edwin", client_id: str, turn: str = ""):
        self.edwin = edwin
        self.client_id = client_id
        self.turn = turn
        self.buf = ""
        self.stopped = False       # reached the display-only section (after '---' or a code block)
        self.cancelled = False
        self.queue: asyncio.Queue = asyncio.Queue()
        self.seq = 0
        self._worker = asyncio.create_task(self._run())
        self.first = True

    async def feed(self, delta: str) -> None:
        if self.stopped or self.cancelled:
            return
        self.buf += delta
        # Anything after a '---' line or a code fence is for the screen only.
        for marker in ("\n---", "```"):
            i = self.buf.find(marker)
            if i >= 0 and (marker != "\n---" or self.buf[i + 4: i + 5] in ("", "\n", " ", "-")):
                head = self.buf[:i]
                self.buf = ""
                self.stopped = True
                if head.strip():
                    await self._enqueue(head)
                return
        while True:
            m = SENTENCE_END.match(self.buf)
            if not m:
                break
            sent = m.group(1) or m.group(3)
            # Keep very short fragments together ("Mr." / "3.")
            if len(sent.strip()) < 12 and m.end() < len(self.buf) and not self.first:
                nxt = SENTENCE_END.match(self.buf, m.end())
                if not nxt:
                    break
                sent = self.buf[: nxt.end()]
                self.buf = self.buf[nxt.end():]
            else:
                self.buf = self.buf[m.end():]
            await self._enqueue(sent)

    async def flush(self) -> None:
        if self.buf.strip() and not self.stopped and not self.cancelled:
            await self._enqueue(self.buf)
        self.buf = ""
        await self.queue.put(None)

    def cancel(self) -> None:
        self.cancelled = True
        self._worker.cancel()

    async def _enqueue(self, text: str) -> None:
        t = speakable(text)
        if t:
            try:
                self.edwin.voice.record_spoken(self.client_id, t)
            except Exception:
                pass
            self.first = False
            await self.queue.put(t)

    async def _run(self) -> None:
        tts = self.edwin.tts
        try:
            while True:
                text = await self.queue.get()
                if text is None:
                    break
                # Synthesis of sentence N+1 overlaps playback of sentence N on the client.
                res = await tts.synth(text)
                self.seq += 1
                if res:
                    audio, mime = res
                    await self.edwin.hub.emit({"type": "audio", "turn": self.turn, "seq": self.seq, "text": text,
                                               "mime": mime, "data": base64.b64encode(audio).decode()},
                                              client_id=self.client_id)
                elif tts.provider != "none":
                    await self.edwin.hub.emit({"type": "speak_text", "turn": self.turn, "seq": self.seq,
                                               "text": text}, client_id=self.client_id)
            await self.edwin.hub.emit({"type": "speech_end", "turn": self.turn}, client_id=self.client_id)
        except asyncio.CancelledError:
            pass


async def say(edwin: "Edwin", client_id: str | None, text: str) -> None:
    """Speak a short fixed line (acknowledgements, notifications)."""
    targets = [client_id] if client_id else [c.id for c in edwin.hub.clients.values() if c.kind == "hud" and c.voice_out]
    for cid in targets:
        s = SpeechStream(edwin, cid, turn="say")
        await s.feed(text + " ")
        await s.flush()
