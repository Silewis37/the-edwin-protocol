"""Data tracking: log any number over time, query it, chart it, and alert on thresholds."""
from __future__ import annotations

import time
from datetime import datetime

from .base import Tool, ToolContext, schema


def parse_when(s: str | None) -> float:
    if not s:
        return time.time()
    try:
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return time.time()


def latest_metrics(db) -> list[dict]:
    return db.query("""SELECT m.name, m.value, m.unit, m.ts, c.count FROM metrics m
        JOIN (SELECT name, MAX(id) mid, COUNT(*) count FROM metrics GROUP BY name) c ON c.mid = m.id
        ORDER BY m.ts DESC LIMIT 40""")


def series(db, name: str, since: float = 0, limit: int = 2000) -> list[dict]:
    return db.query("SELECT value, unit, note, ts FROM metrics WHERE lower(name)=lower(?) AND ts>=? "
                    "ORDER BY ts DESC LIMIT ?", (name, since, limit))[::-1]


def tools(edwin) -> list[Tool]:
    db = edwin.db

    async def log(a, ctx: ToolContext):
        entries = a.get("entries") or [a]
        out = []
        for e in entries:
            name = e["name"].strip()
            db.insert("INSERT INTO metrics(name,value,unit,note,source,ts) VALUES(?,?,?,?,?,?)",
                      (name, float(e["value"]), e.get("unit", ""), e.get("note", ""),
                       e.get("source", ctx.person.name), parse_when(e.get("when"))))
            out.append(f"{name}={e['value']}{e.get('unit', '')}")
            edwin.alerts.check_metric(name, float(e["value"]))
        edwin.hub.broadcast_nowait({"type": "metrics"})
        return "Logged " + ", ".join(out)

    async def query(a, ctx: ToolContext):
        days = float(a.get("days", 30))
        rows = series(db, a["name"], time.time() - days * 86400)
        if not rows:
            known = ", ".join(r["name"] for r in latest_metrics(db))
            return f"No data for '{a['name']}' in that range. Tracked metrics: {known or 'none yet'}"
        vals = [r["value"] for r in rows]
        first, last = vals[0], vals[-1]
        change = last - first
        pct = (change / first * 100) if first else 0.0
        stats = (f"{a['name']} over {days:g} days: {len(vals)} points, latest {last:g}{rows[-1]['unit']}, "
                 f"min {min(vals):g}, max {max(vals):g}, mean {sum(vals) / len(vals):.4g}, "
                 f"change {change:+.4g} ({pct:+.1f}%).")
        if a.get("show_chart", True):
            step = max(1, len(rows) // 120)
            pts = rows[::step]
            await ctx.emit({"type": "display", "card": {
                "id": str(time.time()), "title": a["name"],
                "chart": {"type": "line", "unit": rows[-1]["unit"],
                          "labels": [datetime.fromtimestamp(r["ts"]).strftime("%m/%d %H:%M") for r in pts],
                          "series": [{"name": a["name"], "values": [r["value"] for r in pts]}]},
                "markdown": stats}})
        recent = "\n".join(f"{datetime.fromtimestamp(r['ts']).strftime('%Y-%m-%d %H:%M')}  {r['value']:g}"
                           + (f"  ({r['note']})" if r["note"] else "") for r in rows[-15:])
        return stats + "\nMost recent:\n" + recent

    async def list_(a, ctx):
        rows = latest_metrics(db)
        if not rows:
            return "Nothing tracked yet."
        return "\n".join(f"- {r['name']}: {r['value']:g}{r['unit']} ({r['count']} points, last "
                         f"{datetime.fromtimestamp(r['ts']).strftime('%d %b %H:%M')})" for r in rows)

    async def delete(a, ctx):
        if a.get("all"):
            db.execute("DELETE FROM metrics WHERE lower(name)=lower(?)", (a["name"],))
        else:
            db.execute("DELETE FROM metrics WHERE id=(SELECT MAX(id) FROM metrics WHERE lower(name)=lower(?))",
                       (a["name"],))
        edwin.hub.broadcast_nowait({"type": "metrics"})
        return "Deleted."

    async def alert_set(a, ctx):
        aid = edwin.alerts.add(a["metric"], a["op"], float(a["value"]), a.get("message", ""))
        return f"Alert #{aid}: when {a['metric']} {a['op']} {a['value']} I'll notify you."

    async def alert_list(a, ctx):
        return edwin.alerts.describe() or "No alerts set."

    async def alert_delete(a, ctx):
        edwin.alerts.remove(int(a["id"]))
        return "Alert removed."

    entry = {"name": {"type": "string"}, "value": {"type": "number"}, "unit": {"type": "string"},
             "note": {"type": "string"}, "when": {"type": "string", "description": "ISO time; default now"}}
    return [
        Tool("track_log", "Record one or more data points for any metric (weight, sales, miles, sleep, stock "
             "price, invoice totals, anything). Use 'entries' for several at once.",
             schema({**entry, "entries": {"type": "array", "items": {"type": "object", "properties": entry}}}),
             log, group="core"),
        Tool("track_query", "Stats, trend and a chart for a tracked metric over N days.",
             schema({"name": {"type": "string"}, "days": {"type": "number"}, "show_chart": {"type": "boolean"}},
                    ["name"]), query, group="core"),
        Tool("track_list", "List all tracked metrics with their latest values.", schema({}), list_, group="core"),
        Tool("track_delete", "Delete the last data point of a metric, or all of it (all=true).",
             schema({"name": {"type": "string"}, "all": {"type": "boolean"}}, ["name"]), delete,
             confirm=lambda a: "ask" if a.get("all") else "never", group="core"),
        Tool("alert_set", "Alert when a metric crosses a threshold (op: >, >=, <, <=, ==, change% — e.g. "
             "op 'change%' value 5 means a 5% move between readings).",
             schema({"metric": {"type": "string"}, "op": {"type": "string", "enum": [">", ">=", "<", "<=", "==", "change%"]},
                     "value": {"type": "number"}, "message": {"type": "string"}}, ["metric", "op", "value"]),
             alert_set, group="core"),
        Tool("alert_list", "List metric alerts.", schema({}), alert_list, group="core"),
        Tool("alert_delete", "Remove a metric alert.", schema({"id": {"type": "integer"}}, ["id"]), alert_delete,
             group="core"),
    ]
