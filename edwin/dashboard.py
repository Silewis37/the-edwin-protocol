"""Live data for the HUD's command-center panels: systems, monitor, timeline, memory stats, feed, weather, network.

Everything here is cheap: no model calls. Slow lookups (weather, calendar, network) are cached.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

WMO = {0: ("Clear", "☀"), 1: ("Mostly clear", "🌤"), 2: ("Partly cloudy", "⛅"), 3: ("Overcast", "☁"), 45: ("Fog", "🌫"),
       48: ("Fog", "🌫"), 51: ("Drizzle", "🌦"), 53: ("Drizzle", "🌦"), 55: ("Drizzle", "🌦"), 61: ("Rain", "🌧"),
       63: ("Rain", "🌧"), 65: ("Heavy rain", "🌧"), 66: ("Freezing rain", "🌧"), 67: ("Freezing rain", "🌧"),
       71: ("Snow", "🌨"), 73: ("Snow", "🌨"), 75: ("Heavy snow", "❄"), 77: ("Snow", "🌨"), 80: ("Showers", "🌦"),
       81: ("Showers", "🌦"), 82: ("Heavy showers", "🌧"), 85: ("Snow showers", "🌨"), 86: ("Snow showers", "🌨"),
       95: ("Thunderstorm", "⛈"), 96: ("Thunderstorm", "⛈"), 99: ("Thunderstorm", "⛈")}


class Dashboard:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self._cache: dict[str, tuple[float, object]] = {}

    async def _cached(self, key: str, ttl: float, fn):
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        try:
            val = await fn()
        except Exception as ex:
            val = {"error": str(ex)[:160]}
        self._cache[key] = (time.time(), val)
        return val

    # ── pieces ──
    def monitor(self) -> dict:
        import psutil
        s = self.edwin.settings
        disk = shutil.disk_usage(str(s.data_path))
        return {"cpu": round(psutil.cpu_percent(interval=None)), "ram": round(psutil.virtual_memory().percent),
                "disk": round(100 * disk.used / disk.total), "disk_free_gb": round(disk.free / 1e9),
                "uptime_min": round((time.time() - self.edwin.started) / 60)}

    def systems(self) -> list[dict]:
        """name, detail, level: ok | warn | off — the 'AI core overview' list."""
        e, s = self.edwin, self.edwin.settings
        loc = e.local
        out = []
        if loc.configured() and loc.mode == "local":
            out.append({"id": "ai", "name": "AI core", "detail": f"Local · {s.local_model}", "level": "ok"})
        elif s.anthropic_api_key:
            model = s.model.replace("claude-", "").replace("-", " ").title()
            extra = f" + local {s.local_model}" if loc.configured() and loc.mode in ("smart", "fallback") else ""
            out.append({"id": "ai", "name": "AI core", "detail": model + extra, "level": "ok"})
        else:
            out.append({"id": "ai", "name": "AI core", "detail": "No API key", "level": "warn"})
        stt = "Whisper" if e.stt.available else "Browser recognition"
        tts = {"edge": "Microsoft voice", "browser": "Browser voice", "elevenlabs": "ElevenLabs", "openai": "OpenAI voice",
               "none": "Silent"}.get(s.tts_provider, s.tts_provider)
        out.append({"id": "voice", "name": "Voice", "detail": f"{stt} · {tts}",
                    "level": "ok" if e.stt.available and not e.tts.error else "warn"})
        n_mem = e.db.one("SELECT COUNT(*) n FROM memories")["n"]
        out.append({"id": "memory", "name": "Memory", "detail": f"{n_mem:,} stored", "level": "ok"})
        if loc.configured():
            out.append({"id": "local", "name": "Local AI", "detail": f"{loc.mode.title()} · {s.local_model}",
                        "level": "warn" if loc.last_error else "ok"})
        else:
            out.append({"id": "local", "name": "Local AI", "detail": "Off", "level": "off"})
        missing = e.phone.configured()
        out.append({"id": "phone", "name": "Phone line", "detail": s.phone_number if not missing else "Not set up",
                    "level": "ok" if not missing else "off"})
        from . import integrations
        st = integrations.status(s)
        on = sum(1 for i in st if i["enabled"])
        need = sum(1 for i in st if i["switched_on"] and not i["enabled"])
        out.append({"id": "integrations", "name": "Integrations", "detail": f"{on} active" + (f" · {need} need setup" if need else ""),
                    "level": "ok"})
        t = getattr(e, "tunnel", None)
        if t and t.managed():
            lbl = {"ok": "Online", "fixed": "Online (restored)", "unknown": "Checking…", "needs_login": "Tailscale signed out",
                   "stopped": "Tailscale off", "no_funnel": "Funnel not enabled", "not_installed": "Tailscale missing",
                   "off": "Funnel off"}.get(t.state, "Down · see Settings")
            out.append({"id": "remote", "name": "Remote access", "detail": lbl,
                        "level": "ok" if t.state in ("ok", "fixed") else "off" if t.state == "unknown" else "warn"})
        nodes = e.nodes.list()        # this computer + every connected node
        out.append({"id": "computers", "name": "Computers", "detail": f"{len(nodes)} online", "level": "ok"})
        if e.standby_on:
            out.append({"id": "standby", "name": "Standby", "detail": "Waiting for “wake up”", "level": "warn"})
        return out

    def memory_stats(self) -> dict:
        db = self.edwin.db
        start = self.edwin.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        q = lambda sql, *a: db.one(sql, a)["n"]  # noqa: E731
        return {"memories": q("SELECT COUNT(*) n FROM memories"),
                "turns_today": q("SELECT COUNT(*) n FROM activity WHERE kind='turn' AND ts>=?", start),
                "tools_today": q("SELECT COUNT(*) n FROM activity WHERE kind='tool' AND ts>=?", start),
                "conversations": q("SELECT COUNT(*) n FROM sessions WHERE id NOT LIKE 'tmp-%' AND id NOT LIKE 'bg-%' AND id NOT LIKE 'call-%'"),
                "people": len(self.edwin.people.list())}

    def feed(self, limit: int = 14) -> list[dict]:
        rows = self.edwin.db.query(
            "SELECT ts, kind, data FROM activity WHERE kind IN ('notification','phone_call','protocol','presence','vpn',"
            "'app_launch','alert','place') ORDER BY id DESC LIMIT ?", (limit,))
        out = []
        for r in rows:
            try:
                d = json.loads(r["data"]) if isinstance(r["data"], str) else (r["data"] or {})
            except ValueError:
                d = {}
            k = r["kind"]
            if k == "notification" and d.get("title") == "Places":
                continue                                   # the 'place' entry already shows it
            if k == "notification":
                title, body, tag = d.get("title", ""), d.get("body", ""), "info"
            elif k == "phone_call":
                title, body, tag = f"Call — {d.get('name') or d.get('number', '')}: {d.get('outcome', '')}", d.get("summary", ""), "call"
            elif k == "protocol":
                title, body, tag = f"{str(d.get('name', '')).title()} protocol", f"by {d.get('by', '')}", "protocol"
            elif k == "presence":
                frm, to = d.get("from", ""), d.get("to", "")
                title = f"{d.get('device', 'Phone')}: {to}" if to else "Presence"
                body, tag = (f"was {frm}" if frm and frm != "unknown" else ""), "presence"
            elif k == "vpn":
                title, body, tag = f"VPN {d.get('action', '')} {d.get('profile', '')}".strip(), d.get("computer", ""), "vpn"
            elif k == "app_launch":
                title, body, tag = f"Launched {d.get('name', d.get('app', ''))}", d.get("computer", ""), "app"
            elif k == "place":
                title, body, tag = d.get("title", "Place"), (f"from {d['from']}" if d.get("from") and d.get("to") else ""), "place"
            else:
                title, body, tag = d.get("title", k), d.get("body", ""), k
            warn = any(w in (title + body).lower() for w in ("fail", "error", "overdue", "down", "missed"))
            out.append({"ts": r["ts"], "title": str(title)[:120], "body": str(body)[:200], "tag": tag,
                        "level": "warn" if warn else "info"})
        return out

    async def timeline(self) -> list[dict]:
        """Today's calendar events (all Google accounts) + Edwin's scheduled jobs, in time order."""
        e = self.edwin
        now = e.now()
        end = now.replace(hour=23, minute=59, second=59)
        items = []
        for j in e.scheduler.upcoming(20):
            try:
                when = datetime.fromtimestamp(j["next_run"], e.tz)
            except Exception:
                continue
            if when <= end:
                items.append({"ts": when.timestamp(), "time": when.strftime("%I:%M %p").lstrip("0"), "title": j["title"],
                              "kind": j["kind"]})
        cal = await self._cached("calendar", 300, self._calendar_today)
        if isinstance(cal, list):
            items += cal
        items.sort(key=lambda x: x["ts"])
        for it in items:
            mins = (it["ts"] - now.timestamp()) / 60
            it["when"] = ("done" if it.get("end_ts", it["ts"]) < now.timestamp() else
                          "now" if mins <= 0 else f"in {int(mins)} min" if mins < 60 else f"in {int(mins // 60)}h {int(mins % 60)}m")
        return items[:10]

    async def _calendar_today(self) -> list[dict]:
        e = self.edwin
        if not e.oauth.accounts("google"):
            return []
        from .integrations import BY_ID
        if not BY_ID["google"].enabled(e.settings):
            return []
        now = e.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        out = []
        for acct in e.oauth.accounts("google"):
            try:
                tok = await e.oauth.access_token("google", acct["slug"])
                r = await e.http.get("https://www.googleapis.com/calendar/v3/calendars/primary/events", timeout=15,
                                     headers={"Authorization": f"Bearer {tok}"},
                                     params={"timeMin": start.isoformat(), "timeMax": (start + timedelta(days=1)).isoformat(),
                                             "singleEvents": "true", "orderBy": "startTime", "maxResults": 25})
                for ev in r.json().get("items", []):
                    st = ev.get("start", {}).get("dateTime")
                    en = ev.get("end", {}).get("dateTime")
                    if not st:
                        continue          # all-day events are skipped on the timeline
                    t = datetime.fromisoformat(st).astimezone(e.tz)
                    t2 = datetime.fromisoformat(en).astimezone(e.tz) if en else t
                    out.append({"ts": t.timestamp(), "end_ts": t2.timestamp(), "time": t.strftime("%I:%M %p").lstrip("0"),
                                "title": ev.get("summary", "(no title)"), "kind": "event",
                                "account": acct["label"] if len(e.oauth.accounts("google")) > 1 else ""})
            except Exception:
                continue
        return out

    async def _weather(self) -> dict:
        e = self.edwin
        lat, lon, label = await e.home_coords()
        imperial = e.settings.units == "imperial"
        q = {"latitude": lat, "longitude": lon, "timezone": "auto", "current": "temperature_2m,weather_code,is_day",
             "daily": "temperature_2m_max,temperature_2m_min", "forecast_days": 1}
        if imperial:
            q["temperature_unit"] = "fahrenheit"
        r = await e.http.get("https://api.open-meteo.com/v1/forecast", params=q, timeout=12)
        d = r.json()
        c = d["current"]
        text, icon = WMO.get(int(c.get("weather_code", 0)), ("—", "·"))
        if not c.get("is_day", 1) and icon in ("☀", "🌤"):
            icon = "☾"
        u = "°F" if imperial else "°C"
        return {"place": label, "temp": f"{round(c['temperature_2m'])}{u}", "text": text, "icon": icon,
                "hi": f"{round(d['daily']['temperature_2m_max'][0])}°", "lo": f"{round(d['daily']['temperature_2m_min'][0])}°"}

    async def _network(self) -> dict:
        t0 = time.time()
        try:
            r = await self.edwin.http.get("https://api.anthropic.com/", timeout=6)
            ms = round((time.time() - t0) * 1000)
            ok = r.status_code < 500
        except Exception:
            return {"online": False, "label": "Offline", "ms": None}
        return {"online": ok, "ms": ms, "label": "Excellent" if ms < 150 else "Good" if ms < 400 else "Slow"}

    # ── all together ──
    async def build(self) -> dict:
        weather, network, timeline = await asyncio.gather(
            self._cached("weather", 900, self._weather), self._cached("network", 60, self._network), self.timeline())
        systems = self.systems()
        warn = [x["name"] for x in systems if x["level"] == "warn"]
        if isinstance(network, dict) and network.get("online") is False:
            warn.append("Network")
        return {"status": "OPTIMAL" if not warn else "ATTENTION", "attention": warn, "systems": systems,
                "monitor": self.monitor(), "memory": self.memory_stats(), "timeline": timeline, "feed": self.feed(),
                "weather": weather, "network": network, "spend": self.edwin.usage_today(),
                "version": __import__("edwin").__version__}
