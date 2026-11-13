"""Phone calls: Edwin calls businesses for you, calls your phone (reminders), and answers when you call him.

Telephony runs through SignalWire (cheapest) or Twilio — both speak the same "TwiML/cXML" call instructions and
media-stream protocol, so one engine serves both. Audio flows as 8 kHz μ-law over a WebSocket ("media stream"):

  caller audio → voice-activity detection → Whisper (on the Edwin machine) → Claude (or the local model)
               → Edwin's voice (TTS) → μ-law → back down the phone line

Call kinds:
  owner   You (reminder call, "call me", or you ringing Edwin's number from an allowed phone): the full Edwin with
          all his tools; approvals are asked and answered by voice.
  task    Edwin calls a business for you with a brief (e.g. book a table). Short, polite, discloses he's an AI,
          never commits you to anything outside the brief, reports back when done.
  guest   Someone else calls Edwin's number: he takes a message and passes it on.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from xml.sax.saxutils import escape as xesc

import numpy as np

from .voice.tts import SpeechStream

if TYPE_CHECKING:
    from .app import Edwin
    from .people import Person

log = logging.getLogger("edwin.phone")

FRAME = 160            # 20 ms of 8 kHz μ-law
YES = re.compile(r"^\W*(yes|yeah|yep|yup|sure|correct|go ahead|do it|please do|confirm(ed)?|affirmative|ok(ay)?|absolutely)\b", re.I)
NO = re.compile(r"^\W*(no|nope|don'?t|do not|cancel|stop|negative|hold off|not now)\b", re.I)


# ── G.711 μ-law (Python 3.13 removed audioop) ────────────────────────────────────────────────────────────
_BIAS, _CLIP = 0x84, 32635
_DECODE = None


def ulaw_decode(data: bytes) -> np.ndarray:
    """μ-law bytes → float32 in [-1, 1] at 8 kHz."""
    global _DECODE
    if _DECODE is None:
        u = ~np.arange(256, dtype=np.int32) & 0xFF
        sign, exp, man = u & 0x80, (u >> 4) & 0x07, u & 0x0F
        mag = (((man << 3) + _BIAS) << exp) - _BIAS
        _DECODE = (np.where(sign, -mag, mag) / 32768.0).astype(np.float32)
    return _DECODE[np.frombuffer(data, dtype=np.uint8)]


def ulaw_encode(x: np.ndarray) -> bytes:
    """float32 [-1, 1] → μ-law bytes."""
    s = np.clip(np.asarray(x, dtype=np.float32) * 32768.0, -32768, 32767).astype(np.int32)
    sign = np.where(s < 0, 0x80, 0)
    mag = np.minimum(np.abs(s), _CLIP) + _BIAS
    exp = np.clip(np.floor(np.log2(mag)).astype(np.int32) - 7, 0, 7)
    man = (mag >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | man) & 0xFF).astype(np.uint8).tobytes()


def _resample(x: np.ndarray, a: int, b: int) -> np.ndarray:
    from .voice.audio import resample
    return resample(x, a, b)


# ── numbers ────────────────────────────────────────────────────────────────────────────────────────────
def normalize_number(n: str, default_country: str = "1") -> str:
    """'(919) 555-0134' → '+19195550134'. Returns '' if it isn't a usable phone number."""
    n = (n or "").strip()
    plus = n.startswith("+")
    d = re.sub(r"\D", "", n)
    if not d:
        return ""
    if plus:
        return "+" + d
    if len(d) == 10 and default_country == "1":
        return "+1" + d
    if len(d) == 11 and d.startswith("1"):
        return "+" + d
    return "+" + d if len(d) > 10 else ""


LANGUAGES = {   # name → (Whisper code, Edge voice). Edwin speaks these on calls to businesses; the HUD shows English.
    "english": ("en", ""), "spanish": ("es", "es-MX-JorgeNeural"), "french": ("fr", "fr-FR-HenriNeural"),
    "german": ("de", "de-DE-ConradNeural"), "italian": ("it", "it-IT-DiegoNeural"),
    "portuguese": ("pt", "pt-BR-AntonioNeural"), "chinese": ("zh", "zh-CN-YunxiNeural"),
    "mandarin": ("zh", "zh-CN-YunxiNeural"), "cantonese": ("zh", "zh-HK-WanLungNeural"),
    "japanese": ("ja", "ja-JP-KeitaNeural"), "korean": ("ko", "ko-KR-InJoonNeural"),
    "vietnamese": ("vi", "vi-VN-NamMinhNeural"), "arabic": ("ar", "ar-SA-HamedNeural"),
    "hindi": ("hi", "hi-IN-MadhurNeural"), "russian": ("ru", "ru-RU-DmitryNeural"),
    "tagalog": ("tl", "fil-PH-AngeloNeural"), "polish": ("pl", "pl-PL-MarekNeural"),
    "dutch": ("nl", "nl-NL-MaartenNeural"), "greek": ("el", "el-GR-NestorasNeural"),
    "turkish": ("tr", "tr-TR-AhmetNeural"), "haitian creole": ("ht", ""), "ukrainian": ("uk", "uk-UA-OstapNeural"),
}


def language_code(name: str) -> str:
    n = (name or "").strip().lower()
    if not n:
        return ""
    if n in LANGUAGES:
        return LANGUAGES[n][0]
    return n if len(n) == 2 else ""


def language_voice(name: str) -> str:
    return LANGUAGES.get((name or "").strip().lower(), ("", ""))[1]


def blocked_reason(e164: str, allow_international: bool) -> str:
    """Numbers Edwin must never dial on his own ('' = fine). Emergency/service codes are too short to pass."""
    d = e164.lstrip("+")
    if not e164 or len(d) < 10:
        return "That isn't a complete phone number (emergency and service codes can't be dialed by Edwin)."
    if d.startswith("1") and len(d) == 11:
        if d[1:4] in ("900", "976"):
            return "Premium-rate numbers are blocked."
        return ""
    if not allow_international:
        return "International calls are switched off (Settings → Integrations → Phone calls → Allow international)."
    return ""


