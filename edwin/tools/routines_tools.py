"""Automations ("when X happens, do Y"), the morning brief, and the security lockdown switch."""
from __future__ import annotations

from .base import Tool, ToolContext, ToolResult, schema

TRIGGER_HELP = (
    "trigger is one of:\n"
    "  {\"type\":\"email\",\"from\":\"bank.com\",\"subject\":\"statement\"} (or \"query\": raw Gmail search)\n"
    "  {\"type\":\"calendar\",\"minutes_before\":30,\"match\":\"optional words in the title\",\"with_location\":true}\n"
    "  {\"type\":\"weather\",\"condition\":\"rain|snow|freeze|heat|wind\",\"day\":\"today|tomorrow\",\"at\":\"19:00\","
    "\"threshold\":50}  (rain = % chance; freeze/heat = degrees; wind = mph or km/h)\n"
    "  {\"type\":\"place\",\"who\":\"Ana\",\"place\":\"Work\",\"event\":\"arrive|leave\"}  (named places or Home)\n"
    "  {\"type\":\"time\",\"daily\":\"07:00\",\"days\":[\"mon\",\"fri\"]}\n"
    "  {\"type\":\"webhook\"}  (gives a private URL that Home Assistant, IFTTT or Shortcuts can call)")


def tools(edwin) -> list[Tool]:
    R = lambda: edwin.routines  # noqa: E731

    def mine(ctx: ToolContext, aid: int) -> dict | None:
        a = R().get(aid)
        if not a or (ctx.person.role != "owner" and a["person_id"] != ctx.person.id):
            return None
        return a

    async def create(a, ctx: ToolContext):
        if ctx.person.role == "guest" or ctx.person.id is None:
            return ToolResult("Only people Edwin knows can create automations.", is_error=True)
        try:
            r = R().create(ctx.person, a.get("name", ""), a.get("trigger") or {}, a.get("action", ""),
                           a.get("deliver", "notify"))
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        out = f"Automation #{r['id']} is on: {r['description']}."
        if r.get("webhook_url"):
            out += f" Webhook address (keep it private): {r['webhook_url']}"
        if r["trigger"]["type"] in ("email", "calendar") and not (getattr(edwin, "google", None) and edwin.google.connected()):
            out += " Note: Google isn't connected yet, so it can't watch email or the calendar until it is."
        return out

    async def lst(a, ctx: ToolContext):
        rows = R().list(everyone=True) if ctx.person.role == "owner" else R().list(ctx.person.id)
        if not rows:
            return "No automations yet."
        names = {p["id"]: p["name"] for p in edwin.people.list()}
        return "\n".join(f"#{r['id']} [{'on' if r['enabled'] else 'off'}] {r['name']}: {r['description']}"
                         + (f" (for {names.get(r['person_id'], '?')})" if ctx.person.role == "owner" else "")
                         + (f" · fired {r['fires']}×" if r["fires"] else "") for r in rows)

    async def delete(a, ctx: ToolContext):
        if not mine(ctx, int(a["id"])):
            return ToolResult("No such automation.", is_error=True)
        R().delete(int(a["id"]))
        return f"Deleted automation #{a['id']}."

    async def toggle(a, ctx: ToolContext):
        if not mine(ctx, int(a["id"])):
            return ToolResult("No such automation.", is_error=True)
        R().update(int(a["id"]), enabled=1 if a.get("enabled", True) else 0)
        return f"Automation #{a['id']} {'on' if a.get('enabled', True) else 'paused'}."

    async def brief(a, ctx: ToolContext):
        b = None if a.get("refresh") else R().brief_for(ctx.person.id)
        if not b:
            b = await R().build_brief(ctx.person)
        cards = "\n".join(f"- {c['title']}: " + "; ".join(c["lines"]) for c in b["cards"])
        return (f"Spoken summary to read (warmly, in your own words is fine):\n{b['spoken']}\n\nCards on the HUD:\n"
                f"{cards}" + ("\nSuggestions: " + "; ".join(s["text"] for s in b["suggestions"]) if b["suggestions"]
                              else ""))

    async def lockdown(a, ctx: ToolContext):
        edwin.set_lockdown(bool(a.get("enabled", True)), by=ctx.person.name)
        return ("Security lockdown ON: no web access, no calls or texts to anyone but the owner, no sending email or "
                "posting." if a.get("enabled", True) else "Security lockdown off.")

    async def hud(a, ctx: ToolContext):
        if a.get("reset"):
            mine = ctx.person.role != "owner" or a.get("just_me")
            edwin.hud.reset(ctx.person.name if mine else "")
            return "HUD look reset."
        args = dict(a)
        if ctx.person.role != "owner":
            args["just_me"] = True                       # only the owner changes everyone's look
        try:
            return "HUD updated: " + edwin.hud.change(ctx.person.name if ctx.person.id is not None else "", args) + \
                ". (Fine-tune it with the palette button at the top right.)"
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)

    return [
        Tool("hud_customize", "Change how the HUD looks. theme: arc (blue) | hotrod (red) | friday (purple) | emerald "
             "(green) | amber (gold) | ocean | ghost (white); accent: '#RRGGBB'; font: saira | rajdhani | orbitron | "
             "exo | oxanium | system; zoom 0.8–1.4 (text size); glow 0–1.5; background grid | glow | scan | plain; "
             "reactor rings | minimal | orb | hex | radar | atom | gauge | pulse | star; reactorSize s | m | l | hidden; layout classic | mirror | focus (no "
             "status column); density comfortable | compact; clock auto | 12 | 24; hide/show panels by name (systems, "
             "presence, contacts, power, tracking, coming up, brief, monitor, today, memory, map, automations); "
             "show_quick; add_widgets / remove_widgets (HUD tiles for integrations); just_me = only this person's HUD; "
             "reset = back to the default look.",
             schema({"theme": {"type": "string"}, "accent": {"type": "string"}, "font": {"type": "string"},
                     "zoom": {"type": "number"}, "glow": {"type": "number"}, "background": {"type": "string"},
                     "reactor": {"type": "string"}, "reactorSize": {"type": "string"}, "layout": {"type": "string"},
                     "density": {"type": "string"}, "clock": {"type": "string"},
                     "hide": {"type": "array", "items": {"type": "string"}},
                     "show": {"type": "array", "items": {"type": "string"}}, "show_quick": {"type": "boolean"},
                     "just_me": {"type": "boolean"}, "reset": {"type": "boolean"},
                     "add_widgets": {"type": "array", "items": {"type": "string"}, "description":
                                     "weather, air, stocks, crypto, sports, news, agenda, inbox, todoist, lists, home, "
                                     "calls, quickbooks, github, tv, earthquakes, local ai, security"},
                     "remove_widgets": {"type": "array", "items": {"type": "string"}}}),
             hud, min_role="member", group="core"),
        Tool("automation_create", "Create an automation: when something happens, Edwin does something for this "
             "person. " + TRIGGER_HELP + "\naction = what to do in plain English (e.g. 'summarise it in one line'). "
             "deliver = notify (HUD + phone push) | speak | sms (text them the result) | silent.",
             schema({"name": {"type": "string", "description": "Short name, e.g. 'Bank emails'"},
                     "trigger": {"type": "object"}, "action": {"type": "string"},
                     "deliver": {"type": "string", "enum": ["notify", "speak", "sms", "silent"]}},
                    ["trigger", "action"]), create, min_role="member", group="core"),
        Tool("automation_list", "List automations (the owner sees everyone's).", schema({}), lst, min_role="member",
             group="core"),
        Tool("automation_delete", "Delete an automation by id.", schema({"id": {"type": "integer"}}, ["id"]), delete,
             min_role="member", group="core"),
        Tool("automation_toggle", "Pause (enabled=false) or resume an automation.",
             schema({"id": {"type": "integer"}, "enabled": {"type": "boolean"}}, ["id"]), toggle, min_role="member",
             group="core"),
        Tool("morning_brief", "The person's morning brief (calendar, weather, overnight email/texts/calls, results, "
             "reminders). Use for 'read me my brief', 'what's my day look like'. refresh=true rebuilds it now.",
             schema({"refresh": {"type": "boolean"}}), brief, min_role="member", group="core"),
        Tool("security_lockdown", "Turn the security lockdown on/off (no web, no calls/texts except to the owner, no "
             "sending email or posting). Use if something looks wrong or the owner asks.",
             schema({"enabled": {"type": "boolean"}}, ["enabled"]), lockdown, min_role="owner", group="core",
             confirm=lambda a: "never" if a.get("enabled", True) else "always",
             confirm_text=lambda a: "Turn the security lockdown OFF (web, outgoing calls/texts and sending return)."),
    ]
