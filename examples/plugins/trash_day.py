"""Example Edwin plugin: a weekly chore schedule you configure in Settings, with a protocol.

Copy to data/plugins/ (or Settings → Plugins & updates → Install plugin file) to try it.
"""
NAME = "Chore schedule"
DESCRIPTION = "Knows which day each household chore happens (trash, recycling, yard waste, …)."
REQUIREMENTS = []

INTEGRATION = {
    "id": "chores",
    "name": "Chore schedule",
    "category": "Plugins",
    "description": "Tell Edwin which weekday each chore happens; he'll answer and remind you the night before.",
    "setup": "List chores one per line as  chore = weekday, e.g.  trash = Tuesday",
    "needs": ["chores_schedule"],
    "fields": [{"key": "chores_schedule", "label": "Schedule (chore = weekday)", "type": "list",
                "help": "e.g. trash = Tuesday"}],
}

PROTOCOLS = {
    "chore check": ("Night-before chore reminder", [
        "Call chores_tomorrow.",
        "If anything is due tomorrow, notify the owner (push) in one short sentence; otherwise do nothing.",
    ]),
}

from datetime import timedelta

from edwin.tools.base import Tool, schema

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _schedule(edwin) -> dict[str, list[str]]:
    by_day: dict[str, list[str]] = {}
    for line in edwin.plugin_setting("chores_schedule", []) or []:
        if "=" in line:
            chore, day = (x.strip() for x in line.split("=", 1))
            by_day.setdefault(day.lower(), []).append(chore)
    return by_day


def tools(edwin):
    async def chores_tomorrow(args, ctx):
        day = DAYS[(edwin.now() + timedelta(days=1)).weekday()]
        due = _schedule(edwin).get(day, [])
        return f"Tomorrow ({day.title()}): {', '.join(due)}" if due else f"Nothing scheduled for {day.title()}."

    async def chores_week(args, ctx):
        sched = _schedule(edwin)
        return "\n".join(f"{d.title()}: {', '.join(sched[d])}" for d in DAYS if d in sched) or "No chores set."

    return [
        Tool("chores_tomorrow", "Which chores are due tomorrow.", schema({}), chores_tomorrow, group="chores"),
        Tool("chores_week", "The weekly chore schedule.", schema({}), chores_week, group="chores"),
    ]