# ── provider (Twilio-compatible REST) ──────────────────────────────────────────────────────────────────
class Provider:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    @property
    def s(self):
        return self.edwin.settings

    def base(self) -> str:
        if (self.s.phone_provider or "signalwire") == "twilio":
            return f"https://api.twilio.com/2010-04-01/Accounts/{self.s.phone_account_sid}"
        space = (self.s.signalwire_space or "").replace("https://", "").strip("/")
        return f"https://{space}/api/laml/2010-04-01/Accounts/{self.s.phone_account_sid}"

    async def _req(self, method: str, path: str, data: dict | None = None) -> dict:
        if not self.s.phone_account_sid or not self.s.phone_auth_token:
            raise RuntimeError("Add the Account SID / Project ID and token in Settings → Integrations → Phone calls.")
        r = await self.edwin.http.request(method, self.base() + path, data=data, timeout=20,
                                          auth=(self.s.phone_account_sid, self.s.phone_auth_token))
        if r.status_code >= 400:
            raise RuntimeError(f"{(self.s.phone_provider or 'signalwire').title()} {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else {}

    async def create_call(self, to: str, twiml_url: str, status_url: str, time_limit: int) -> str:
        # A dict (repeated keys as lists): httpx form-encodes it. A list of pairs would be sent as a raw body.
        data = {"To": to, "From": self.s.phone_number, "Url": twiml_url, "Method": "POST",
                "StatusCallback": status_url, "StatusCallbackMethod": "POST", "Timeout": "30",
                "TimeLimit": str(time_limit),
                "StatusCallbackEvent": ["initiated", "ringing", "answered", "completed"]}
        d = await self._req("POST", "/Calls.json", data)
        return d.get("sid", "")

    async def hangup(self, call_sid: str) -> None:
        await self._req("POST", f"/Calls/{call_sid}.json", {"Status": "completed"})

    async def redirect(self, call_sid: str, twiml: str) -> None:
        """Replace what a live call is doing (e.g. stop Edwin's stream and put the caller through to you)."""
        await self._req("POST", f"/Calls/{call_sid}.json", {"Twiml": twiml})

    async def send_sms(self, to: str, body: str) -> str:
        d = await self._req("POST", "/Messages.json", {"To": to, "From": self.s.phone_number, "Body": body})
        return d.get("sid", "")


def twilio_signature_ok(auth_token: str, url: str, params: dict, signature: str) -> bool:
    """X-Twilio-Signature: base64(HMAC-SHA1(url + sorted key+value pairs))."""
    if not signature:
        return False
    s = url + "".join(k + params[k] for k in sorted(params))
    mac = hmac.new(auth_token.encode(), s.encode(), hashlib.sha1).digest()
    return hmac.compare_digest(base64.b64encode(mac).decode(), signature)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════
@dataclass
class Call:
    id: str
    kind: str                     # owner | person | task | guest
    number: str                   # the other party
    name: str = ""
    direction: str = "outbound"
    task: str = ""                # brief for task calls
    opener: str = ""              # first thing Edwin says (owner/reminder calls)
    sid: str = ""                 # provider call SID
    state: str = "dialing"
    started: float = field(default_factory=time.time)
    answered: float = 0.0
    transcript: list = field(default_factory=list)   # [(who, text)]
    summary: str = ""
    outcome: str = ""
    needs_decision: bool = False
    ended: bool = False
    verified: bool = False        # caller proved who they are (PIN / voice / caller ID), or no check needed
    person_id: int | None = None  # who's on the line (owner or a person with an access profile)
    verify: str = ""              # caller_id | pin | voice | voice_or_pin
    voice_tries: int = 0
    awaiting_confirm: str = ""    # pending approval id answered by voice
    ws: Any = None
    stream_sid: str = ""
    marks: set = field(default_factory=set)          # audio sent but not yet played (by mark name)
    history: list = field(default_factory=list)     # task/guest model conversation
    session: str = ""
    language: str = ""            # task calls in another language ("Spanish"): Edwin speaks it, the HUD shows English
    translations: dict = field(default_factory=dict)  # transcript index → English
    screening: bool = False       # an unknown caller: the HUD shows Pick up / Take a message / Block
    transferred: bool = False     # put through to the owner's phone (Edwin has left the call)

    def public(self) -> dict:
        start = max(0, len(self.transcript) - 12)
        lines = [[w, t, self.translations.get(start + i, "")] for i, (w, t) in enumerate(self.transcript[start:])]
        return {"id": self.id, "kind": self.kind, "number": self.number, "name": self.name, "state": self.state,
                "direction": self.direction, "task": self.task[:300], "summary": self.summary,
                "outcome": self.outcome, "needs_decision": self.needs_decision, "language": self.language,
                "screening": self.screening and not self.ended and not self.transferred,
                "transferred": self.transferred,
                "transcript": lines, "seconds": int(time.time() - (self.answered or self.started))}


class PhoneSpeech(SpeechStream):
    """SpeechStream that speaks down the phone line instead of to a HUD."""

    def __init__(self, edwin: "Edwin", call: Call, line: "CallLine", voice: str = ""):
        self.call, self.line = call, line
        super().__init__(edwin, client_id=f"phone:{call.id}", turn="phone", voice=voice)

    async def _run(self) -> None:
        tts = self.edwin.tts
        try:
            while True:
                text = await self.queue.get()
                if text is None:
                    break
                await self.line.say_now(text, tts, voice=self.voice,
                                        context=self.said if tts.provider == "elevenlabs" else "")
                self.said = (self.said + " " + text).strip()[-600:]
        except asyncio.CancelledError:
            pass


class CallLine:
    """One live media stream: listens, transcribes, thinks, speaks."""

    def __init__(self, phone: "Phone", call: Call):
        self.phone, self.call, self.e = phone, call, phone.edwin
        self.noise = -55.0
        self.speaking = False
        self.loud = 0
        self.silence = 0
        self.buf: list[np.ndarray] = []
        self.pre: list[np.ndarray] = []
        self.busy: asyncio.Task | None = None
        self.speech: PhoneSpeech | None = None
        self.last_heard = time.time()
        self.send_lock = asyncio.Lock()
        # echo handling: Edwin's own voice often comes back down the line (speakerphone, line echo)
        self.play_until = 0.0          # when the audio we've sent should finish playing
        self.win: list[float] = []      # line loudness during the current learning window
        self.windows: list[float] = []  # echo measured at the start of each recent reply (dB)
        self.play_start = 0.0
        self.utt_started_playing = False
        self.said: list[tuple[float, str]] = []   # what Edwin said recently (for the echo filter)

    # ── sending audio ──
    async def send_audio(self, x8k: np.ndarray, mark: str) -> None:
        ws, c = self.call.ws, self.call
        if not ws or c.ended:
            return
        data = ulaw_encode(x8k)
        now = time.time()
        if not self.playing(tail=0.6):
            self.play_start = now          # he starts talking: the next moment teaches us this line's echo
        self.play_until = max(self.play_until, now) + len(x8k) / 8000
        async with self.send_lock:
            for i in range(0, len(data), FRAME * 25):     # 0.5 s per message
                await ws.send_text(json.dumps({"event": "media", "streamSid": c.stream_sid,
                                               "media": {"payload": base64.b64encode(data[i:i + FRAME * 25]).decode()}}))
            name = f"{mark}-{uuid.uuid4().hex[:8]}"
            c.marks.add(name)
            await ws.send_text(json.dumps({"event": "mark", "streamSid": c.stream_sid, "mark": {"name": name}}))
        # pace roughly with playback so barge-in has something to interrupt
        await asyncio.sleep(max(0.0, len(x8k) / 8000 - 0.25))

    async def say_now(self, text: str, tts=None, voice: str = "", context: str = "") -> None:
        tts = tts or self.e.tts
        kw = {k: v for k, v in (("language", self.call.language), ("voice", voice), ("context", context)) if v}
        res = await tts.synth(text, **kw)
        if not res:
            return
        from .voice.audio import decode_any
        x16 = await asyncio.to_thread(decode_any, res[0])
        x8 = _resample(x16, 16000, 8000)
        self.call.transcript.append(("Edwin", text))
        self.phone.translate_line(self.call, len(self.call.transcript) - 1)
        self.said = [x for x in self.said if time.time() - x[0] < 30] + [(time.time(), text)]
        self.phone.update(self.call)
        await self.send_audio(x8, "s")

    async def say(self, text: str) -> None:
        """Speak a full reply (sentence by sentence, so the first words start quickly)."""
        sp = PhoneSpeech(self.e, self.call, self)
        self.speech = sp
        await sp.feed(text + " ")
        await sp.flush()
        try:
            await sp._worker
        except asyncio.CancelledError:
            pass

    async def clear(self) -> None:
        c = self.call
        if self.speech:
            self.speech.cancel()
        if c.ws and c.stream_sid:
            try:
                await c.ws.send_text(json.dumps({"event": "clear", "streamSid": c.stream_sid}))
            except Exception:
                pass
        c.marks.clear()        # late "played" notices for the cleared audio are ignored
        self.play_until = time.time()

    def echo_level(self) -> float:
        """How loud Edwin's own voice comes back on this line. Measured at the start of each reply (when the line
        carries only his echo); the middle of the last few measurements, so one spoilt by the caller talking at that
        moment doesn't matter. Until we've measured, assume a strong echo."""
        if not self.windows:
            return self.noise + 18
        if len(self.windows) < 3:
            return min(self.windows)          # too few to outvote a spoilt one: stay interruptible
        return float(np.median(self.windows[-5:]))

    def playing(self, tail: float = 0.35) -> bool:
        """Is Edwin's voice (or its echo) on the line right now? (audio still playing by our clock, or not yet
        confirmed as played by the phone company)"""
        return time.time() < self.play_until + tail or bool(self.call.marks)

    def is_echo(self, text: str) -> bool:
        """Did we just hear Edwin's own words come back down the line? True only when what we heard repeats a stretch
        of something Edwin said, word for word and in order — a reply like "yes, go ahead" (new words) never is."""
        import difflib
        words = re.findall(r"[a-z0-9']+", text.lower())
        recent = [re.findall(r"[a-z0-9']+", t.lower()) for ts, t in self.said if time.time() - ts < 20]
        if not words or not recent:
            return False
        cover = 0.0
        for said in recent:
            sm = difflib.SequenceMatcher(None, words, said, autojunk=False)
            cover = max(cover, sum(b.size for b in sm.get_matching_blocks()) / len(words))
        if self.utt_started_playing:          # heard while Edwin was talking
            return len(words) >= 3 and cover >= 0.75
        return len(words) >= 5 and cover >= 0.9

    # ── receiving audio ──
    async def on_media(self, payload: str) -> None:
        f = ulaw_decode(base64.b64decode(payload))
        db = 10 * np.log10(float(np.mean(f * f)) + 1e-10)
        playing = self.playing()
        if not self.speaking and not playing:        # the noise floor is learned only while nobody talks
            self.noise = db * 0.05 + self.noise * 0.95 if db > self.noise else db * 0.3 + self.noise * 0.7
        thresh = max(self.noise + 10, -48)
        now = time.time()
        if not self.speaking and playing and now - self.play_start < 0.8:
            # learning window: the first moment of each reply is (almost always) just our echo
            self.win.append(db)
            self.pre.append(f)
            self.pre = self.pre[-40:]                # keep it: someone may have started talking
            self.loud = 0
            return
        if len(self.win) >= 15:                      # window over: one more measurement of this line's echo
            self.windows.append(float(np.percentile(self.win, 85)))
            del self.windows[:-9]
        self.win = []
        if not self.speaking:
            self.pre.append(f)
            self.pre = self.pre[-40:]
            # While Edwin talks, his own echo comes back: only clearly louder, sustained speech is an interruption.
            need, level = (12, max(thresh, self.echo_level() + 8)) if playing else (4, thresh)
            self.loud = self.loud + 1 if db > level else 0
            if self.loud >= need:                    # 80 ms of speech (240 ms over the echo while he talks)
                self.speaking, self.silence, self.buf, self.pre = True, 0, self.pre[:], []
                self.utt_started_playing = playing
                if playing and (self.call.marks or (self.speech and not self.speech.cancelled
                                                    and not self.speech._worker.done())):
                    await self.clear()               # they talked over Edwin: stop and listen
        else:
            self.buf.append(f)
            self.silence = self.silence + 1 if db < self.noise + 6 else 0
            if self.silence >= 35 or len(self.buf) > 50 * 20:     # 0.7 s pause (or 20 s)
                frames, self.buf, self.speaking, self.loud = self.buf, [], False, 0
                if len(frames) - self.silence >= 12:              # ≥ 0.24 s of voice
                    audio = np.concatenate(frames)
                    self.last_heard = time.time()
                    asyncio.create_task(self.on_utterance(audio))

    async def on_utterance(self, x8: np.ndarray) -> None:
        e, c = self.e, self.call
        x16 = _resample(x8, 8000, 16000)
        if c.kind in ("owner", "person") and not c.verified and c.verify in ("voice", "voice_or_pin"):
            if self.busy and not self.busy.done():
                return
            self.busy = asyncio.create_task(self.voice_check(x16))
            return
        if not e.stt.available:
            return
        try:
            lang = language_code(c.language)
            text = (await asyncio.to_thread(e.stt.transcribe, x16, [e.settings.assistant_name], lang)
                    if lang and lang != "en" else
                    await asyncio.to_thread(e.stt.transcribe, x16, [e.settings.assistant_name])).strip()
        except Exception as ex:
            log.warning("phone STT failed: %s", ex)
            return
        if not text or re.fullmatch(r"[\W_]*(thank you|thanks for watching|you)?[\W_]*", text, re.I) and len(text) < 4:
            return
        if self.is_echo(text):
            log.info("phone: ignored our own echo: %r", text[:80])
            return
        c.transcript.append((c.name or "Caller", text))
        self.phone.translate_line(c, len(c.transcript) - 1)
        self.phone.update(c)
        if c.awaiting_confirm:                        # an approval asked by voice
            if YES.match(text) or NO.match(text):
                e.hub.resolve_confirm(c.awaiting_confirm, bool(YES.match(text)))
                c.awaiting_confirm = ""
                return
        if self.busy and not self.busy.done():
            if c.kind == "owner":
                e.agent.cancel(c.session)             # newest request wins, as in the HUD
            else:
                self.busy.cancel()
            await asyncio.sleep(0.05)
        self.busy = asyncio.create_task(self.respond(text))

    # ── thinking ──
    async def respond(self, text: str) -> None:
        c = self.call
        try:
            if c.kind in ("owner", "person"):
                await self._respond_owner(text)
            elif c.kind == "guest" and await self._try_pin_login(text):
                return
            else:
                await self._respond_brief(text)
        except asyncio.CancelledError:
            pass
        except Exception as ex:
            log.exception("phone respond")
            await self.say("Apologies, I've lost my train of thought. Could you say that again?")
            log.warning("phone respond error: %s", ex)

    def _person(self):
        e, c = self.e, self.call
        if c.kind == "owner" or c.person_id is None:
            return e.people.owner()
        row = e.people.get(c.person_id)
        return e.people.as_person(row) if row else e.people.owner()

    def _pin_matches(self, text: str) -> bool:
        """The PIN for whoever this call is meant to be (the owner's from settings, a person's from their profile)."""
        e, c, s = self.e, self.call, self.e.settings
        d = re.sub(r"\D", "", text)
        if c.kind == "owner":
            return bool(s.phone_pin) and d.endswith(re.sub(r"\D", "", s.phone_pin))
        hit = e.access.person_for_pin(d)
        return bool(hit and hit["id"] == c.person_id)

    async def _welcome(self) -> None:
        p = self._person()
        await self.say(f"Thank you, {p.honorific or (p.name.split()[0] if p.role != 'owner' else 'sir')}. "
                       "How can I help?")

    async def _respond_owner(self, text: str) -> None:
        e, c, s = self.e, self.call, self.e.settings
        if not c.verified:
            if c.verify in ("pin", "voice_or_pin", "") and self._pin_matches(text):
                c.verified = True
                await self._welcome()
            elif c.verify == "voice":
                await self.say("I couldn't confirm your voice, so I can't help on this call. Goodbye.")
                await self.phone.finish(c, outcome="not verified")
            else:
                await self.say("I'm sorry, that's not right. Please say your PIN, or key it in.")
            return
        person = self._person()
        sp = PhoneSpeech(e, c, self, voice=e.modes.voice_for(person, c.session))
        self.speech = sp

        async def on_text(delta: str) -> None:
            await sp.feed(delta)
        await e.agent.respond(c.session, text, person, source="phone", on_text=on_text)
        await sp.flush()
        try:
            await sp._worker
        except asyncio.CancelledError:
            pass

    async def _try_pin_login(self, text: str) -> bool:
        """Someone calling from an unknown number gives a PIN: they become that person (or the owner)."""
        e, c, s = self.e, self.call, self.e.settings
        d = re.sub(r"\D", "", text)
        if len(d) < 4:
            return False
        if s.phone_pin and d.endswith(re.sub(r"\D", "", s.phone_pin)):
            c.kind, c.person_id, c.name, c.verified = "owner", None, e.people.owner().name, True
        else:
            hit = e.access.person_for_pin(d)
            if not hit:
                return False
            c.kind, c.person_id, c.name, c.verified = "person", hit["id"], hit["name"], True
        c.history = []
        self.phone.update(c)
        e.db.log("phone_login", {"call": c.id, "number": c.number, "as": c.name})
        await self._welcome()
        return True

    async def voice_check(self, x16: np.ndarray) -> None:
        """Verify the caller by voiceprint (People & voices). Phone audio is lower quality than a microphone, so the
        bar is set by phone_voice_threshold; 'voice_or_pin' falls back to the PIN."""
        e, c = self.e, self.call
        pid = c.person_id if c.kind == "person" else e.people.owner().id
        score = await asyncio.to_thread(e.people.voice_score, pid, x16) if pid else None
        c.voice_tries += 1
        if score is not None and score >= float(e.settings.phone_voice_threshold or 0.45):
            c.verified = True
            e.db.log("phone_voice", {"call": c.id, "as": c.name, "score": round(score, 3)})
            await self._welcome()
            return
        if score is None and c.voice_tries == 1:
            await self.say("I didn't catch enough of that. Please say a full sentence, for example: "
                           "this is me, calling for my assistant.")
            return
        if c.verify == "voice_or_pin":
            await self.say("I'm not sure it's you from your voice alone. Please say your PIN, or key it in.")
            c.verify = "pin"
        elif c.voice_tries >= 2:
            await self.say("I'm sorry, I couldn't recognise your voice, so I can't help on this call. Goodbye.")
            await self.phone.finish(c, outcome="not verified")
        else:
            await self.say("I didn't quite recognise you. Please say another sentence.")

    async def _respond_brief(self, text: str) -> None:
        """Task and guest calls: a short, fast, tool-light conversation."""
        e, c = self.e, self.call
        if text:
            c.history.append({"role": "user", "content": text})
        reply, end = await self.phone.brief_reply(c)
        if reply:
            c.history.append({"role": "assistant", "content": reply})
            await self.say(reply)
        if end is not None:
            await self.phone.finish(c, **end)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════
NOTES_SCHEMA = """
CREATE TABLE IF NOT EXISTS call_notes(
  id INTEGER PRIMARY KEY, ts REAL, call_id TEXT, kind TEXT, direction TEXT, number TEXT, name TEXT, seconds INTEGER,
  outcome TEXT, summary TEXT, actions TEXT DEFAULT '[]', language TEXT DEFAULT '', transcript TEXT DEFAULT '[]');
CREATE INDEX IF NOT EXISTS ix_call_notes_ts ON call_notes(ts);
"""


class Phone:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.provider = Provider(edwin)
        self.calls: dict[str, Call] = {}
        self.recent: list[float] = []
        edwin.db.conn.executescript(NOTES_SCHEMA)

    @property
    def s(self):
        return self.edwin.settings

    # ── configuration ──
    def secret(self) -> str:
        sec = self.edwin.db.kv_get("phone_secret", "")
        if not sec:
            sec = secrets.token_urlsafe(18)
            self.edwin.db.kv_set("phone_secret", sec)
        return sec

    def configured(self) -> str:
        """'' when ready, otherwise what's missing."""
        s = self.s
        if not (s.phone_account_sid and s.phone_auth_token and s.phone_number):
            return "Add your phone provider's project/account ID, token and Edwin's phone number in Settings → Integrations → Phone calls."
        if (s.phone_provider or "signalwire") == "signalwire" and not s.signalwire_space:
            return "Add your SignalWire space URL (e.g. yourname.signalwire.com)."
        if not (s.public_base_url or "").startswith("https://"):
            return ("The phone company has to reach Edwin over the internet: set a Public URL starting with https:// "
                    "(Settings → General; see the guide — Tailscale Funnel or Cloudflare Tunnel are free).")
        if not self.edwin.stt.available:
            return "Speech recognition (Whisper) isn't available on this machine, so Edwin can't hear calls."
        return ""

    def url(self, path: str) -> str:
        return f"{self.s.public_base_url.rstrip('/')}/api/phone/{self.secret()}/{path}"

    def stream_url(self) -> str:
        return self.s.public_base_url.rstrip("/").replace("https://", "wss://") + "/api/phone/stream"

    def owner_numbers(self) -> set[str]:
        nums = [self.s.owner_phone] + list(self.s.phone_allowed_callers or [])
        return {normalize_number(n) for n in nums if normalize_number(n)}

    def by_session(self, sid: str) -> Call | None:
        return next((c for c in self.calls.values() if c.session == sid and not c.ended), None)

    # ── starting calls ──
    def _rate_ok(self) -> bool:
        now = time.time()
        self.recent = [t for t in self.recent if now - t < 3600]
        return len(self.recent) < int(self.s.phone_calls_per_hour or 6)

    def notes(self, limit: int = 30, query: str = "") -> list[dict]:
        rows = self.edwin.db.query("SELECT * FROM call_notes ORDER BY id DESC LIMIT ?", (500 if query else limit,))
        for r in rows:
            r["actions"] = json.loads(r.get("actions") or "[]")
            r["transcript"] = json.loads(r.get("transcript") or "[]")
        if query:
            q = query.lower()
            rows = [r for r in rows if q in " ".join([r["name"] or "", r["number"] or "", r["summary"] or "",
                                                      " ".join(r["actions"])]).lower()][:limit]
        return rows

    async def place(self, kind: str, number: str, *, name: str = "", task: str = "", opener: str = "",
                    language: str = "") -> Call:
        if kind == "task" and self.edwin.lockdown_on:
            raise RuntimeError("Lockdown is on (Settings → Security), so Edwin won't call anyone but you.")
        missing = self.configured()
        if missing:
            raise RuntimeError(missing)
        to = normalize_number(number)
        why = blocked_reason(to, bool(self.s.phone_allow_international))
        if why:
            raise RuntimeError(why)
        if not self._rate_ok():
            raise RuntimeError("Edwin has hit the hourly call limit (Settings → Phone calls).")
        cid = uuid.uuid4().hex[:10]
        c = Call(id=cid, kind=kind, number=to, name=name, task=task, opener=opener, session=f"call-{cid}",
                 verified=(kind != "owner" or not self.s.phone_pin), language=language.strip())
        if kind in ("owner", "person"):
            c.verified = True                         # Edwin rang their number himself
        self.calls[cid] = c
        self.recent.append(time.time())
        self.update(c)
        try:
            c.sid = await self.provider.create_call(to, self.url(f"twiml?c={cid}"), self.url(f"status?c={cid}"),
                                                    int(self.s.phone_max_minutes or 10) * 60)
        except Exception as ex:
            c.state, c.ended, c.summary = "failed", True, str(ex)
            self.update(c)
            raise
        return c

    async def call_owner(self, opener: str, reason: str = "") -> Call:
        if not self.s.owner_phone:
            raise RuntimeError("Add your mobile number in Settings → Integrations → Phone calls (Your phone).")
        return await self.place("owner", self.s.owner_phone, name=self.edwin.people.owner().name, opener=opener,
                                task=reason)

    async def call_person(self, person_id: int, opener: str, reason: str = "") -> Call:
        """Ring a family member / partner / colleague who has a phone number in their access profile."""
        row = self.edwin.people.get(person_id)
        prof = self.edwin.access.profile(person_id) or {}
        phones = prof.get("phones") or []
        if not row or not phones:
            raise RuntimeError("They don't have a phone number in People & voices → Access.")
        c = await self.place("person", phones[0], name=row["name"], opener=opener, task=reason)
        c.person_id, c.verified = person_id, True
        return c

    def is_blocked(self, number: str) -> bool:
        n = normalize_number(number) or (number or "").strip()
        return bool(n) and n in {normalize_number(x) or x.strip() for x in (self.s.phone_blocked or [])}

    REJECT = '<?xml version="1.0" encoding="UTF-8"?><Response><Reject reason="rejected"/></Response>'

    # ── live controls from the HUD (screening, translation) ──
    def translate_line(self, c: Call, i: int) -> None:
        """Calls in another language: show each line in English on the HUD (in the background)."""
        if not c.language or c.language.strip().lower() in ("english", "en") or i < 0 or i >= len(c.transcript):
            return

        async def run():
            try:
                text = c.transcript[i][1]
                out = await self.edwin.agent.quick(f"Translate this phone-call line into natural English. Reply with "
                                                   f"the translation only.\n\n{text}", max_tokens=300)
                if out:
                    c.translations[i] = out.strip().strip('"')
                    self.update(c)
            except Exception as ex:
                log.info("call translation failed: %s", ex)
        try:
            asyncio.get_running_loop().create_task(run())
        except RuntimeError:
            pass

    async def say_to(self, c: Call, text: str) -> None:
        """Say something on a live call on the owner's behalf (e.g. "May I ask who's calling?")."""
        if c.ended or not c.ws:
            raise RuntimeError("That call isn't live any more.")
        c.history.append({"role": "assistant", "content": text})
        await CallLine(self, c).say(text)

    async def pickup(self, c: Call) -> None:
        """Put a screened caller through to the owner's mobile; Edwin leaves the call."""
        if c.ended or not c.sid:
            raise RuntimeError("That call isn't live any more.")
        if not self.s.owner_phone:
            raise RuntimeError("Add your mobile number in Settings → Integrations → Phone calls (Your phone).")
        try:
            await CallLine(self, c).say("One moment, I'll put you through now.")
        except Exception:
            pass
        twiml = ('<?xml version="1.0" encoding="UTF-8"?><Response>'
                 f'<Dial callerId="{xesc(self.s.phone_number)}" timeout="25" answerOnBridge="true">'
                 f'<Number>{xesc(normalize_number(self.s.owner_phone))}</Number></Dial>'
                 '<Say>Sorry, they couldn\'t take the call after all. Please try again later. Goodbye.</Say></Response>')
        c.transferred, c.screening = True, False
        await self.provider.redirect(c.sid, twiml)
        await self.finish(c, outcome="put through to you")

    async def block(self, c: Call | None = None, number: str = "") -> str:
        num = normalize_number(number or (c.number if c else "")) or number
        if not num:
            raise RuntimeError("No number to block.")
        cur = list(self.s.phone_blocked or [])
        if not self.is_blocked(num):
            cur.append(num)
            self.edwin.apply_settings({"phone_blocked": cur})
        self.edwin.db.log("phone_block", {"number": num})
        if c and not c.ended:
            try:
                await CallLine(self, c).say("Sorry, this number can't reach this line. Goodbye.")
            except Exception:
                pass
            await self.finish(c, outcome="blocked")
        return num

    def incoming(self, frm: str, call_sid: str) -> Call:
        num = normalize_number(frm)
        cid = uuid.uuid4().hex[:10]
        c = Call(id=cid, kind="guest", number=num or frm, direction="inbound", sid=call_sid, session=f"call-{cid}",
                 state="ringing", verified=True)
        if num in self.owner_numbers():
            c.kind, c.name = "owner", self.edwin.people.owner().name
            c.verify = self.s.owner_phone_verify or ("pin" if self.s.phone_pin else "caller_id")
            if c.verify in ("pin", "voice_or_pin") and not self.s.phone_pin:
                c.verify = "caller_id" if c.verify == "pin" else "voice"
            c.verified = c.verify == "caller_id"
        else:
            hit = self.edwin.access.person_for_number(num)
            if hit and hit["profile"].get("phone_access", True):
                c.kind, c.person_id, c.name = "person", hit["id"], hit["name"]
                c.verify = hit["profile"].get("verify") or "pin"
                if c.verify in ("pin", "voice_or_pin") and not hit["profile"].get("pin_hash"):
                    c.verify = "caller_id" if c.verify == "pin" else "voice"
                c.verified = c.verify == "caller_id"
        if c.kind == "guest" and self.s.phone_screening:
            c.screening = True
            try:
                asyncio.get_running_loop().create_task(self.edwin.notify(
                    "Screening a call", f"{num or frm} is calling. {self.s.assistant_name} is asking who it is — pick up "
                    "or block from the call card.", priority="normal"))
            except RuntimeError:
                pass
        self.calls[cid] = c
        self.update(c)
        return c

    def twiml(self, c: Call) -> str:
        return ('<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
                f'<Stream url="{xesc(self.stream_url())}">'
                f'<Parameter name="call" value="{c.id}"/><Parameter name="key" value="{xesc(self.secret())}"/>'
                '</Stream></Connect></Response>')

    def status(self, c: Call, status: str) -> None:
        m = {"queued": "dialing", "initiated": "dialing", "ringing": "ringing", "in-progress": "on the call",
             "answered": "on the call", "completed": "ended", "busy": "busy", "no-answer": "no answer",
             "failed": "failed", "canceled": "canceled"}
        c.state = m.get(status, status)
        if c.state == "on the call" and not c.answered:
            c.answered = time.time()
        if c.state in ("busy", "no answer", "failed", "canceled") and not c.ended:
            asyncio.create_task(self.finish(c, outcome=c.state, summary=""))
        elif c.state == "ended" and not c.ended:
            asyncio.create_task(self.finish(c))
        self.update(c)

    def update(self, c: Call) -> None:
        self.edwin.hub.broadcast_nowait({"type": "call", **c.public()})

    # ── the media stream ──
    async def serve_stream(self, ws) -> None:
        await ws.accept()
        line: CallLine | None = None
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                ev = msg.get("event")
                if ev == "start":
                    st = msg.get("start", {})
                    p = st.get("customParameters") or {}
                    c = self.calls.get(p.get("call", ""))
                    if not c or not hmac.compare_digest(p.get("key", ""), self.secret()):
                        log.warning("phone stream with unknown call/key — closing")
                        await ws.close()
                        return
                    c.ws, c.stream_sid = ws, msg.get("streamSid") or st.get("streamSid", "")
                    c.sid = c.sid or st.get("callSid", "")
                    c.state = "on the call"
                    c.answered = c.answered or time.time()
                    self.update(c)
                    line = CallLine(self, c)
                    asyncio.create_task(self._watchdog(line))
                    asyncio.create_task(self._begin(line))
                elif ev == "media" and line and (msg.get("media", {}).get("track", "inbound") == "inbound"):
                    await line.on_media(msg["media"]["payload"])
                elif ev == "mark" and line:
                    line.call.marks.discard((msg.get("mark") or {}).get("name", ""))
                elif ev == "dtmf" and line:
                    d = (msg.get("dtmf") or {}).get("digit", "")
                    line.call.__dict__.setdefault("digits", "")
                    line.call.digits += d   # type: ignore[attr-defined]
                    if d == "#" or (self.s.phone_pin and line.call.digits.endswith(re.sub(r"\D", "", self.s.phone_pin))) \
                            or (not line.call.verified or line.call.kind == "guest") and len(line.call.digits) >= 4 \
                            and line.call.kind != "task" and self.edwin.access.person_for_pin(line.call.digits):
                        asyncio.create_task(line.respond(line.call.digits.rstrip("#")))
                        line.call.digits = ""   # type: ignore[attr-defined]
                elif ev == "stop":
                    break
        except Exception as ex:
            if "disconnect" not in type(ex).__name__.lower():
                log.info("phone stream ended: %s", ex)
        finally:
            if line:
                line.call.marks.clear()          # the line is gone: nothing left to wait for
                line.call.ws = None
                if not line.call.ended:
                    await self.finish(line.call)

    async def _begin(self, line: CallLine) -> None:
        c, s = line.call, self.s
        await asyncio.sleep(0.6)
        owner = self.edwin.people.owner()
        h = owner.honorific or s.honorific
        if c.kind in ("owner", "person"):
            first = (c.name or "").split()[0] if c.kind == "person" else h
            me = self.edwin.name_for(self.edwin.people.as_person(self.edwin.people.get(c.person_id))
                                     if c.kind == "person" and c.person_id else owner)
            if c.direction == "inbound" and not c.verified:
                if c.verify in ("voice", "voice_or_pin"):
                    await line.say(f"{me} here. To confirm it's you, please say a sentence or two, "
                                   "for example what you'd like help with.")
                else:
                    await line.say(f"{me} here. Please say or key in your PIN.")
            elif c.kind == "person" and not c.opener:
                from .prompts import greeting_for
                await line.say(f"{greeting_for(self.edwin.now().hour)}, {first}. What can I do for you?")
            elif c.opener:
                await line.say(c.opener)
            else:
                from .prompts import greeting_for
                await line.say(f"{greeting_for(self.edwin.now().hour)}, {h}. What can I do for you?")
        elif c.kind == "guest":
            await line._respond_brief("")
        else:
            # task call: give them a moment to say hello first
            await asyncio.sleep(1.8)
            if not any(w != "Edwin" for w, _ in c.transcript):
                await line._respond_brief("")

    async def _watchdog(self, line: CallLine) -> None:
        c = line.call
        limit = int(self.s.phone_max_minutes or 10) * 60
        while not c.ended:
            await asyncio.sleep(2)
            if time.time() - (c.answered or c.started) > limit:
                await line.say("I'm afraid I have to go now. Goodbye.")
                await self.finish(c, outcome="time limit")
            elif time.time() - line.last_heard > 45 and not c.marks:
                await line.say("I haven't heard anything for a while, so I'll hang up now. Goodbye.")
                await self.finish(c, outcome="silence")

    # ── brief-driven conversations (task / guest) ──
    def brief_system(self, c: Call) -> str:
        s, owner = self.s, self.edwin.people.owner()
        common = (f"You are {s.assistant_name}, an AI assistant, speaking on a live PHONE CALL. Speak naturally in 1–2 short "
                  "sentences per turn — no lists, no markdown, no URLs, spell out numbers the way people say them. "
                  "Be polite, warm and efficient. If you reach voicemail or an automated menu you can't navigate, call "
                  "end_call. Never invent facts. ")
        if c.kind == "guest":
            return common + (f"Someone has called {owner.name}'s number. Say you're {owner.name}'s AI assistant, that "
                             f"{owner.name} can't take the call, and offer to take a message. Get their name, reason and "
                             "a good callback number, read the number back, then thank them and call end_call with a "
                             "summary. Don't share any information about the owner. If they say they're family, staff "
                             "or someone who normally talks to you, ask them to say or key in their PIN.")
        return common + (
            f"You are calling {c.name or 'a business'} on behalf of {owner.name}. YOU are the caller (the AI "
            f"assistant); the person you're speaking with works at {c.name or 'the business'}. Never take their role. "
            "If a line repeats something you just said, it's an echo on the line: ignore it. Begin by saying you're "
            f"{owner.name}'s AI assistant. "
            + (f"Speak {c.language} for the whole call (they may not speak English); the end_call outcome and summary "
               f"must be in English. " if c.language and c.language.lower() not in ("english", "en") else "")
            + "Your brief:\n" + c.task + "\n\nRules: stay within the brief. Never agree to pay, give card "
            "details, pay deposits, accept fees, sign up, or change anything outside the brief — if they need any of "
            f"that, or offer an alternative (a different time, price or option), say you'll check with {owner.name} and "
            "call back, then end the call with needs_owner_decision=true. Only share personal details the brief "
            "includes. When the task is done (or can't be done), say goodbye and call end_call with a one-sentence "
            "outcome and a short summary of what was agreed.")

    END_CALL = {"name": "end_call", "description": "Hang up after saying goodbye.",
                "input_schema": {"type": "object", "properties": {
                    "outcome": {"type": "string", "description": "e.g. booked, not available, message taken, voicemail"},
                    "summary": {"type": "string", "description": "What happened / what was agreed, for the owner"},
                    "needs_owner_decision": {"type": "boolean"}}, "required": ["outcome", "summary"]}}

    async def brief_reply(self, c: Call) -> tuple[str, dict | None]:
        """One turn of a task/guest call. Returns (spoken reply, end_call args or None)."""
        e, s = self.edwin, self.s
        msgs = c.history[:] or [{"role": "user", "content": "(The call has connected. Nobody has spoken yet.)"}]
        if msgs[0]["role"] != "user":
            msgs.insert(0, {"role": "user", "content": "(The call connected.)"})
        use_local = e.local.configured() and (e.local.mode == "local" or not s.anthropic_api_key)
        if use_local:
            from .local_llm import to_ollama_tools
            out = await e.local.chat(s.local_model, [{"role": "system", "content": self.brief_system(c)}] + msgs,
                                     to_ollama_tools([self.END_CALL]), max_tokens=220)
            end = next((tc["input"] for tc in out["tool_calls"] if tc["name"] == "end_call"), None)
            return re.sub(r"(?s)<think>.*?</think>", "", out["content"]).strip(), end
        model = s.phone_model or s.fast_model
        r = await e.agent.client.messages.create(
            model=model, max_tokens=300, system=self.brief_system(c), messages=msgs, tools=[self.END_CALL],
            output_config={"effort": "low"})
        e.agent._record_usage(model, r.usage)
        text = " ".join(b.text for b in r.content if b.type == "text").strip()
        end = next((dict(b.input) for b in r.content if b.type == "tool_use" and b.name == "end_call"), None)
        return text, end

    # ── finishing ──
    async def finish(self, c: Call, outcome: str = "", summary: str = "", needs_owner_decision: bool = False) -> None:
        if c.ended:
            return
        c.ended = True
        c.outcome = outcome or c.outcome or ("completed" if c.answered else c.state)
        c.needs_decision = bool(needs_owner_decision)
        if summary:
            c.summary = summary
        c.__dict__["finishing"] = True
        # let the goodbye finish playing, then hang up
        for _ in range(30):
            if not c.marks:
                break
            await asyncio.sleep(0.2)
        if c.sid and not c.transferred:
            try:
                await self.provider.hangup(c.sid)
            except Exception:
                pass
        try:
            if c.ws:
                await c.ws.close()
        except Exception:
            pass
        if c.state not in ("busy", "no answer", "failed", "canceled"):
            c.state = "ended"
        convo = "\n".join(f"{w}: {t}" + (f" [English: {c.translations[i]}]" if i in c.translations else "")
                           for i, (w, t) in enumerate(c.transcript))
        summary = summary or c.summary
        actions: list[str] = []
        talked = sum(1 for w, _ in c.transcript if w != "Edwin")
        if c.outcome != "not verified" and convo and talked and (self.s.call_notes or (not summary and c.kind != "owner")):
            try:
                raw = await self.edwin.agent.quick(
                    "Write call notes for the owner from this phone call. Reply with JSON only: "
                    '{"summary": "one or two sentences in English: what was agreed or learned", '
                    '"actions": ["short follow-up the owner (or Edwin) should do", ...]} — actions may be empty.'
                    f"\n\n{convo[:6000]}", max_tokens=400)
                m = re.search(r"\{.*\}", raw or "", re.S)
                d = json.loads(m.group(0)) if m else {}
                summary = summary or str(d.get("summary") or "").strip()
                actions = [str(a).strip() for a in d.get("actions") or [] if str(a).strip()][:8]
            except Exception:
                summary = summary or ""
        c.summary = summary or c.summary or {"busy": "The line was busy.", "no answer": "Nobody answered.",
                                              "failed": "The call couldn't be placed."}.get(c.state, "")
        self.update(c)
        secs = int(time.time() - (c.answered or c.started)) if c.answered else 0
        self.edwin.db.log("phone_call", {"kind": c.kind, "number": c.number, "name": c.name, "outcome": c.outcome,
                                         "summary": c.summary, "seconds": secs})
        if self.s.call_notes and (c.answered or c.summary):
            self.edwin.db.insert(
                "INSERT INTO call_notes(ts,call_id,kind,direction,number,name,seconds,outcome,summary,actions,language,"
                "transcript) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (time.time(), c.id, c.kind, c.direction, c.number, c.name, secs, c.outcome, c.summary,
                 json.dumps(actions), c.language,
                 json.dumps(c.transcript[-80:]) if self.s.phone_keep_transcripts else "[]"))
            c.__dict__["actions"] = actions
        await self.report(c)

    async def report(self, c: Call) -> None:
        e = self.edwin
        if c.kind == "task":
            title = f"Call to {c.name or c.number}: {c.outcome}"
            body = c.summary or "The call ended."
            if c.needs_decision:
                body += " Shall I call back to confirm?"
            if c.__dict__.get("actions"):
                body += " To do: " + "; ".join(c.__dict__["actions"])
            await e.inbox_add(title, body + ("\n\nTranscript:\n" + "\n".join(f"{w}: {t}" for w, t in c.transcript[-30:])
                                             if self.s.phone_keep_transcripts else ""), "main")
            await e.notify(title, body, priority="high" if c.needs_decision else "normal", speak=True)
        elif c.kind == "person" and c.answered and c.direction == "inbound":
            await e.notify(f"{c.name} called Edwin", c.summary or "Short call.", priority="normal")
        elif c.kind == "guest":
            await e.notify(f"Message from {c.number}", c.summary or "They hung up without leaving a message.",
                           priority="high", speak=True)
        elif c.kind == "owner" and c.state in ("no answer", "busy", "failed") and c.opener:
            # a reminder call you missed: send it the usual way instead
            await e.notify("Reminder (missed call)", c.task or c.opener, priority="high", speak=True)
        # keep only recent calls in memory
        for k in [k for k, v in self.calls.items() if v.ended and time.time() - v.started > 3600]:
            self.calls.pop(k, None)

    # ── approvals by voice (hub.ask_confirm hook) ──
    async def confirm_hook(self, session_id: str, title: str, detail: str, cid: str) -> bool:
        c = self.by_session(session_id)
        if not c or not c.ws:
            return False
        c.awaiting_confirm = cid
        line = CallLine(self, c)
        short = re.sub(r"\s+", " ", detail)[:220]
        await line.say(f"Before I do that: {title.split(': ', 1)[-1]}. {short}. Shall I go ahead?")
        return True

    def context_note(self, session_id: str) -> str:
        c = self.by_session(session_id)
        if not c:
            return ""
        who = c.name or "the owner"
        return (f"# You are on a PHONE CALL with {who} ({c.direction}). Reply in 1–3 short spoken "
                "sentences: no markdown, lists, tables, emoji or URLs. Put anything long after a '---' line (it's saved "
                "to the HUD, not read out). When they say goodbye, say goodbye and call phone_hangup."
                + (f" This call is about: {c.task}" if c.task else ""))
