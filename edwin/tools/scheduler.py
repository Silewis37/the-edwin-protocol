"""Reminders, recurring tasks, watchers and website monitors as tools."""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from .base import Tool, ToolContext, ToolResult, schema


def parse_time(s: str, tz) -> float | None:
    """ISO datetime, 'HH:MM' (today/tomorrow), or 'in 10 minutes / 2 hours / 3 days'."""
    s = (s or "").strip().lower()
    if not s:
        return None
    m = re.match(r"in\s+(\d+(?:\.\d+)?)\s*(s|sec|second|m|min|minute|h|hr|hour|d|day|w|week)s?$", s)
    if m:
        n, u = float(m.group(1)), m.group(2)[0]
        mult = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[u]
        return time.time() + n * mult
    m = re.match(r"^(\d{1,2}):(\d{2})(?:\s*(am|pm))?$", s)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if m.group(3) == "pm" and hh < 12:
            hh += 12
        if m.group(3) == "am" and hh == 12:
            hh = 0
        now = datetime.now(tz)
        cand = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if cand <= now:
            cand += timedelta(days=1)
        return cand.timestamp()
    try:
        dt = datetime.fromisoformat(s.upper().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.timestamp()
    except Exception:
        return None


def tools(edwin) -> list[Tool]:
    sched = lambda: edwin.scheduler  # noqa: E731

    def schedule_spec(a: dict) -> tuple[dict, float | None, str]:
        spec: dict = {}
        if a.get("every_minutes"):
            spec["every"] = float(a["every_minutes"]) * 60
        if a.get("daily_at"):
            spec["daily"] = a["daily_at"]
            if a.get("days"):
                spec["days"] = a["days"]
        first = parse_time(a.get("at", ""), edwin.tz)
        if first is None:
            from ..scheduler import next_run
            first = time.time() + 5 if spec.get("every") else next_run(spec, time.time(), edwin.tz)
        if not spec:
            spec["once"] = True
        when = datetime.fromtimestamp(first, edwin.tz).strftime("%a %d %b %H:%M") if first else "?"
        return spec, first, when

    async def remind(a, ctx: ToolContext):
        if a.get("when_arrive") or a.get("when_leave"):
            zone = (a.get("when_arrive") or a.get("when_leave")).lower()
            pr = edwin.db.kv_get("place_reminders", [])
            rid = max([r["id"] for r in pr] + [0]) + 1
            pr.append({"id": rid, "message": a["message"], "zone": zone, "direction": "enter" if a.get("when_arrive") else "exit",
                       "device": a.get("device", ""), "person": ctx.person.name, "repeat": bool(a.get("repeat_place"))})
            edwin.db.kv_set("place_reminders", pr)
            return (f"Location reminder #{rid}: when {'you arrive at' if a.get('when_arrive') else 'you leave'} {zone}, "
                    f"I'll remind you: {a['message']}. (Needs a phone set up in Presence.)")
        spec, first, when = schedule_spec(a)
        if first is None:
            return ToolResult("I couldn't understand the time. Use ISO like 2026-10-23T15:00, '15:00', or 'in 20 minutes'.",
                              is_error=True)
        spec.update(message=a["message"], person=ctx.person.name)
        jid = sched().add("reminder", a["message"][:80], spec, first, ctx.person.name)
        return f"Reminder #{jid} set for {when}" + (" (repeating)" if not spec.get("once") else "")

    async def task(a, ctx: ToolContext):
        spec, first, when = schedule_spec(a)
        if first is None:
            return ToolResult("Need a time ('at') or a repeat ('every_minutes' / 'daily_at').", is_error=True)
        spec.update(prompt=a["instructions"], person=ctx.person.name, report_to=ctx.session_id,
                    speak=bool(a.get("speak_result")))
        jid = sched().add("task", a.get("title") or a["instructions"][:60], spec, first, ctx.person.name)
        return f"Scheduled task #{jid}, first run {when}."

    async def watch(a, ctx: ToolContext):
        spec = {"url": a["url"], "metric": a["metric"], "unit": a.get("unit", ""),
                "every": float(a.get("every_minutes", 60)) * 60}
        for k in ("selector", "json_path", "near"):
            if a.get(k):
                spec[k] = a[k]
        jid = sched().add("watch", f"Watch {a['metric']}", spec, time.time() + 2, ctx.person.name)
        msg = f"Watching {a['metric']} every {a.get('every_minutes', 60)} min (job #{jid})."
        if a.get("alert_op") and a.get("alert_value") is not None:
            edwin.alerts.add(a["metric"], a["alert_op"], float(a["alert_value"]))
            msg += f" I'll alert you when it's {a['alert_op']} {a['alert_value']}."
        return msg

    async def monitor(a, ctx: ToolContext):
        url = a["url"] if a["url"].startswith("http") else "https://" + a["url"]
        jid = sched().add("monitor", f"Monitor {url}", {"url": url, "every": float(a.get("every_minutes", 10)) * 60},
                          time.time() + 2, ctx.person.name)
        return f"Monitoring {url} every {a.get('every_minutes', 10)} min (job #{jid}). You'll be alerted if it goes down."

    async def protocol_schedule(a, ctx):
        spec = {"name": a["protocol"], "daily": a["daily_at"]}
        if a.get("days"):
            spec["days"] = a["days"]
        from ..scheduler import next_run
        first = next_run(spec, time.time(), edwin.tz)
        jid = sched().add("protocol", f"{a['protocol']} protocol", spec, first, ctx.person.name)
        return f"The {a['protocol']} protocol will run daily at {a['daily_at']} (job #{jid})."

    async def list_(a, ctx):
        rows = edwin.db.query("SELECT id,kind,title,next_run,last_run,last_result,enabled FROM jobs WHERE enabled=1 "
                              "ORDER BY next_run LIMIT 50")
        places = edwin.db.kv_get("place_reminders", [])
        if not rows and not places:
            return "Nothing scheduled."
        out = [f"place#{p['id']} when {'arriving at' if p['direction'] == 'enter' else 'leaving'} {p['zone']}: {p['message']}"
               for p in places]
        for r in rows:
            nr = datetime.fromtimestamp(r["next_run"], edwin.tz).strftime("%a %d %b %H:%M") if r["next_run"] else "-"
            out.append(f"#{r['id']} [{r['kind']}] {r['title']} — next {nr}"
                       + (f" · last: {(r['last_result'] or '')[:80]}" if r["last_run"] else ""))
        return "\n".join(out)

    async def cancel(a, ctx):
        sid = str(a["id"])
        if sid.startswith("place"):
            n = int(sid.replace("place#", "").replace("place", ""))
            edwin.db.kv_set("place_reminders", [p for p in edwin.db.kv_get("place_reminders", []) if p["id"] != n])
            return "Location reminder cancelled."
        return "Cancelled." if sched().cancel(int(sid)) else "No such job."

    when = {"at": {"type": "string", "description": "ISO datetime in local time, 'HH:MM', or 'in 20 minutes'"},
            "every_minutes": {"type": "number"},
            "daily_at": {"type": "string", "description": "HH:MM (24h)"},
            "days": {"type": "array", "items": {"type": "string"}, "description": "e.g. ['mon','wed','fri']"}}
    return [
        Tool("reminder_set", "Set a reminder: one-off, repeating every N minutes, daily at a time on chosen days, or "
             "location-based (when_arrive / when_leave a presence zone like 'home', 'desk'). Edwin speaks it on open "
             "HUDs and pushes it to the phone.",
             schema({"message": {"type": "string"}, **when,
                     "when_arrive": {"type": "string", "description": "zone name: home, desk, room, nearby…"},
                     "when_leave": {"type": "string"}, "device": {"type": "string"},
                     "repeat_place": {"type": "boolean"}}, ["message"]), remind, group="core"),
        Tool("task_schedule", "Schedule Edwin to do something later or repeatedly (e.g. 'every weekday at 07:30 "
             "summarise my inbox'). Instructions must be self-contained.",
             schema({"instructions": {"type": "string"}, "title": {"type": "string"},
                     "speak_result": {"type": "boolean"}, **when}, ["instructions"]), task, group="core"),
        Tool("watch_value", "Track a number from a web page or JSON API on a schedule (price, stock level, rate…), "
             "logging it as a metric, optionally alerting on a threshold. Use json_path (a.b.0.c) for JSON APIs, "
             "selector (CSS) for pages needing a browser, or 'near' (text the number appears after).",
             schema({"url": {"type": "string"}, "metric": {"type": "string"}, "unit": {"type": "string"},
                     "every_minutes": {"type": "number"}, "json_path": {"type": "string"},
                     "selector": {"type": "string"}, "near": {"type": "string"},
                     "alert_op": {"type": "string", "enum": [">", ">=", "<", "<=", "change%"]},
                     "alert_value": {"type": "number"}}, ["url", "metric"]), watch, group="core"),
        Tool("website_monitor", "Keep checking a website and alert if it goes down or comes back.",
             schema({"url": {"type": "string"}, "every_minutes": {"type": "number"}}, ["url"]), monitor, group="monitor"),
        Tool("protocol_schedule", "Run a protocol automatically every day at a time (e.g. morning at 07:00 on weekdays).",
             schema({"protocol": {"type": "string"}, "daily_at": {"type": "string"},
                     "days": {"type": "array", "items": {"type": "string"}}}, ["protocol", "daily_at"]),
             protocol_schedule, group="core"),
        Tool("schedule_list", "List reminders, scheduled tasks, watchers and monitors.", schema({}), list_, group="core"),
        Tool("schedule_cancel", "Cancel a scheduled job by id.", schema({"id": {"type": "string", "description": "job id, or place#N for location reminders"}}, ["id"]), cancel,
             group="core"),
    ]
