"""HUD widgets: a tile for every integration (weather, markets, sports, news, calendar, email, tasks, lists, home,
phone, QuickBooks, GitHub, TV, local AI, security) plus "Custom" (any of Edwin's read-only tools).

The HUD customizer picks which widgets show, their order and their options. Data comes from here as
{title, lines: [{t, v, s}], updated, error, setup}, cached for a few minutes so the HUD never hammers an API.
"""
from __future__ import annotations

import json
import re
import time
from datetime import timedelta
from typing import TYPE_CHECKING

from . import integrations

if TYPE_CHECKING:
    from .app import Edwin

# type → label, integration it needs (None = always), refresh seconds, options the customizer shows, how to fetch
CATALOG: dict[str, dict] = {
    "weather": {"label": "Weather", "integ": "weather", "ttl": 900, "opts": []},
    "air": {"label": "Air quality", "integ": "weather", "ttl": 1800, "opts": [], "tool": "air_quality"},
    "markets": {"label": "Stocks", "integ": "markets", "ttl": 300, "tool": "stock_quote",
                "opts": [["symbols", "Symbols (comma-separated, blank = your watchlist)"]]},
    "crypto": {"label": "Crypto", "integ": "markets", "ttl": 300, "tool": "crypto_price",
               "opts": [["coins", "Coins (comma-separated)", "bitcoin, ethereum"]]},
    "sports": {"label": "Sports", "integ": "sports", "ttl": 600, "tool": "sports_scores",
               "opts": [["league", "League (nfl, nba, mlb, nhl, epl…)", "nfl"], ["team", "Team (optional)"]]},
    "news": {"label": "Headlines", "integ": "news", "ttl": 1800, "tool": "news_headlines",
             "opts": [["topic", "Topic (blank = top stories)"]]},
    "calendar": {"label": "Agenda", "integ": "google", "ttl": 300, "opts": [["days", "Days ahead", "3"]]},
    "email": {"label": "Inbox", "integ": "google", "ttl": 300, "opts": [["query", "Gmail search", "in:inbox is:unread"]]},
    "tasks": {"label": "Todoist", "integ": "todoist", "ttl": 600, "tool": "todo_list",
              "opts": [["filter", "Filter", "today | overdue"]]},
    "lists": {"label": "Lists", "integ": None, "ttl": 30, "opts": [["list", "List name (blank = all)"]]},
    "home": {"label": "Home", "integ": "homeassistant", "ttl": 60, "tool": "home_states",
             "opts": [["domain", "Devices (light, climate, lock, sensor…)", "light"], ["query", "Name contains"]]},
    "phone": {"label": "Calls & texts", "integ": "phone", "ttl": 60, "opts": []},
    "quickbooks": {"label": "QuickBooks", "integ": "quickbooks", "ttl": 3600, "tool": "quickbooks_report",
                   "opts": [["report", "Report", "ProfitAndLoss"], ["date_macro", "Period", "This Month"]]},
    "github": {"label": "GitHub", "integ": "github", "ttl": 600, "tool": "github",
               "opts": [["what", "Show (repos, issues, pulls, commits, actions, notifications)", "repos"],
                        ["query", "Repository (owner/name) or search"]]},
    "tv": {"label": "TV tonight", "integ": "tv", "ttl": 3600, "tool": "tv_schedule", "opts": []},
    "world": {"label": "Earthquakes", "integ": "world", "ttl": 1800, "tool": "earthquakes", "opts": []},
    "localai": {"label": "Local AI", "integ": None, "ttl": 30, "opts": []},
    "security": {"label": "Security", "integ": None, "ttl": 60, "opts": []},
    "custom": {"label": "Custom", "integ": None, "ttl": 600,
               "opts": [["tool", "Edwin tool (e.g. stock_history, holidays, iss_location)"], ["args", "Options as JSON",
                                                                                            "{}"]]},
}
# tools a Custom widget may run: only ones that read (never send, change, buy or delete)
READ_ONLY = re.compile(r"^(weather|weather_alerts|air_quality|sports_\w+|stock_\w+|crypto_price|currency_convert|"
                       r"news_headlines|hacker_news|wikipedia|define_word|holidays|earthquakes|iss_location|nasa_apod|"
                       r"aircraft_overhead|tv_schedule|site_check|drive_time|calendar_list|gmail_search|todo_list|"
                       r"home_states|quickbooks_report|quickbooks_query|github|track_list|track_query|schedule_list|"
                       r"list_show|presence_status|phone_calls|call_notes|system_status|usage_report|computers_list|"
                       r"automation_list|sheets_read)$")


