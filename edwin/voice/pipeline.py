"""The voice loop: audio in → (speech-to-text ∥ who's speaking) → wake word → instant intents → agent → speech."""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from typing import TYPE_CHECKING

import numpy as np

from ..tools.base import Person
from .stt import collapse_loops
from .tts import SpeechStream, say

if TYPE_CHECKING:
    from ..app import Edwin
    from ..hub import Client

log = logging.getLogger("edwin.voice")

STOP = re.compile(r"^(stop|cancel|never ?mind|that's enough|be quiet|quiet|shut up|hold on|pause)\b", re.I)
YES = re.compile(r"^(yes|yeah|yep|confirm(ed)?|do it|go ahead|approved?|affirmative|proceed|please do|sure)\b", re.I)
NO = re.compile(r"^(no|nope|don't|do not|deny|negative|cancel that|abort)\b", re.I)
# Standby: "Edwin, standby" / "go to standby" / "go to sleep" … and back with "Edwin, wake up" / "I'm back" …
_TAIL = r"([\s,]+(please|now|mode|for now|for a (bit|while|minute)|thanks|thank you|sir|ma'?am))*[\s.!,?]*$"
STANDBY_ON = re.compile(r"^(please\s+|ok(ay)?\s+)?(((go|switch|put yourself)\s+(in)?to|enter|engage|activate)\s+)?"
                        r"(stand[\s-]?by|sleep mode)" + _TAIL +
                        r"|^(please\s+)?(go to sleep|that'?s all for now|take a break|you can rest)" + _TAIL, re.I)
WAKE_UP = re.compile(r"^(please\s+|ok(ay)?\s+)?(wake up|i'?m back|we'?re back|resume|come back online|back online|"
                     r"come online|(end|exit|leave|cancel)\s+stand[\s-]?by|stand[\s-]?by off|you there|"
                     r"rise and shine|time to work)" + _TAIL, re.I)
UPDATE_PROTOCOL = re.compile(r"^(please\s+|ok(ay)?\s+)?((run|engage|initiate|execute|start|activate|begin|launch)\s+)?"
                             r"(the\s+)?['\"“]?update['\"”]?\s+protocol(\s+now)?" + _TAIL, re.I)
ACKS = ["Yes, {h}?", "At your service, {h}.", "{H}?", "I'm listening.", "Go ahead, {h}."]


