"""Scheduler: reminders, recurring tasks, background jobs, watchers — plus metric alerts.

Jobs live in SQLite, so they survive restarts. A single asyncio loop wakes every few seconds.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from .tools.base import Person

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.scheduler")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def next_run(spec: dict, after: float, tz) -> float | None:
    """Compute the next fire time for a schedule spec."""
    if spec.get("every"):
        return after + float(spec["every"])
    if spec.get("daily"):
        hh, mm = [int(x) for x in spec["daily"].split(":")[:2]]
        days = [DAYS.index(d[:3].lower()) for d in spec.get("days", [])] or list(range(7))
        base = datetime.fromtimestamp(after, tz)
        for add in range(0, 8):
            cand = (base + timedelta(days=add)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand.timestamp() > after + 1 and cand.weekday() in days:
                return cand.timestamp()
    return None


class Scheduler:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.db = edwin.db
        self._task: asyncio.Task | None = None
        self._running: set[int] = set()

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())
        self._weekly = asyncio.create_task(self._update_alert_loop())

    # ── weekly "a new version is available" alert (Fridays by default) ──
    DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

    def update_alert_due(self, now=None) -> bool:
        s = self.edwin.settings
        if not s.update_alerts:
            return False
        now = now or self.edwin.now()
        day = (s.update_alert_day or "friday").strip().lower()
        if day not in self.DAYS or now.weekday() != self.DAYS.index(day) or now.hour < int(s.update_alert_hour or 10):
            return False
        week = now.strftime("%G-W%V")
        return self.db.kv_get("update_alert_week", "") != week

    async def check_for_update(self, *, announce: bool = True) -> dict:
        from . import updater
        e = self.edwin
        info = await asyncio.to_thread(updater.check)
        self.db.kv_set("update_alert_week", e.now().strftime("%G-W%V"))
        self.db.kv_set("update_last_check", {"ts": time.time(), **info})
        if announce and info.get("available"):
            changes = info.get("changes") or []
            bullets = "\n".join(f"• {c}" for c in changes[:6]) + (f"\n• …and {len(changes) - 6} more" if len(changes) > 6 else "")
            name = e.settings.assistant_name or "Edwin"
            await e.notify(f"Update available: v{info['latest']}",
                           f"You're on v{info['current']}. New:\n{bullets}\n\nSay “{name}, run the update protocol”, or press "
                           "Update in Settings → Plugins & updates.", priority="normal")
            e.db.log("alert", {"title": f"Update available: v{info['latest']}",
                               "body": f"You're on v{info['current']}."})
        elif info.get("error"):
            log.info("weekly update check: %s", info["error"])
        return info

    async def _update_alert_loop(self) -> None:
        await asyncio.sleep(60)
        while True:
            try:
                if self.update_alert_due():
                    await self.check_for_update()
            except Exception:
                log.exception("weekly update check")
            await asyncio.sleep(600)

    async def _loop(self) -> None:
        while True:
            try:
                now = time.time()
                due = self.db.query("SELECT * FROM jobs WHERE enabled=1 AND next_run IS NOT NULL AND next_run<=? "
                                    "ORDER BY next_run LIMIT 20", (now,))
                for j in due:
                    if j["id"] in self._running:
                        continue
                    self._running.add(j["id"])
                    asyncio.create_task(self._fire(j))
            except Exception:
                log.exception("scheduler loop")
            await asyncio.sleep(3)

    # ── create ──────────────────────────────────────────────────────
    def add(self, kind: str, title: str, spec: dict, first_run: float | None, created_by: str = "") -> int:
        jid = self.db.insert("INSERT INTO jobs(kind,title,spec,next_run,interval_s,enabled,created_by,created) "
                             "VALUES(?,?,?,?,?,1,?,?)",
                             (kind, title, json.dumps(spec), first_run, spec.get("every"), created_by, time.time()))
        self.edwin.hub.broadcast_nowait({"type": "jobs"})
        return jid

    async def run_background(self, task: str, title: str, person: Person, report_to: str) -> int:
        spec = {"prompt": task, "person": person.name, "report_to": report_to, "once": True}
        return self.add("task", title, spec, time.time(), person.name)

    def cancel(self, jid: int) -> bool:
        cur = self.db.execute("UPDATE jobs SET enabled=0, next_run=NULL WHERE id=?", (jid,))
        self.edwin.hub.broadcast_nowait({"type": "jobs"})
        return cur.rowcount > 0

    def upcoming(self, limit: int = 8) -> list[dict]:
        rows = self.db.query("SELECT id,kind,title,next_run,spec FROM jobs WHERE enabled=1 AND next_run IS NOT NULL "
                             "ORDER BY next_run LIMIT ?", (limit,))
        tz = self.edwin.tz
        for r in rows:
            r["when"] = datetime.fromtimestamp(r["next_run"], tz).strftime("%a %d %b %H:%M")
            r["spec"] = json.loads(r["spec"])
        return rows

    # ── fire ────────────────────────────────────────────────────────
    async def _fire(self, j: dict) -> None:
        e = self.edwin
        spec = json.loads(j["spec"])
        result = ""
        try:
            kind = j["kind"]
            if kind == "reminder":
                text = spec.get("message") or j["title"]
                who = spec.get("person")
                result = text
                called = False
                if e.settings.phone_reminder_calls and e.settings.owner_phone and not e.phone.configured() and \
                        (not who or e.people.resolve_typed(who).role == "owner"):
                    try:
                        from .prompts import greeting_for
                        h = e.people.owner().honorific or e.settings.honorific
                        await e.phone.call_owner(f"{greeting_for(e.now().hour)}, {h}. A reminder: {text}. "
                                                 "Anything you'd like me to do about it?", reason=text)
                        called = True
                    except Exception as ex:
                        log.warning("reminder call failed: %s", ex)
                elif who and not e.phone.configured():
                    pr = e.people.resolve_typed(who)
                    prof = e.access.profile(pr.id) if pr.role != "owner" else None
                    if prof and prof.get("reminder_calls") and prof.get("phones"):
                        try:
                            first = pr.name.split()[0]
                            await e.phone.call_person(pr.id, f"Hi {first}, it's {e.name_for(pr)} with a "
                                                             f"reminder: {text}.", reason=text)
                            called = True
                        except Exception as ex:
                            log.warning("reminder call to %s failed: %s", who, ex)
                await e.notify(f"Reminder{(' for ' + who) if who else ''}", text, priority="high",
                               speak=not called, push=not called)
            elif kind == "task":
                person = e.people.resolve_typed(spec.get("person"))
                sid = f"bg-{j['id']}"
                if spec.get("every") or spec.get("daily"):
                    sid = f"bg-{j['id']}-{int(time.time())}"
                result = await e.agent.respond(sid, spec["prompt"] + "\n\n(This is a scheduled/background job: work "
                                               "autonomously, don't ask questions; end with a concise report.)",
                                               person, source="scheduler", internal=True)
                await e.inbox_add(j["title"], result, spec.get("report_to"))
                if spec.get("notify", True):
                    await e.notify(f"Done: {j['title']}", _first_lines(result), speak=spec.get("speak", False))
            elif kind == "watch":
                result = await self._watch(j, spec)
            elif kind == "monitor":
                result = await self._monitor(j, spec)
            elif kind == "protocol" and spec.get("name", "").lower() == "update":
                result = "update " + e.run_update_protocol(by="schedule")
            elif kind == "protocol" and e.standby_on:
                result = "skipped (standby)"
                e.standby_hold(f"Skipped the '{spec['name']}' protocol", "Edwin was on standby.")
            elif kind == "protocol":
                person = e.people.owner()
                result = await e.agent.respond("main", f"Engage the '{spec['name']}' protocol now.", person,
                                               source="scheduler", internal=True, on_text=e.voice_speaker_for("main"))
        except Exception as ex:
            result = f"ERROR: {ex}"
            log.warning("job %s failed: %s", j["id"], traceback.format_exc())
        finally:
            self._running.discard(j["id"])
        nxt = None if spec.get("once") else next_run(spec, time.time(), e.tz)
        self.db.execute("UPDATE jobs SET last_run=?, last_result=?, next_run=?, enabled=? WHERE id=?",
                        (time.time(), (result or "")[:4000], nxt, 1 if nxt else 0, j["id"]))
        e.hub.broadcast_nowait({"type": "jobs"})

    async def _watch(self, j: dict, spec: dict) -> str:
        """Pull a number from a web page/API and log it as a metric (alerts handle thresholds)."""
        e = self.edwin
        value = None
        src = spec.get("url", "")
        if spec.get("json_path"):
            r = await e.http.get(src, timeout=30)
            data = r.json()
            for part in spec["json_path"].split("."):
                data = data[int(part)] if isinstance(data, list) else data[part]
            value = float(str(data).replace(",", "").replace("$", ""))
        elif spec.get("selector") and e.browser is not None:
            txt = await e.browser.extract(src, spec["selector"])
            value = _number(txt)
        else:
            r = await e.http.get(src, timeout=30)
            txt = e.html_to_text(r.text)
            if spec.get("near"):
                i = txt.lower().find(spec["near"].lower())
                txt = txt[i: i + 200] if i >= 0 else ""
            value = _number(txt)
        if value is None:
            return "No number found."
        name = spec.get("metric") or j["title"]
        e.db.insert("INSERT INTO metrics(name,value,unit,note,source,ts) VALUES(?,?,?,?,?,?)",
                    (name, value, spec.get("unit", ""), "", "watch", time.time()))
        e.alerts.check_metric(name, value)
        e.hub.broadcast_nowait({"type": "metrics"})
        return f"{name} = {value}"

    async def _monitor(self, j: dict, spec: dict) -> str:
        e = self.edwin
        url = spec["url"]
        t0 = time.time()
        down_key = f"monitor_down:{url}"
        try:
            r = await e.http.get(url, timeout=20, follow_redirects=True)
            ok = r.status_code < 400
            info = f"HTTP {r.status_code} in {(time.time() - t0) * 1000:.0f} ms"
        except Exception as ex:
            ok, info = False, f"{type(ex).__name__}"
        was_down = e.db.kv_get(down_key, False)
        if not ok and not was_down:
            await e.notify("Website DOWN", f"{url} — {info}", priority="urgent", speak=True)
        if ok and was_down:
            await e.notify("Website back up", f"{url} — {info}", priority="high")
        e.db.kv_set(down_key, not ok)
        if ok:
            e.db.insert("INSERT INTO metrics(name,value,unit,source,ts) VALUES(?,?,?,?,?)",
                        (f"latency {url.split('//')[-1].split('/')[0]}", round((time.time() - t0) * 1000), "ms",
                         "monitor", time.time()))
        return ("UP " if ok else "DOWN ") + info


class Alerts:
    """Threshold alerts on tracked metrics."""

    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    def _all(self) -> list[dict]:
        return self.edwin.db.kv_get("alerts", [])

    def add(self, metric: str, op: str, value: float, message: str = "") -> int:
        al = self._all()
        aid = max([a["id"] for a in al] + [0]) + 1
        al.append({"id": aid, "metric": metric, "op": op, "value": value, "message": message, "armed": True})
        self.edwin.db.kv_set("alerts", al)
        return aid

    def remove(self, aid: int) -> None:
        self.edwin.db.kv_set("alerts", [a for a in self._all() if a["id"] != aid])

    def describe(self) -> str:
        return "\n".join(f"#{a['id']} {a['metric']} {a['op']} {a['value']}{'' if a['armed'] else ' (fired; re-arms when it clears)'}"
                         for a in self._all())

    def check_metric(self, name: str, value: float) -> None:
        al = self._all()
        changed = False
        for a in al:
            if a["metric"].lower() != name.lower():
                continue
            hit = False
            if a["op"] == "change%":
                prev = self.edwin.db.query("SELECT value FROM metrics WHERE lower(name)=lower(?) ORDER BY ts DESC LIMIT 2", (name,))
                if len(prev) == 2 and prev[1]["value"]:
                    hit = abs((prev[0]["value"] - prev[1]["value"]) / prev[1]["value"] * 100) >= a["value"]
            else:
                hit = {">": value > a["value"], ">=": value >= a["value"], "<": value < a["value"],
                       "<=": value <= a["value"], "==": value == a["value"]}.get(a["op"], False)
            if hit and a["armed"]:
                a["armed"] = False
                changed = True
                msg = a["message"] or f"{name} is {value:g} ({a['op']} {a['value']:g})"
                asyncio.get_event_loop().create_task(
                    self.edwin.notify("Alert", msg, priority="high", speak=True))
            elif not hit and not a["armed"]:
                a["armed"] = True
                changed = True
        if changed:
            self.edwin.db.kv_set("alerts", al)


def _number(txt: str | None) -> float | None:
    import re
    if not txt:
        return None
    m = re.search(r"-?\d[\d,]*\.?\d*", txt)
    if not m:
        return None
    try:
        return float(m.group().replace(",", ""))
    except ValueError:
        return None


def _first_lines(t: str, n: int = 300) -> str:
    t = (t or "").split("\n---")[0].strip()
    return t[:n] + ("…" if len(t) > n else "")