def _lines(text: str, n: int = 8) -> list[dict]:
    out = []
    for raw in (text or "").split("\n---")[0].splitlines():
        t = re.sub(r"(\*\*|__|`|^#+\s*|^\s*[-*•]\s+|^\|\s*|\s*\|$)", "", raw.strip()).strip()
        if not t or set(t) <= set("-|: "):
            continue
        t = re.sub(r"\s*\|\s*", " · ", t)
        m = re.match(r"^([^:]{2,40}):\s+(.{1,80})$", t)
        out.append({"t": m.group(1), "v": m.group(2)} if m else {"t": t[:140]})
        if len(out) >= n:
            break
    return out


class Widgets:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.cache: dict[str, tuple[float, dict]] = {}

    def catalog(self) -> list[dict]:
        s = self.edwin.settings
        out = []
        for k, w in CATALOG.items():
            integ = integrations.BY_ID.get(w["integ"]) if w["integ"] else None
            ok = integ is None or integ.enabled(s)
            if k == "phone":
                ok = ok and not self.edwin.phone.configured()
            out.append({"type": k, "label": w["label"], "available": ok, "integration": w["integ"] or "",
                        "integration_name": integ.name if integ else "", "opts": w["opts"]})
        return out

    async def data(self, wtype: str, args: dict | None = None, fresh: bool = False) -> dict:
        w = CATALOG.get(wtype)
        if not w:
            return {"error": "Unknown widget."}
        args = {k: v for k, v in (args or {}).items() if isinstance(v, (str, int, float)) and str(v).strip()}
        for opt in w["opts"]:                    # a tile added without options uses the defaults (Sports → nfl)
            if len(opt) > 2 and opt[0] not in args and opt[2] and " | " not in opt[2]:
                args[opt[0]] = opt[2]
        key = wtype + json.dumps(args, sort_keys=True)
        hit = self.cache.get(key)
        if hit and not fresh and time.time() - hit[0] < w["ttl"]:
            return hit[1]
        e, s = self.edwin, self.edwin.settings
        integ = integrations.BY_ID.get(w["integ"]) if w["integ"] else None
        if integ is not None and not integ.enabled(s):
            return {"title": w["label"], "lines": [], "setup": w["integ"],
                    "error": f"Set up {integ.name} first (Settings → Integrations)."}
        try:
            out = await getattr(self, f"_{wtype}", self._tool)(w, args)
        except Exception as ex:
            out = {"lines": [], "error": f"{type(ex).__name__}: {str(ex)[:160]}"}
        out.setdefault("title", w["label"])
        out["updated"] = time.time()
        if not out.get("error"):
            self.cache[key] = (time.time(), out)
        return out

    # ── generic: run one of Edwin's tools as the owner and show its first lines ──
    async def _run(self, name: str, a: dict) -> str:
        from .tools.base import ToolContext, call_handler
        t = self.edwin.tools.get(name)
        if t is None:
            raise RuntimeError(f"{name} isn't available (switched off, or its integration isn't set up).")
        r = await call_handler(t, a, ToolContext(edwin=self.edwin, session_id="widgets", person=self.edwin.people.owner()))
        if r.is_error:
            raise RuntimeError(str(r.content)[:200])
        return r.content if isinstance(r.content, str) else " ".join(b.get("text", "") for b in r.content
                                                                       if isinstance(b, dict))

    async def _tool(self, w: dict, a: dict) -> dict:
        args = dict(a)
        for k in ("symbols", "coins"):
            if isinstance(args.get(k), str):
                args[k] = [x.strip() for x in args[k].split(",") if x.strip()]
        return {"lines": _lines(await self._run(w["tool"], args))}

    async def _custom(self, w: dict, a: dict) -> dict:
        name = str(a.get("tool", "")).strip()
        if not READ_ONLY.match(name):
            return {"lines": [], "error": "Pick one of Edwin's read-only tools (e.g. stock_history, holidays, "
                                          "iss_location, track_list)."}
        try:
            args = json.loads(a.get("args") or "{}")
        except ValueError:
            return {"lines": [], "error": "Options must be JSON, e.g. {\"symbol\": \"AAPL\"}."}
        return {"title": name.replace("_", " ").capitalize(), "lines": _lines(await self._run(name, args), 10)}

    # ── structured ones ──
    async def _weather(self, w, a) -> dict:
        from .routines import WMO
        d = await self.edwin.routines.forecast()
        deg = "°" if d["imperial"] else "°C"
        lines = [{"t": "Today", "v": f"{round(d['temperature_2m_min'][0])}{deg} → {round(d['temperature_2m_max'][0])}{deg}",
                  "s": WMO.get(d["weather_code"][0], "")},
                 {"t": "Rain", "v": f"{d['precipitation_probability_max'][0] or 0}%"},
                 {"t": "Tomorrow", "v": f"{round(d['temperature_2m_min'][1])}{deg} → {round(d['temperature_2m_max'][1])}{deg}",
                  "s": WMO.get(d["weather_code"][1], "")}]
        if (d["precipitation_probability_max"][1] or 0) >= 50:
            lines.append({"t": "Heads up", "v": f"{d['precipitation_probability_max'][1]}% rain tomorrow", "st": "warn"})
        return {"big": f"{round(d['temperature_2m_max'][0])}{deg}", "lines": lines}

    async def _calendar(self, w, a) -> dict:
        g = getattr(self.edwin, "google", None)
        if not g or not g.connected():
            return {"lines": [], "setup": "google", "error": "Connect Google first (Settings → Integrations)."}
        now = self.edwin.now()
        days = max(1, min(14, int(a.get("days") or 3)))
        evs = await g.events(now, now.replace(hour=0, minute=0) + timedelta(days=days))
        lines = [{"t": ev["summary"][:60], "v": ("All day" if ev["all_day"] else ev["start"].strftime("%I:%M %p").lstrip("0")),
                  "s": ev["start"].strftime("%a")} for ev in evs[:8]]
        return {"lines": lines or [{"t": "Nothing coming up."}]}

    async def _email(self, w, a) -> dict:
        g = getattr(self.edwin, "google", None)
        if not g or not g.connected():
            return {"lines": [], "setup": "google", "error": "Connect Google first (Settings → Integrations)."}
        msgs = await g.messages(a.get("query") or "in:inbox is:unread", 8)
        return {"big": str(len(msgs)) + ("+" if len(msgs) >= 8 else ""),
                "lines": [{"t": re.sub(r"<.*?>", "", m["from"]).strip().strip('"')[:30], "v": m["subject"][:60]}
                          for m in msgs[:6]] or [{"t": "Inbox zero."}]}

    async def _lists(self, w, a) -> dict:
        L = self.edwin.db.kv_get("lists", {}) or {}
        want = (a.get("list") or "").strip().lower()
        lines = []
        for name, items in L.items():
            if want and name.lower() != want:
                continue
            lines.append({"t": name.capitalize(), "v": f"{len(items)} item{'s' if len(items) != 1 else ''}",
                          "s": ", ".join(items[:4])[:90]})
        return {"lines": lines or [{"t": "No lists yet. Say “add eggs to the shopping list”."}]}

    async def _phone(self, w, a) -> dict:
        e = self.edwin
        lines = [{"t": f"Call · {n['name'] or n['number']}", "v": n["outcome"], "s": (n["summary"] or "")[:90]}
                 for n in e.phone.notes(4)]
        lines += [{"t": f"Text {'from' if t['direction'] == 'in' else 'to'} {t['number']}", "v": t["body"][:60]}
                  for t in e.sms.recent(4)]
        live = [c for c in e.phone.calls.values() if not c.ended]
        return {"big": f"{len(live)} live" if live else "", "lines": lines[:8] or [{"t": "No calls or texts yet."}]}

    async def _localai(self, w, a) -> dict:
        L = self.edwin.local
        if not L.configured():
            return {"lines": [{"t": "Mode", "v": "Off"}, {"t": "Set up Ollama in Settings → Local AI."}]}
        st = await L.status()
        reqs = list(L.requests)
        done = [r for r in reqs if r.get("status") == "ok" and r.get("tok_s")][:20]
        return {"big": "Online" if st.get("ok") else "Offline",
                "lines": [{"t": "Mode", "v": L.mode}, {"t": "Model", "v": self.edwin.settings.local_model or "—"},
                          {"t": "Speed", "v": f"{round(sum(r['tok_s'] for r in done) / len(done), 1)} tok/s" if done else "—"},
                          {"t": "Claude replies today", "v": str(L._claude_today())}],
                "state": "ok" if st.get("ok") else "bad"}

    async def _security(self, w, a) -> dict:
        from .security import report
        r = report(self.edwin)
        lines = [{"t": c["label"], "v": "OK" if c["ok"] else "Fix", "st": "ok" if c["ok"] else "bad"}
                 for c in sorted(r["checks"], key=lambda c: c["ok"])[:5]]
        ev = self.edwin.db.query("SELECT kind, ts FROM activity WHERE kind IN ('security','phone_blocked','sms_login',"
                                 "'phone_login','vault','phone_block') ORDER BY id DESC LIMIT 2")
        lines += [{"t": f"Last: {x['kind'].replace('_', ' ')}", "v": time.strftime("%b %d %I:%M %p", time.localtime(x["ts"]))}
                  for x in ev]
        return {"big": f"{r['score']}/{r['out_of']}", "lockdown": r["lockdown"], "lines": lines,
                "state": "bad" if r["lockdown"] else ("ok" if r["score"] == r["out_of"] else "warn")}