def live_frame(client) -> dict | None:
    """The HUD's live-vision frame for this turn, if live vision is on and the frame is fresh (< 15 s old)."""
    v = getattr(client, "vision", None)
    if not v or not v.get("data") or time.time() - v.get("ts", 0) > 15:
        return None
    return {"source": v.get("source", "camera"),
            "image": {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": v["data"]}}}


def wake_match(text: str, wake) -> tuple[bool, str]:
    """Is a wake word present? `wake` is one name or a list (assistant name, extra wake words, people's own names
    for him). Returns (matched, text with the wake word removed)."""
    from ..names import split_names, variants as name_variants
    names = split_names(wake) if isinstance(wake, str) else list(wake)
    vs = sorted(name_variants(names), key=len, reverse=True)
    if not vs:
        return False, text
    pat = r"\b(?:hey|okay|ok|hi|yo)?[\s,]*(" + "|".join(re.escape(v) for v in vs) + r")\b[\s,.!?]*"
    m = re.search(pat, text, re.I)
    if not m:
        return False, text
    # Only accept the wake word near the start or end ("Edwin, ..." / "..., Edwin?")
    if m.start() > 25 and m.end() < len(text) - 2:
        return False, text
    cleaned = (text[: m.start()] + " " + text[m.end():]).strip(" ,.!?")
    return True, cleaned


class VoicePipeline:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.streams: dict[str, SpeechStream] = {}   # client_id → active speech
        self.ambient: list[tuple[float, str, str]] = []  # recent room talk (memory only, opt-in)
        self.spoken: dict[str, list[tuple[float, str]]] = {}  # client_id → what Edwin recently said aloud

    # ── self-echo guard ─────────────────────────────────────────────
    def record_spoken(self, client_id: str, text: str) -> None:
        now = time.time()
        lst = [x for x in self.spoken.get(client_id, []) if now - x[0] < 60]
        lst.append((now, text))
        self.spoken[client_id] = lst[-30:]

    def is_echo(self, client_id: str, heard: str) -> bool:
        """Did the mic just pick up Edwin's own voice from the speakers?"""
        import difflib
        recent = [t for ts, t in self.spoken.get(client_id, []) if time.time() - ts < 45]
        if not recent or not heard:
            return False
        words = lambda x: re.findall(r"[a-z0-9']+", x.lower().replace("\u2019", "'"))
        h = words(heard)
        if not h:
            return False
        said = words(" ".join(recent))
        if len(h) <= 3:   # "sir", "yes sir": only right after he spoke, and every word must be his
            just = any(time.time() - ts < 8 for ts, _ in self.spoken.get(client_id, []))
            return just and all(w in said for w in h)
        m = difflib.SequenceMatcher(None, h, said, autojunk=False)
        matched = sum(b.size for b in m.get_matching_blocks())
        return matched / len(h) >= 0.6

    def stop_speaking(self, client_id: str) -> None:
        st = self.streams.pop(client_id, None)
        if st:
            st.cancel()

    async def handle_audio(self, client: "Client", audio: np.ndarray, *, mode: str = "wake",
                           text_hint: str = "") -> None:
        """mode: 'wake' (needs the wake word unless in a follow-up window) | 'ptt' (push-to-talk) | 'open'."""
        e = self.edwin
        if e.db.kv_get("privacy_mode", False):
            return
        t0 = time.time()
        fallback = None
        if client.speaker and time.time() - getattr(client, "speaker_ts", 0) < 120:
            fallback = e.people.resolve_typed(client.speaker)
        names = e.wake_names() + [p["name"] for p in e.people.list()]   # bias recognition towards these names

        async def do_stt() -> str:
            if text_hint:
                return text_hint
            if not e.stt.available:
                return ""
            return await asyncio.to_thread(e.stt.transcribe, audio, names)

        async def do_id() -> tuple[Person, dict]:
            return await asyncio.to_thread(e.people.identify, audio, fallback)

        try:
            text, (person, info) = await asyncio.gather(do_stt(), do_id())
        except Exception as ex:
            log.exception("voice processing")
            msg = str(ex).split("\n")[0]
            if not e.stt.available:
                msg = ("Speech recognition on this machine crashed, so I've switched to your browser's speech "
                       "recognition. Details: " + msg)
            await e.hub.emit({"type": "voice_error", "message": msg}, client_id=client.id)
            e.hub.broadcast_nowait({"type": "settings"})
            return
        text = collapse_loops((text or "").strip())
        if mode not in ("ptt", "dictate", "meeting") and self.is_echo(client.id, text):
            log.info("ignored my own voice: %r", text[:80])
            await e.hub.emit({"type": "heard", "text": "", "echo": True}, client_id=client.id)
            return
        if mode == "dictate":
            await e.hub.emit({"type": "dictation", "text": text, "speaker": person.name}, client_id=client.id)
            return
        if mode == "meeting":
            await self.meeting_line(client, person, text)
            return
        await e.hub.emit({"type": "heard", "text": text, "speaker": person.name, "role": person.role,
                          "score": info.get("score"), "scores": info.get("scores"), "mode": info.get("mode"),
                          "ms": int((time.time() - t0) * 1000)}, client_id=client.id)
        if not text:
            return
        if person.id is not None:
            client.speaker = person.name
            client.speaker_ts = time.time()  # type: ignore[attr-defined]
        await self.handle_text(client, text, person, mode=mode, source="voice")

    async def wake_from_standby(self, client: "Client | None", quiet: bool = False) -> None:
        e = self.edwin
        if not e.standby_on:
            return
        held = e.set_standby(False)
        owner = e.people.owner()
        h = owner.honorific or e.settings.honorific
        if held:
            titles = list(dict.fromkeys(x["title"] for x in held))
            summary = (f"{len(held)} thing{'s' if len(held) != 1 else ''} came in while you were away: "
                       + ", ".join(titles[:4]) + (" and more" if len(titles) > 4 else "") + ".")
            await e.hub.emit({"type": "notification", "title": "While you were away",
                              "body": "\n".join(f"• {x['title']}: {x['body']}" for x in held[-10:]), "priority": "normal"})
        else:
            summary = ""
        if not quiet:
            await say(e, client.id if client else None, f"Back online, {h}. {summary}".strip())

    # ── meeting mode ────────────────────────────────────────────────
    async def meeting_line(self, client: "Client", person: Person, text: str) -> None:
        if not text:
            return
        e = self.edwin
        path = getattr(client, "meeting_file", None)
        if path is None:
            stamp = e.now().strftime("%Y-%m-%d_%H%M")
            rel = f"meetings/{stamp}-meeting.md"
            path = e.settings.workspace_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# Meeting transcript — {e.now().strftime('%A %d %B %Y, %H:%M')}\n\n", encoding="utf-8")
            client.meeting_file = path  # type: ignore[attr-defined]
            client.meeting_rel = rel  # type: ignore[attr-defined]
        with path.open("a", encoding="utf-8") as f:
            f.write(f"[{e.now().strftime('%H:%M:%S')}] **{person.name}:** {text}\n\n")
        await e.hub.emit({"type": "meeting_line", "speaker": person.name, "text": text}, client_id=client.id)

    async def meeting_end(self, client: "Client", person: Person) -> None:
        rel = getattr(client, "meeting_rel", None)
        client.meeting_file = None  # type: ignore[attr-defined]
        client.meeting_rel = None  # type: ignore[attr-defined]
        if not rel:
            return
        await self.run_turn(client, f"Engage the 'meeting summary' protocol for the transcript at {rel}.", person,
                            source="voice")

    async def handle_text(self, client: "Client", text: str, person: Person, *, mode: str = "open",
                          source: str = "text") -> None:
        e = self.edwin
        s = e.settings
        if source == "voice":
            text = collapse_loops(text)      # browser speech can loop on noise too
        if source == "voice" and mode in ("wake", "open") and self.is_echo(client.id, text):
            return   # browser speech recognition heard Edwin through the speakers
        if e.standby_on:
            if source == "voice" and mode != "ptt":
                ok, rest = wake_match(text, e.wake_names())
                if ok and WAKE_UP.match(rest.strip(" ,.!?")):
                    await self.wake_from_standby(client)
                return   # on standby: ignore everything else said in the room (no model call, no cost)
            # typing to him, or push-to-talk, is deliberate: wake quietly and handle the request
            await self.wake_from_standby(client, quiet=True)
        if source == "voice" and not self._bound(client):
            text = self.callout(text, person, voice=True, client=client)
        follow = time.time() < getattr(client, "follow_up_until", 0)
        # Answers to a pending confirmation, and "stop" while Edwin is talking, never need the wake word.
        bare = wake_match(text, e.wake_names())[1] if source == "voice" else text
        if e.hub.pending_confirmations and len(bare) < 40:
            if YES.match(bare):
                e.hub.resolve_confirm(None, True)
                return
            if NO.match(bare):
                e.hub.resolve_confirm(None, False)
                return
        if source == "voice" and STOP.match(bare) and len(bare) < 40 and (
                client.id in self.streams or e.agent.is_busy(client.session_id)):
            text, follow = bare, True
        if source == "voice" and mode == "wake" and not follow:
            ok, rest = wake_match(text, e.wake_names())
            if not ok:
                if s.ambient_context:
                    self.ambient.append((time.time(), person.name, text))
                    del self.ambient[:-200]
                return  # not for Edwin
            text = rest
            if not text:
                h = person.honorific or (s.honorific if person.role == "owner" else person.name)
                client.follow_up_until = time.time() + s.follow_up_seconds + 4  # type: ignore[attr-defined]
                await e.hub.emit({"type": "wake", "speaker": person.name}, client_id=client.id)
                await say(e, client.id, random.choice(ACKS).format(h=h, H=h.capitalize()))
                return
        elif source == "voice" and mode == "wake" and follow:
            _, text = wake_match(text, e.wake_names())

        # ── instant intents (no model call) ─────────────────────────
        if STANDBY_ON.match(text.strip(" ,.!?")) and len(text) < 60:
            self.stop_speaking(client.id)
            h = person.honorific or (s.honorific if person.role == "owner" else person.name)
            await say(e, client.id, f"Going into standby, {h}. Say “{e.name_for(person)}, wake up” when you need me.")
            e.set_standby(True)
            return
        if STOP.match(text) and len(text) < 40:
            self.stop_speaking(client.id)
            cancelled = e.agent.cancel(client.session_id)
            if e.hub.pending_confirmations:
                e.hub.resolve_confirm(None, False)
            await e.hub.emit({"type": "stopped"}, client_id=client.id)
            if cancelled:
                await say(e, client.id, "Stopped.")
            return
        triggers = e.db.kv_get("protocol_triggers", {})
        low = text.lower().strip(" .!?")
        if low in triggers:
            text = f"Engage the '{triggers[low]}' protocol."

        # "Third person in the room": share what was just discussed (RAM only, never stored).
        if source == "voice" and self.ambient:
            cutoff = time.time() - s.ambient_minutes * 60
            recent = [a for a in self.ambient if a[0] >= cutoff]
            self.ambient.clear()
            if recent:
                convo = "\n".join(f"{n}: {t}" for _, n, t in recent)
                text = f"(Overheard room conversation from the last few minutes, for context:\n{convo}\n)\n\n{text}"

        await self.run_turn(client, text, person, source=source)

    async def update_protocol(self, client: "Client", person: Person, source: str) -> None:
        """'Run update protocol': update now, no confirmation — owner only."""
        e = self.edwin
        h = person.honorific or e.settings.honorific
        if person.role != "owner":
            await say(e, client.id, "Only the owner can run the update protocol.")
            await e.hub.emit({"type": "notification", "title": "Update protocol", "body": "Owner only."}, client_id=client.id)
            return
        state = e.run_update_protocol(by=person.name)
        line = (f"Update protocol engaged, {h}. I'll be back in a minute or two." if state == "started"
                else f"An update is already running, {h}.")
        await e.hub.emit({"type": "protocol", "name": "update"}, client_id=client.id)
        if source == "voice" or getattr(client, "speak_typed", False):
            await say(e, client.id, line)

    def _bound(self, client) -> bool:
        """An agent's own page (or another conversation bound to one agent): names don't switch the HUD's agent."""
        modes = getattr(self.edwin, "modes", None)
        return bool(modes is not None and modes.channel_agent(getattr(client, "session_id", "") or "") is not None)

    def _move(self, client, sid: str | None, agent: str) -> None:
        """Run this client's next turn in chat `sid` and tell its HUD to switch to it."""
        if client is None or not sid or sid == client.session_id:
            return
        client.session_id = sid
        self.edwin.hub.emit_to_nowait(client.id, {"type": "thread_opened", "thread_id": sid, "agent": agent})

    def callout(self, text: str, person: Person, *, voice: bool, client: "Client | None" = None) -> str:
        """"Forge, run the tests" → switch to the Forge agent (if call-outs are on) and pass on the request.
        With a client, the request also moves to a chat of its own (settings.agent_new_chat), and "Edwin, …"
        goes back to the chat that was open before the call-out."""
        e = self.edwin
        modes = getattr(e, "modes", None)
        if modes is None:
            return text
        m, rest = modes.callout(text, person)
        if not m:
            return text
        if m.get("normal"):              # "Edwin, …" while an agent is active → back to Edwin himself
            if not modes.active_name(person):
                return text
            modes.set_active(person, "")
            if client is not None:
                self._move(client, modes.return_thread(person, client.session_id), "")
            return text if voice else (rest or f"(You were just called by name as {e.name_for(person)}. Greet them "
                                                "in one short sentence.)")
        if modes.active_name(person) != m["name"]:
            modes.set_active(person, m["name"])
        if client is not None:
            self._move(client, modes.open_thread(person, m, rest, client.session_id), m["name"])
        if voice:      # keep a wake word in front so the usual wake-word handling still sees it was for him
            return f"{e.name_for(person)}, {rest}".strip(" ,") if rest else e.name_for(person)
        return rest or f"(You were just called by name as {modes.label(m)}. Greet them in one short sentence.)"

    async def run_turn(self, client: "Client", text: str, person: Person, *, source: str = "text",
                       images: list | None = None, deep: bool = False, focus: str | None = None) -> str:
        e = self.edwin
        if source == "text" and not self._bound(client):
            text = self.callout(text, person, voice=False, client=client)
        if UPDATE_PROTOCOL.match(text.strip()):
            await self.update_protocol(client, person, source)
            return ""
        self.stop_speaking(client.id)
        if e.agent.is_busy(client.session_id):
            e.agent.cancel(client.session_id)   # barge-in: the newest request wins
            await asyncio.sleep(0.05)
        speak = client.voice_out and (source == "voice" or getattr(client, "speak_typed", False))
        stream = SpeechStream(e, client.id, voice=e.modes.voice_for(person, client.session_id)) if speak else None
        if stream:
            self.streams[client.id] = stream

        async def on_text(delta: str) -> None:
            if stream:
                await stream.feed(delta)

        try:
            result = await e.agent.respond(client.session_id, text, person, client_id=client.id, images=images,
                                           deep=deep, source=source, on_text=on_text if stream else None,
                                           focus=focus, live=live_frame(client))
        except asyncio.CancelledError:
            if stream:
                stream.cancel()
            return ""
        if stream:
            await stream.flush()
            client.follow_up_until = time.time() + e.settings.follow_up_seconds + 2  # type: ignore[attr-defined]
        return result
