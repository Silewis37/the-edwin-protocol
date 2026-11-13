"""Modes (agents): Coding, Business, Research, Home… Each is a named agent with its own instructions, reactor colour,
preferred AI (deep / fast / local / auto) and, optionally, only the tool areas it needs.

Modes are stored in settings.personas (the older "personas" are modes without colours). Each person has an active
mode that sticks across conversations; a conversation can also pin its own (the thread header). Switch from the
mode chips under the reactor, the HUD customizer, or by voice ("switch to coding mode").
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin
    from .tools.base import Person

CALLSIGNS = {"coding": "Forge", "business": "Ledger", "research": "Atlas", "home": "Hearth", "tutor": "Sage",
             "fun mode": "Spark", "analyst": "Vector", "editor": "Quill", "coach": "Drive"}
BUILTIN = [
    {"name": "Coding", "agent": "Forge", "color": "#5CF2B0", "core": "#E6FFF4", "reactor": "hex", "model": "deep",
     "areas": ["computers", "web", "everyday", "reminders"],
     "instructions": "You are in CODING mode: act as a senior software engineer. Be precise and concise. Read files "
                     "before changing them, show code in fenced blocks after the --- line, explain the why in one or "
                     "two spoken sentences, run Python to verify when it helps, and never guess an API: check it."},
    {"name": "Business", "agent": "Ledger", "color": "#FFB547", "core": "#FFF1D6", "reactor": "gauge", "model": "auto",
     "areas": ["business", "email", "calendar", "contacts", "reminders", "calls", "messages", "everyday"],
     "instructions": "You are in BUSINESS mode: a sharp chief of staff. Lead with numbers and decisions, keep a "
                     "professional tone, flag risks and deadlines, draft emails in the owner's voice, and summarise "
                     "QuickBooks and inbox data into clear next actions."},
    {"name": "Research", "agent": "Atlas", "color": "#4DA8FF", "core": "#DDEEFF", "reactor": "atom", "model": "deep",
     "areas": [],
     "instructions": "You are in RESEARCH mode: search widely, compare sources, quantify, note disagreements and "
                     "uncertainty, and always cite sources after the --- line. Prefer primary sources."},
    {"name": "Home", "agent": "Hearth", "color": "#B79CFF", "core": "#F1EAFF", "reactor": "orb", "model": "fast",
     "areas": ["home", "everyday", "reminders", "location", "contacts", "messages"],
     "instructions": "You are in HOME mode: warm and brief. Focus on the house, family, lights, music, reminders and "
                     "who's where. Keep answers short enough to hear across a room."},
]
MODELS = ("auto", "deep", "fast", "local")
DESIGNS = ("rings", "minimal", "orb", "hex", "radar", "atom", "gauge", "pulse", "star")   # reactor.js draws these
# each built-in agent gets its own reactor design and colour, so they're told apart at a glance
STYLES = {"coding": ("hex", "#5CF2B0", "#E6FFF4"), "business": ("gauge", "#FFB547", "#FFF1D6"),
          "research": ("atom", "#4DA8FF", "#DDEEFF"), "home": ("orb", "#B79CFF", "#F1EAFF"),
          "tutor": ("pulse", "#9BE15D", "#F0FFE0"), "fun mode": ("star", "#FF7AD9", "#FFE6F7"),
          "analyst": ("radar", "#00E5FF", "#E0FCFF"), "editor": ("minimal", "#F2E6C9", "#FFFFFF"),
          "coach": ("gauge", "#FF8A3D", "#FFE9D9")}
ALWAYS = {"get_time", "hud_display", "persona_set", "mode_set", "ask_agent", "mission_start", "mission_list", "mission_control", "memory_save", "memory_search", "memory_update",
          "memory_forget", "notify", "standby", "conversation_clear", "hud_customize", "morning_brief",
          "background_task", "system_status"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
VOICE_ENGINES = ("elevenlabs", "edge", "openai")   # an agent can have its own voice for each engine
VOICE_RE = re.compile(r"^[\w .:+-]{1,80}$")


def clean(m: dict) -> dict:
    out = {"name": str(m.get("name", "")).strip()[:40], "instructions": str(m.get("instructions", ""))[:4000]}
    agent = re.sub(r"[^\w .'-]", "", str(m.get("agent", "") or "")).strip()[:24]
    if agent:
        out["agent"] = agent
    for k in ("color", "core"):
        if isinstance(m.get(k), str) and HEX.match(m[k]):
            out[k] = m[k].upper()
    if m.get("reactor") in DESIGNS:
        out["reactor"] = m["reactor"]
    out["model"] = m.get("model") if m.get("model") in MODELS else "auto"
    from .access import AREAS
    out["areas"] = [a for a in (m.get("areas") or []) if a in AREAS]
    voices = {k: str(v).strip() for k, v in (m.get("voices") or {}).items()
              if k in VOICE_ENGINES and isinstance(v, str) and VOICE_RE.match(v.strip())}
    if voices:
        out["voices"] = voices
    return out


class Modes:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    def seed(self) -> None:
        """Add the built-in modes once (people who deleted one don't get it back), and give the built-in ones their
        agent names (call signs) once."""
        db = self.edwin.db
        if not db.kv_get("modes_named", False):
            ps = [dict(p) for p in self.edwin.settings.personas or []]
            for p in ps:
                if not p.get("agent") and p.get("name", "").lower() in CALLSIGNS:
                    p["agent"] = CALLSIGNS[p["name"].lower()]
            from .config import update_settings
            update_settings({"personas": ps})
            db.kv_set("modes_named", True)
        if not db.kv_get("modes_styled", False):
            ps = [dict(p) for p in self.edwin.settings.personas or []]
            for p in ps:
                st = STYLES.get(p.get("name", "").lower())
                if not st:
                    continue
                if p.get("reactor") in (None, "", "rings", "minimal") and not p.get("reactor_custom"):
                    p["reactor"] = st[0]
                if not p.get("color"):
                    p["color"], p["core"] = st[1], st[2]
            from .config import update_settings
            update_settings({"personas": ps})
            db.kv_set("modes_styled", True)
        if db.kv_get("modes_seeded", False):
            return
        have = {p.get("name", "").lower() for p in self.edwin.settings.personas or []}
        add = [dict(m) for m in BUILTIN if m["name"].lower() not in have]
        if add:
            from .config import update_settings
            update_settings({"personas": list(self.edwin.settings.personas or []) + add})
        db.kv_set("modes_seeded", True)

    def all(self) -> list[dict]:
        return [m for m in (self.edwin.settings.personas or []) if m.get("name")]

    def get(self, name: str) -> dict | None:
        n = (name or "").strip().lower().removesuffix(" mode")
        return next((m for m in self.all() if m["name"].lower() == n), None)

    def save_all(self, modes: list[dict]) -> list[dict]:
        out, seen, agents = [], set(), set()
        reserved = {n.lower() for n in self.edwin.wake_names(agents=False)}
        for m in modes:
            c = clean(m)
            if c["name"] and c["name"].lower() not in seen:
                a = c.get("agent", "").lower()
                if a and (a in agents or a in reserved):
                    raise ValueError(f"Two agents can't share the name {c['agent']} (and it can't be the "
                                     "assistant's own name).")
                seen.add(c["name"].lower())
                if a:
                    agents.add(a)
                out.append(c)
        self.edwin.apply_settings({"personas": out})
        self.edwin.hub.broadcast_nowait({"type": "modes"})
        return out

    # active mode
    def _key(self, person: "Person | None") -> str:
        return str(getattr(person, "id", None) if person is not None else None)

    def active_name(self, person: "Person | None") -> str:
        return (self.edwin.db.kv_get("active_mode", {}) or {}).get(self._key(person), "")

    def set_active(self, person: "Person | None", name: str) -> dict | None:
        m = self.get(name) if name and name.lower() not in ("none", "default", "off", "normal", "edwin") else None
        if name and m is None and name.lower() not in ("none", "default", "off", "normal", "edwin"):
            raise ValueError("Unknown mode. Modes: " + ", ".join(x["name"] for x in self.all()))
        cur = self.edwin.db.kv_get("active_mode", {}) or {}
        cur[self._key(person)] = m["name"] if m else ""
        self.edwin.db.kv_set("active_mode", cur)
        rec = self.edwin.db.kv_get("recent_modes", {}) or {}
        k = self._key(person)
        nm = m["name"] if m else ""
        rec[k] = [nm] + [x for x in rec.get(k, []) if x != nm][:5]
        self.edwin.db.kv_set("recent_modes", rec)
        self.edwin.hub.broadcast_nowait({"type": "mode", "person_id": getattr(person, "id", None),
                                         "mode": m["name"] if m else ""})
        self.edwin.db.log("mode", {"person": getattr(person, "name", ""), "mode": m["name"] if m else "default"})
        return m

    def label(self, m: dict | None) -> str:
        """What the HUD shows under a reactor: the agent's own name, else the mode's, else the assistant's."""
        if not m:
            return self.edwin.settings.assistant_name or "Edwin"
        return m.get("agent") or m["name"]

    def agent_names(self) -> list[str]:
        return [m["agent"] for m in self.all() if m.get("agent")]

    def recent(self, person: "Person | None") -> list[str]:
        """The 3 most recently used agents for this person, the active one first ('' = the normal assistant)."""
        names = [m["name"] for m in self.all()] + [""]
        r = [n for n in (self.edwin.db.kv_get("recent_modes", {}) or {}).get(self._key(person), []) if n in names]
        act = self.active_name(person)
        r = [act] + [n for n in r if n != act]
        if len(r) < 3:
            r += [n for n in ([""] + [m["name"] for m in self.all()]) if n not in r]
        return r[:3]

    def callout(self, text: str, person: "Person | None") -> tuple[dict | None, str]:
        """'Forge, fix this test' / 'hey Ledger…' / '…, Atlas?' → (that agent, the text without its name).
        Also '<mode> agent, …'. Only when agent call-outs are on."""
        if not self.edwin.settings.agent_callout or not text:
            return None, text
        pats = [({"name": "", "normal": True}, n) for n in
                {self.edwin.settings.assistant_name, self.edwin.name_for(person)} if n]
        for m in self.all():
            words = [m["agent"]] if m.get("agent") else []
            words.append(m["name"] + " agent")
            for w in words:
                pats.append((m, w))
        for m, w in sorted(pats, key=lambda x: -len(x[1])):
            rx = re.compile(r"^\W*(?:hey|okay|ok|hi|yo)?[\s,]*" + re.escape(w) + r"\b[\s,.!?:-]*", re.I)
            hit = rx.match(text)
            if not hit:
                rx = re.compile(r"[\s,]+" + re.escape(w) + r"[\s.!?]*$", re.I)
                hit = rx.search(text)
            if hit:
                rest = (text[:hit.start()] + " " + text[hit.end():]).strip(" ,.!?") if hit.start() else text[hit.end():]
                return m, rest.strip()
        return None, text

    # ── a call-out opens its own chat (settings.agent_new_chat: new | reuse | off) ──
    def _kv_person(self, key: str, person: "Person | None", value=..., *, pop: bool = False):
        d = self.edwin.db.kv_get(key, {}) or {}
        k = self._key(person)
        if pop:
            v = d.pop(k, None)
            self.edwin.db.kv_set(key, d)
            return v
        if value is ...:
            return d.get(k)
        d[k] = value
        self.edwin.db.kv_set(key, d)
        return value

    def thread_agent(self, session_id: str) -> str:
        """The mode name stored on a chat that a call-out opened ('' = none)."""
        return (self.edwin.sessions.meta(session_id) or {}).get("agent", "") if session_id else ""

    def open_thread(self, person: "Person | None", m: dict, request: str, current_sid: str) -> str | None:
        """After 'Forge, …': the chat the request should run in, or None to stay in the current one.
        'new' starts a fresh chat every time, 'reuse' reopens this agent's own chat (one per person and agent),
        'off' stays put. Temporary chats stay temporary. Remembers the chat to return to on 'Edwin, …'."""
        policy = (getattr(self.edwin.settings, "agent_new_chat", "new") or "new").lower()
        if policy not in ("new", "reuse") or not m or m.get("normal") or (current_sid or "").startswith("tmp-"):
            return None
        S = self.edwin.sessions
        sid = None
        if policy == "reuse":
            mine = (self._kv_person("agent_threads", person) or {}).get(m["name"])
            if mine and self.edwin.db.one("SELECT id FROM sessions WHERE id=?", (mine,)):
                sid = mine
        if sid == current_sid and sid:
            return None                                        # already in this agent's chat
        # where 'Edwin, …' goes back to: the chat before the first call-out (agent → agent keeps the original)
        if current_sid and not (self.thread_agent(current_sid) and self._kv_person("pre_callout_thread", person)):
            self._kv_person("pre_callout_thread", person, current_sid)
        if not sid:
            import uuid
            sid = "s-" + uuid.uuid4().hex[:12]
            label = self.label(m)
            req = re.sub(r"^\(You were just called by name.*", "", request or "").strip()
            S.ensure(sid, f"{label} · {req[:40]}".strip(" ·") if req else label)
            S.set_meta(sid, agent=m["name"])
            if policy == "reuse":
                threads = self._kv_person("agent_threads", person) or {}
                threads[m["name"]] = sid
                self._kv_person("agent_threads", person, threads)
        return sid

    def return_thread(self, person: "Person | None", current_sid: str) -> str | None:
        """'Edwin, …' after a call-out: the chat that was open before it (once), or None to stay."""
        if (getattr(self.edwin.settings, "agent_new_chat", "new") or "new").lower() not in ("new", "reuse"):
            return None
        sid = self._kv_person("pre_callout_thread", person, pop=True)
        if not sid or sid == current_sid:
            return None
        return sid

    def current(self, person: "Person | None", session_id: str = "") -> dict | None:
        """Who answers in this conversation (None = the normal assistant).
        Normally the person's one active agent (chips, side reactors, thread header, voice). A Discord channel or an
        agent's own page can bind a conversation to one agent with set_channel_agent; that only affects that
        conversation and never changes the HUD. (Older per-conversation 'persona' pins are still ignored.)"""
        bound = self.channel_agent(session_id)
        if bound is not None:
            return self.get(bound)
        return self.get(self.active_name(person))

    # ── conversations bound to one agent (Discord channels, /agent/<name> pages) ──
    def find(self, word: str) -> tuple[bool, dict | None]:
        """An agent by its name ('Forge'), its mode ('Coding') or the assistant's own name ('Edwin' → None).
        Returns (found, mode)."""
        w = (word or "").strip().lower()
        if not w:
            return False, None
        if w in ("normal", "default", "none", "off", (self.edwin.settings.assistant_name or "edwin").lower()):
            return True, None
        for m in self.all():
            if w in ((m.get("agent") or "").lower(), m["name"].lower(), (m["name"] + " agent").lower()):
                return True, m
        return False, None

    def slug(self, m: dict | None) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.label(m).lower()).strip("-") or "edwin"

    def by_slug(self, slug: str) -> tuple[bool, dict | None]:
        slug = (slug or "").lower()
        if slug == self.slug(None):
            return True, None
        for m in self.all():
            if self.slug(m) == slug or re.sub(r"[^a-z0-9]+", "-", m["name"].lower()).strip("-") == slug:
                return True, m
        return False, None

    def channel_agent(self, session_id: str) -> str | None:
        """The mode name this conversation is bound to ('' = the assistant), or None if it isn't bound."""
        if not session_id:
            return None
        meta = self.edwin.sessions.meta(session_id)
        if "channel_agent" not in meta:
            return None
        name = meta.get("channel_agent") or ""
        return name if (not name or self.get(name)) else None

    def set_channel_agent(self, session_id: str, m: dict | None) -> None:
        self.edwin.sessions.ensure(session_id)
        self.edwin.sessions.set_meta(session_id, channel_agent=m["name"] if m else "")

    def public(self, m: dict | None) -> dict:
        """What an agent page or a Discord post needs to look like the agent."""
        st = STYLES.get(m["name"].lower(), ("rings", "", "")) if m else ("rings", "", "")
        return {"name": m["name"] if m else "", "label": self.label(m), "slug": self.slug(m),
                "color": (m or {}).get("color") or st[1], "core": (m or {}).get("core") or st[2],
                "reactor": (m or {}).get("reactor") or st[0]}

    def voice(self, m: dict | None) -> str:
        """The agent's own voice for the voice engine in use ('' = the normal voice from Settings → Voice)."""
        return ((m or {}).get("voices") or {}).get(self.edwin.settings.tts_provider, "")

    def voice_for(self, person: "Person | None", session_id: str = "") -> str:
        """The voice of whichever agent is answering in this conversation."""
        try:
            return self.voice(self.current(person, session_id))
        except Exception:
            return ""

    def filter_tools(self, mode: dict | None, specs: list[dict]) -> list[dict]:
        if not mode or not mode.get("areas"):
            return specs
        from .access import tools_for
        keep = tools_for(mode["areas"]) | ALWAYS
        return [t for t in specs if t.get("name") in keep or "__" in t.get("name", "")]   # MCP tools stay
