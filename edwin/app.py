"""Edwin: wires every subsystem together."""
from __future__ import annotations

import asyncio
import logging
import os
import platform
import re
import shutil
import sys
import time
from datetime import datetime
from html import unescape
from zoneinfo import ZoneInfo

import httpx

from . import __version__, integrations, protocols
from .agent import Agent
from .browser import Browser
from .config import Settings, get_settings
from .db import DB
from .hub import Hub
from .mcp_client import MCPManager
from .nodes import NodeManager
from .oauth import OAuth
from .people import People
from .plugins import PluginManager
from .presence import PresenceEngine
from .scheduler import Alerts, Scheduler
from .sessions import Sessions
from .telegram_bot import TelegramBot
from .discord_bot import DiscordBot
from .tools import Registry
from .tools.base import Person
from .tools.tracker import latest_metrics
from .voice.pipeline import VoicePipeline
from .voice.stt import STT
from .voice.worker import IsolatedSTT
from .voice.tts import TTS, SpeechStream

log = logging.getLogger("edwin")


class Edwin:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.started = time.time()
        from . import secretbox
        secretbox.init(self.settings.data_path)
        self.db = DB(self.settings.data_path / "edwin.db")
        self.db.seal_secrets = bool(self.settings.encrypt_secrets)
        self.hub = Hub()
        from .netssl import context as _tls
        self.http = httpx.AsyncClient(timeout=30, follow_redirects=True, verify=_tls(),   # Windows' own cert check
                                      headers={"User-Agent": f"Edwin/{__version__} (personal assistant)"})
        self.sessions = Sessions(self.db)
        self.people = People(self)
        from .access import Access
        self.access = Access(self)
        from .contacts import Contacts
        self.contacts = Contacts(self)
        from .addresses import Addresses
        self.addresses = Addresses(self)
        from .faceid import FaceID
        self.faceid = FaceID(self)
        from .vault import Vault
        self.vault = Vault(self)
        self.oauth = OAuth(self)
        self.alerts = Alerts(self)
        self.scheduler = Scheduler(self)
        self.presence = PresenceEngine(self)
        self.browser = Browser(self)
        self.stt = IsolatedSTT(self.settings) if self.settings.voice_isolation else STT(self.settings)
        self.tts = TTS(self)
        self.voice = VoicePipeline(self)
        self.nodes = NodeManager(self)
        self.tools = Registry(self)
        self.plugins = PluginManager(self)
        self.plugins.load_all()
        self.agent = Agent(self)
        from .local_llm import LocalAI
        self.local = LocalAI(self)
        from .phone import Phone
        self.phone = Phone(self)
        from .dashboard import Dashboard
        self.dashboard = Dashboard(self)
        from .locations import Locations
        self.locations = Locations(self)
        from .tunnel import Tunnel
        self.tunnel = Tunnel(self)
        from .sms import SMS
        self.sms = SMS(self)
        from .memories import Memories
        self.memories = Memories(self)
        from .routines import Routines
        self.routines = Routines(self)
        from .hud import HudLooks
        self.hud = HudLooks(self)
        from .widgets import Widgets
        self.widgets = Widgets(self)
        from .modes import Modes
        self.modes = Modes(self)
        self.modes.seed()
        from .missions import Missions
        from .intake import Intake
        self.missions = Missions(self)
        self.intake = Intake(self)
        self.presence.on_transition.append(self._home_automations)
        self.hub.confirm_hook = self.phone.confirm_hook
        self.mcp = MCPManager(self)
        self.telegram = TelegramBot(self)
        self.discord = DiscordBot(self)
        protocols.install_builtins(self.db)

    # ── lifecycle ───────────────────────────────────────────────────
    async def start(self) -> None:
        self.scheduler.start()
        self.presence.start()
        self.telegram.start()
        self.discord.start()
        self.tunnel.start()
        self.routines.start()
        self.missions.start()
        self.encrypt_old_secrets()
        asyncio.get_running_loop().call_later(4, lambda: asyncio.ensure_future(self.nodes.probe_auth(self.nodes.local_name)))
        asyncio.create_task(self.mcp.start())
        if self.settings.stt_provider == "whisper":
            asyncio.create_task(asyncio.to_thread(self.stt.warm))
        if self.settings.speaker_id:
            asyncio.create_task(asyncio.to_thread(self.people.embedder.ready))
        self.ensure_journal_job()
        self.db.log("startup", {"version": __version__})
        log.info("Edwin %s online.", __version__)

    async def stop(self) -> None:
        for w in (getattr(self.stt, "worker", None), getattr(self.people.embedder, "worker", None)):
            if w is not None:
                w.stop()
        await self.browser.close()
        await self.mcp.close()
        await self.http.aclose()

    def ensure_journal_job(self) -> None:
        row = self.db.one("SELECT id FROM jobs WHERE kind='protocol' AND title='journal protocol' AND enabled=1")
        if self.settings.daily_journal and not row:
            from .scheduler import next_run
            spec = {"name": "journal", "daily": self.settings.journal_time or "21:30"}
            self.scheduler.add("protocol", "journal protocol", spec, next_run(spec, time.time(), self.tz), "settings")
        elif not self.settings.daily_journal and row:
            self.scheduler.cancel(row["id"])

    def plugin_setting(self, key: str, default=None):
        return self.settings.get(key, default)

    def on_settings_changed(self) -> None:
        self.db.seal_secrets = bool(self.settings.encrypt_secrets)
        self.ensure_journal_job()
        self.stt.settings = self.settings
        self.hub.broadcast_nowait({"type": "settings"})

    # ── security ──
    def encrypt_old_secrets(self) -> None:
        """Secrets saved by older versions (or before encryption was switched on) are encrypted at start-up, so the
        Security checklist doesn't need a manual "Encrypt now"."""
        if not self.settings.encrypt_secrets:
            return
        try:
            from . import secretbox
            from .config import reseal_all, secrets_report
            if not secretbox.available():
                return
            if secrets_report(self.settings)["plain"]:
                reseal_all(self.settings)
            if self.db.kv_sealed_report()["plain"]:
                self.db.reseal_kv()
        except Exception as ex:
            log.warning("couldn't encrypt older secrets: %s", ex)

    # ── security ──
    @property
    def lockdown_on(self) -> bool:
        """Security lockdown: no web, no calls or texts to anyone but the owner, no sending email or posting."""
        return bool(self.db.kv_get("lockdown", False))

    def set_lockdown(self, on: bool, by: str = "") -> None:
        self.db.kv_set("lockdown", bool(on))
        self.db.log("security", {"lockdown": bool(on), "by": by})
        self.hub.broadcast_nowait({"type": "status", "lockdown": bool(on)})

    async def _home_automations(self, d: dict, old: str, new: str) -> None:
        """Presence zones → place automations for Home (arrive / leave)."""
        who = d.get("owner") or d.get("name", "")
        if new == "away" and old not in ("away", "unknown"):
            await self.routines.on_place(who, "Home", "leave")
        elif old == "away" and new not in ("away", "unknown"):
            await self.routines.on_place(who, "Home", "arrive")

    # ── time & place ────────────────────────────────────────────────
    @property
    def tz(self):
        if self.settings.timezone:
            try:
                return ZoneInfo(self.settings.timezone)
            except Exception:
                pass
        return datetime.now().astimezone().tzinfo

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def public_url(self) -> str:
        if self.settings.public_base_url:
            return self.settings.public_base_url.rstrip("/")
        host = self.settings.host
        if host in ("0.0.0.0", "::"):
            host = network_address() or "localhost"
        return f"http://{host}:{self.settings.port}"

    def phone_link_problem(self) -> str:
        """Why a phone can't reach public_url(), or '' when it should be able to."""
        if self.settings.public_base_url:
            return ""
        if self.settings.host in ("127.0.0.1", "localhost", "::1"):
            return ("Edwin only accepts connections from this computer, so your phone can't use this link. "
                    "Click 'Let phones connect' below (or Settings → Advanced → Host = 0.0.0.0) and restart Edwin.")
        return ""

    async def geocode(self, name: str) -> tuple[float, float, str]:
        cache = self.db.kv_get("geocache", {})
        key = name.lower().strip()
        if key in cache:
            return tuple(cache[key])  # type: ignore[return-value]
        r = await self.http.get("https://geocoding-api.open-meteo.com/v1/search",
                                params={"name": name.split(",")[0].strip(), "count": 5, "language": "en"})
        res = r.json().get("results") or []
        if not res:
            r = await self.http.get("https://nominatim.openstreetmap.org/search",
                                    params={"q": name, "format": "jsonv2", "limit": 1})
            j = r.json()
            if not j:
                raise ValueError(f"Couldn't find a place called {name}")
            out = (float(j[0]["lat"]), float(j[0]["lon"]), j[0]["display_name"].split(",")[0])
        else:
            parts = [p.strip().lower() for p in name.split(",")[1:]]
            best = res[0]
            for c in res:
                hay = f"{c.get('admin1', '')} {c.get('country_code', '')} {c.get('country', '')}".lower()
                if parts and all(p in hay for p in parts):
                    best = c
                    break
            out = (best["latitude"], best["longitude"],
                   ", ".join(x for x in (best["name"], best.get("admin1", ""), best.get("country_code", "")) if x))
        cache[key] = list(out)
        self.db.kv_set("geocache", cache)
        return out

    async def home_coords(self) -> tuple[float, float, str]:
        s = self.settings
        if s.home_lat or s.home_lon:
            return s.home_lat, s.home_lon, s.city or "home"
        if s.city:
            return await self.geocode(", ".join(x for x in (s.city, s.region, s.country) if x))
        raise ValueError("Home location isn't set — add your city in Settings → General.")

    @staticmethod
    def html_to_text(html: str) -> str:
        t = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", html)
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", t)
        t = re.sub(r"<[^>]+>", " ", t)
        t = unescape(t)
        t = re.sub(r"[ \t]+", " ", t)
        return re.sub(r"\n\s*\n+", "\n\n", t).strip()

    # ── talking to the user outside a conversation ─────────────────
    def primary_client(self):
        huds = [c for c in self.hub.clients.values() if c.kind == "hud" and c.voice_out]
        if not huds:
            return None
        return max(huds, key=lambda c: getattr(c, "last_active", c.connected))

    def voice_speaker_for(self, session_id: str):
        c = self.primary_client()
        if not c or self.standby_on:
            return None
        stream = SpeechStream(self, c.id)
        self.voice.streams[c.id] = stream

        async def on_text(delta: str):
            await stream.feed(delta)
        on_text.stream = stream  # type: ignore[attr-defined]
        return on_text

    async def system_turn(self, prompt: str, person: Person, session_id: str = "main", speak: bool = True) -> str:
        """An internal event (presence, schedule) that Edwin should respond to (out loud when someone's there)."""
        if self.standby_on:
            self.standby_hold("Missed event", prompt.split(". Engage")[0][:160])
            return ""
        cb = self.voice_speaker_for(session_id) if speak else None
        out = await self.agent.respond(session_id, prompt, person, source="event", internal=True, on_text=cb)
        if cb is not None:
            await cb.stream.flush()  # type: ignore[attr-defined]
        if speak and not self.primary_client():
            await self.notify(self.settings.assistant_name, out.split("\n---")[0][:500], speak=False)
        return out

    # ── update protocol ─────────────────────────────────────────────
    def run_update_protocol(self, by: str = "") -> str:
        """Start an update immediately (no confirmation). Callers check that the person is the owner."""
        import sys
        from .updater import start_background
        if (self.data_path_update_log().exists()
                and time.time() - self.data_path_update_log().stat().st_mtime < 60
                and "@@STEP restart" not in self.data_path_update_log().read_text(errors="replace")
                and "@@FAIL" not in self.data_path_update_log().read_text(errors="replace")):
            return "already running"
        self.db.log("protocol", {"name": "update", "by": by})
        start_background([sys.executable, "-m", "edwin", "update"], self.data_path_update_log(), self.hub)
        return "started"

    def data_path_update_log(self):
        return self.settings.data_path / "update.log"

    # ── standby ─────────────────────────────────────────────────────
    @property
    def standby_on(self) -> bool:
        return bool((self.db.kv_get("standby", {}) or {}).get("on"))

    def set_standby(self, on: bool) -> list[dict]:
        """Standby: Edwin keeps running but stays silent and ignores everything except "Edwin, wake up".
        Returns what was held while he was in standby (when turning it off)."""
        cur = self.db.kv_get("standby", {}) or {}
        held = cur.get("held", []) if not on else []
        self.db.kv_set("standby", {"on": on, "since": time.time(), "held": []} if on else {"on": False})
        self.hub.broadcast_nowait({"type": "status", "standby": on})
        return held

    def standby_hold(self, title: str, body: str = "") -> None:
        cur = self.db.kv_get("standby", {}) or {}
        if not cur.get("on"):
            return
        cur.setdefault("held", []).append({"title": title, "body": body[:300], "ts": time.time()})
        cur["held"] = cur["held"][-50:]
        self.db.kv_set("standby", cur)

    async def notify(self, title: str, body: str, priority: str = "normal", push: bool = True,
                     speak: bool = False) -> list[str]:
        sent = ["hud"]
        focus = self.db.kv_get("focus_until", 0)
        held = focus and time.time() < focus and priority not in ("high", "urgent")
        if self.standby_on:
            self.standby_hold(title, body)   # shown silently now, summarised when he wakes
            speak = False
        await self.hub.emit({"type": "notification", "title": title, "body": body, "priority": priority,
                             "held": bool(held)})
        self.db.log("notification", {"title": title, "body": body})
        if speak and not held and self.primary_client():
            from .voice.tts import say
            await say(self, self.primary_client().id, body)
            sent.append("voice")
        if push and not held:
            s = self.settings
            if integrations.BY_ID["ntfy"].enabled(s):
                try:
                    prio = {"low": "2", "normal": "3", "high": "4", "urgent": "5"}.get(priority, "3")
                    await self.http.post(f"{s.ntfy_server.rstrip('/')}/{s.ntfy_topic}", content=body.encode(),
                                         headers={"Title": title.encode("ascii", "ignore").decode(), "Priority": prio})
                    sent.append("phone")
                except Exception:
                    pass
            if integrations.BY_ID["telegram"].enabled(s) and priority in ("high", "urgent") and self.telegram.allowed():
                try:
                    await self.telegram.send(sorted(self.telegram.allowed())[0], f"{title}: {body}")
                    sent.append("telegram")
                except Exception:
                    pass
        return sent

    async def inbox_add(self, title: str, result: str, session: str | None) -> None:
        box = self.db.kv_get("inbox", [])
        box.append({"title": title, "result": (result or "")[:3000], "ts": time.time(), "seen": False})
        self.db.kv_set("inbox", box[-20:])

    # ── context for every turn ──────────────────────────────────────
    def apply_settings(self, changes: dict) -> None:
        """Save settings (HUD or voice). Renaming the assistant renames the wake word (unless it was customised)
        and the desktop shortcuts."""
        from .config import update_settings
        from .names import app_name, split_names
        s = self.settings
        old_name, old_app = s.assistant_name, s.app_name
        changes = dict(changes)
        if changes.get("assistant_name") and "wake_word" not in changes:
            ws = split_names(s.wake_word)
            if not ws or ws[0].lower() == (old_name or "").lower():
                changes["wake_word"] = ", ".join([changes["assistant_name"].strip()] + ws[1:])
        update_settings(changes)
        self.on_settings_changed()
        if (s.assistant_name, s.app_name) != (old_name, old_app):
            from . import shortcuts
            try:
                asyncio.get_running_loop().run_in_executor(None, shortcuts.rename, old_app or old_name or "Edwin",
                                                           app_name(s))
            except RuntimeError:
                pass

    # ── names ──
    def wake_names(self, agents: bool = True) -> list[str]:
        """Names that wake the assistant (plus agent names when call-outs are on)."""
        from .names import wake_names
        extra = list(self.people.assistant_names().values())
        if agents and self.settings.agent_callout and getattr(self, "modes", None):
            extra += self.modes.agent_names()
        return wake_names(self.settings, extra)

    def name_for(self, person: Person | None) -> str:
        """What this person calls the assistant (their own name for him, or the usual one)."""
        if person is not None and person.id is not None:
            own = self.people.assistant_names().get(person.id)
            if own:
                return own
        return self.settings.assistant_name or "Edwin"

    def dynamic_context(self, person: Person, session_id: str) -> str:
        from . import prompts
        mem = []
        if person.role != "guest":
            mem = self.db.query("SELECT content FROM memories WHERE person_id IS ? OR person_id IS NULL "
                                "ORDER BY id DESC LIMIT 60", (person.id,))
        extra = []
        box = self.db.kv_get("inbox", [])
        unseen = [b for b in box if not b["seen"]]
        if unseen:
            extra.append("# Background results not yet reported to the user\n" + "\n".join(
                f"- {b['title']}: {b['result'][:800]}" for b in unseen[-5:]))
            for b in box:
                b["seen"] = True
            self.db.kv_set("inbox", box)
        meta = self.sessions.meta(session_id)
        pz = self.modes.current(person, session_id)
        others = [n for n in self.modes.agent_names() if not pz or n != pz.get("agent")]
        if not pz and others:
            extra.append(f"# You are {self.name_for(person)} (normal mode) — not one of the agents ({', '.join(others)}). "
                         "Earlier replies in this conversation may have come from one of them: don't continue as them "
                         "or sign as them.")
        if pz:
            who = (f" — you are the agent called {pz['agent']} (introduce yourself as {pz['agent']}, "
                   f"{self.settings.assistant_name}'s {pz['name'].lower()} agent)") if pz.get("agent") else ""
            extra.append(f"# Active mode: {pz['name']}{who}\n{pz.get('instructions', '')}\n(Say so if asked what "
                         "mode you're in. 'Switch to normal', another mode or another agent's name changes it.)")
        if self.modes.channel_agent(session_id) is not None:
            where = ("this Discord channel" if session_id.startswith("dc-") else
                     "a background mission" if session_id.startswith("mission-") else "this agent's own app page")
            team = ", ".join(f"{self.modes.label(m)} ({m['name'].lower()})" for m in self.modes.all()
                             if m is not pz and self.modes.label(m) != self.modes.label(pz))
            extra.append(f"# This conversation ({where}) is answered by {self.modes.label(pz)}. It's separate from the "
                         f"HUD's active agent. The team you can hand work to with ask_agent: "
                         + ", ".join(([f"{self.settings.assistant_name} (general)"] if pz else []) + ([team] if team else []))
                         + ".")
        if meta.get("instructions"):
            extra.append(f"# Project instructions for this conversation\n{meta['instructions']}")
        if session_id.startswith("tmp-"):
            extra.append("TEMPORARY CHAT: don't save memories from this conversation and don't reference it later.")
        gaccts = self.oauth.accounts("google") if self.access.can_see(person, "email") or \
            self.access.can_see(person, "calendar") or self.access.can_see(person, "business") else []
        gaccts = [a for a in gaccts if self.access.google_ok(person, a["label"])]
        if len(gaccts) > 1:
            extra.append("# Google accounts (pass account=<nickname> to Gmail/Calendar tools; searches cover all)\n" +
                         "\n".join(f"- {a['label']}" + (f" <{a['email']}>" if a.get("email") else "") +
                                    (" (default)" if a.get("default") else "") for a in gaccts))
        if self.standby_on:
            extra.append("STANDBY is on: the user typed to you, which ends standby.")
        call_note = self.phone.context_note(session_id) or self.sms.context_note(session_id)
        if call_note:
            extra.append(call_note)
        if session_id.startswith("auto-"):
            extra.append("# This turn was started by one of the person's automations, not by them typing. Do the "
                         "task, then reply with the short result only.")
        if self.lockdown_on:
            extra.append("SECURITY LOCKDOWN is on: no web access, no calls or texts to anyone but the owner, no "
                         "sending email or posting messages. If asked, explain it can be turned off in Settings → "
                         "Security.")
        if self.db.kv_get("privacy_mode", False):
            extra.append("PRIVACY LOCKDOWN is active: owner-only, microphones muted.")
        if person.role == "guest":
            extra.append("The speaker is a guest: be polite and helpful with general questions; do not reveal "
                         "private information (calendar, email, finances, memories, presence, people).")
        rules = self.access.context(person)
        if rules:
            extra.append(rules)
        own = self.name_for(person)
        if own != (self.settings.assistant_name or "Edwin"):
            extra.append(f"# Your name with {person.name}\n{person.name} calls you {own}. With {person.name} you ARE "
                         f"{own}: introduce yourself, sign off and refer to yourself as {own}, never as "
                         f"{self.settings.assistant_name}.")
        presence = self.presence.summary() if self.access.can_see(person, "location") else []
        trackers = latest_metrics(self.db)[:12] if self.access.can_see(person, "reminders") else []
        jobs = self.scheduler.upcoming(6) if self.access.can_see(person, "reminders") else []
        return prompts.build_dynamic_context(
            settings=self.settings, now=self.now(), person=person,
            people=self.people.list() if person.role == "owner" or (person.role != "guest" and
                                                                     self.access.profile(person.id) is None) else [],
            memories=list(reversed(mem)), protocols=protocols.list_protocols(self.db), trackers=trackers,
            presence=presence, jobs=jobs, session_summary=self.sessions.summary(session_id), extra="\n".join(extra))

    # ── status ──────────────────────────────────────────────────────
    def usage_today(self) -> dict:
        start = self.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        r = self.db.one("SELECT COALESCE(SUM(cost),0) c, COALESCE(SUM(input+output),0) t FROM usage WHERE ts>=?", (start,))
        budget = self.settings.daily_budget_usd or 0
        return {"cost_today": round(r["c"], 4), "tokens_today": r["t"], "budget": budget,
                "power": max(0.0, 1 - (r["c"] / budget)) if budget else 1.0}

    async def diagnostics(self) -> dict:
        import psutil
        s = self.settings
        disk = shutil.disk_usage(str(s.data_path))
        api_ok = "no key"
        if s.anthropic_api_key:
            try:
                await self.agent.client.models.list(limit=1)
                api_ok = "ok"
            except Exception as ex:
                api_ok = f"error: {type(ex).__name__}"
        return {
            "version": __version__, "safe_mode": os.environ.get("EDWIN_SAFE_MODE") == "1", "uptime_min": round((time.time() - self.started) / 60, 1),
            "host": {"os": f"{platform.system()} {platform.release()}", "python": sys.version.split()[0],
                     "cpu_percent": psutil.cpu_percent(interval=0.3), "memory_percent": psutil.virtual_memory().percent,
                     "disk_free_gb": round(disk.free / 1e9, 1)},
            "model": {"api": api_ok, "model": s.model, "deep_model": s.deep_model, "effort": s.effort},
            "voice": {"stt": "whisper " + s.whisper_model if self.stt.available else (self.stt.error or "browser"),
                      "tts": s.tts_provider + (f" ({self.tts.error})" if self.tts.error else ""),
                      "speaker_id": self.people.engine.backend + (f" ({self.people.engine.error})" if self.people.engine.error else ""),
                      "isolated_engines": self.settings.voice_isolation,
                      "enrolled_voices": len(self.people.voice_enrolled())},
            "browser": "ready" if self.browser.page else ("available" if self.browser.available else self.browser.error),
            "integrations": {i["id"]: ("on" if i["enabled"] else ("needs setup" if i["switched_on"] else "off"))
                             for i in integrations.status(s)},
            "google": (", ".join(a["label"] for a in self.oauth.accounts("google")) or "not connected"),
            "quickbooks": "connected" if self.oauth.connected("quickbooks") else "not connected",
            "telegram": self.telegram.status, "discord_bot": self.discord.status, "mcp": self.mcp.status,
            "presence": {"devices": len(self.presence.devices()), "lan_scan": s.presence_lan_scan,
                         "ble_scan": s.presence_ble_scan and self.presence.ble.available,
                         "ble_error": self.presence.ble.error},
            "scheduler": {"active_jobs": self.db.one("SELECT COUNT(*) n FROM jobs WHERE enabled=1")["n"]},
            "clients_connected": len(self.hub.clients),
            "computers": self.nodes.list(),
            "spend": self.usage_today(),
            "tools_active": len(self.tools.active()),
            "plugins": {p["id"]: p["status"] + (f" ({p['error']})" if p.get("error") else "") for p in self.plugins.list()},
        }


def network_address() -> str:
    """This machine's Tailscale address if it has one (works away from home), otherwise its home-network IP."""
    import socket
    try:
        import psutil
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family == socket.AF_INET and a.address.startswith("100.") and 64 <= int(a.address.split(".")[1]) <= 127:
                    return a.address
    except Exception:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.connect(("10.255.255.255", 1))
            ip = so.getsockname()[0]
            return "" if ip.startswith("127.") else ip
    except Exception:
        return ""
