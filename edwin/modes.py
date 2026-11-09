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

BUILTIN = [
    {"name": "Coding", "color": "#5CF2B0", "core": "#E6FFF4", "reactor": "minimal", "model": "deep",
     "areas": ["computers", "web", "everyday", "reminders"],
     "instructions": "You are in CODING mode: act as a senior software engineer. Be precise and concise. Read files "
                     "before changing them, show code in fenced blocks after the --- line, explain the why in one or "
                     "two spoken sentences, run Python to verify when it helps, and never guess an API: check it."},
    {"name": "Business", "color": "#FFB547", "core": "#FFF1D6", "reactor": "rings", "model": "auto",
     "areas": ["business", "email", "calendar", "contacts", "reminders", "calls", "messages", "everyday"],
     "instructions": "You are in BUSINESS mode: a sharp chief of staff. Lead with numbers and decisions, keep a "
                     "professional tone, flag risks and deadlines, draft emails in the owner's voice, and summarise "
                     "QuickBooks and inbox data into clear next actions."},
    {"name": "Research", "color": "#4DA8FF", "core": "#DDEEFF", "reactor": "rings", "model": "deep",
     "areas": [],
     "instructions": "You are in RESEARCH mode: search widely, compare sources, quantify, note disagreements and "
                     "uncertainty, and always cite sources after the --- line. Prefer primary sources."},
    {"name": "Home", "color": "#B79CFF", "core": "#F1EAFF", "reactor": "orb", "model": "fast",
     "areas": ["home", "everyday", "reminders", "location", "contacts", "messages"],
     "instructions": "You are in HOME mode: warm and brief. Focus on the house, family, lights, music, reminders and "
                     "who's where. Keep answers short enough to hear across a room."},
]
MODELS = ("auto", "deep", "fast", "local")
ALWAYS = {"get_time", "hud_display", "persona_set", "mode_set", "memory_save", "memory_search", "memory_update",
          "memory_forget", "notify", "standby", "conversation_clear", "hud_customize", "morning_brief",
          "background_task", "system_status"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean(m: dict) -> dict:
    out = {"name": str(m.get("name", "")).strip()[:40], "instructions": str(m.get("instructions", ""))[:4000]}
    for k in ("color", "core"):
        if isinstance(m.get(k), str) and HEX.match(m[k]):
            out[k] = m[k].upper()
    if m.get("reactor") in ("rings", "minimal", "orb"):
        out["reactor"] = m["reactor"]
    out["model"] = m.get("model") if m.get("model") in MODELS else "auto"
    from .access import AREAS
    out["areas"] = [a for a in (m.get("areas") or []) if a in AREAS]
    return out


class Modes:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    def seed(self) -> None:
        """Add the built-in modes once (people who deleted one don't get it back)."""
        db = self.edwin.db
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
        out, seen = [], set()
        for m in modes:
            c = clean(m)
            if c["name"] and c["name"].lower() not in seen:
                seen.add(c["name"].lower())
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
        self.edwin.hub.broadcast_nowait({"type": "mode", "person_id": getattr(person, "id", None),
                                         "mode": m["name"] if m else ""})
        self.edwin.db.log("mode", {"person": getattr(person, "name", ""), "mode": m["name"] if m else "default"})
        return m

    def current(self, person: "Person | None", session_id: str = "") -> dict | None:
        """The conversation's own mode if it pinned one, otherwise the person's active mode."""
        meta = self.edwin.sessions.meta(session_id) if session_id else {}
        if meta.get("persona"):
            m = self.get(meta["persona"])
            if m:
                return m
        return self.get(self.active_name(person))

    def filter_tools(self, mode: dict | None, specs: list[dict]) -> list[dict]:
        if not mode or not mode.get("areas"):
            return specs
        from .access import tools_for
        keep = tools_for(mode["areas"]) | ALWAYS
        return [t for t in specs if t.get("name") in keep or "__" in t.get("name", "")]   # MCP tools stay
