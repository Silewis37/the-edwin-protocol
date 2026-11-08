"""Core powers: HUD display, device actions, notifications, protocols, people, settings,
integrations, background tasks, diagnostics, privacy."""
from __future__ import annotations

import asyncio
import json
import platform
import shutil
import time
import urllib.parse
from datetime import datetime

from .. import integrations, protocols
from ..config import SECRET_FIELDS, update_settings
from .base import Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    db = edwin.db

    # ── time ────────────────────────────────────────────────────────
    async def now(a, ctx):
        tz = a.get("timezone")
        if tz:
            from zoneinfo import ZoneInfo
            try:
                return datetime.now(ZoneInfo(tz)).strftime(f"%A %d %B %Y, %H:%M:%S ({tz})")
            except Exception:
                return f"Unknown timezone {tz}"
        return edwin.now().strftime("%A %d %B %Y, %H:%M:%S %Z")

    # ── HUD display ("holographic" panel) ───────────────────────────
    async def hud_display(a, ctx: ToolContext):
        card = {"title": a.get("title", ""), "markdown": a.get("markdown", ""), "chart": a.get("chart"),
                "image_url": a.get("image_url"), "table": a.get("table"), "id": str(time.time())}
        await ctx.emit({"type": "display", "card": card})
        return "Displayed on the HUD."

    # ── act on the user's own device (through the HUD) ──────────────
    async def open_url(a, ctx: ToolContext):
        await ctx.client_action({"action": "open_url", "url": a["url"]})
        return f"Opened {a['url']} on the user's screen."

    async def play_music(a, ctx: ToolContext):
        q = a["query"]
        svc = a.get("service", "youtube")
        urls = {
            "youtube": "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q),
            "youtube_music": "https://music.youtube.com/search?q=" + urllib.parse.quote(q),
            "spotify": "https://open.spotify.com/search/" + urllib.parse.quote(q),
            "apple_music": "https://music.apple.com/us/search?term=" + urllib.parse.quote(q),
        }
        url = urls.get(svc, urls["youtube"])
        await ctx.client_action({"action": "open_url", "url": url})
        return f"Opened {svc} for '{q}'. (Press play if the site doesn't autoplay.)"

    async def clipboard(a, ctx: ToolContext):
        await ctx.client_action({"action": "copy", "text": a["text"]})
        return "Copied to the user's clipboard."

    # ── notifications ───────────────────────────────────────────────
    async def notify(a, ctx: ToolContext):
        title, body = a.get("title", edwin.settings.assistant_name), a["message"]
        sent = await edwin.notify(title, body, priority=a.get("priority", "normal"), push=a.get("push", True))
        return "Notification sent: " + ", ".join(sent)

    # ── protocols ───────────────────────────────────────────────────
    async def protocol_run(a, ctx: ToolContext):
        p = protocols.find(db, a["name"])
        if not p:
            names = ", ".join(r["name"] for r in protocols.list_protocols(db))
            return ToolResult(f"No protocol called '{a['name']}'. Available: {names}", is_error=True)
        if p["name"] == "update":
            if ctx.person.role != "owner":
                return ToolResult("Only the owner can run the update protocol.", is_error=True)
            state = edwin.run_update_protocol(by=ctx.person.name)
            await ctx.emit({"type": "protocol", "name": "update"})
            return ("Update started (no confirmation needed for the update protocol). Tell the user in one short "
                    "sentence that you're updating and will be back in a minute or two." if state == "started"
                    else "An update is already running.")
        await ctx.emit({"type": "protocol", "name": p["name"]})
        db.log("protocol", {"name": p["name"], "by": ctx.person.name})
        steps = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(p["steps"]))
        extra = f"\nContext from the request: {a['context']}" if a.get("context") else ""
        return f"PROTOCOL '{p['name'].upper()}' ENGAGED. Carry out these steps now, in order:\n{steps}{extra}"

    async def protocol_save(a, ctx: ToolContext):
        name = a["name"].strip().lower().replace(" protocol", "")
        steps = a["steps"]
        if isinstance(steps, str):
            steps = [s.strip(" -•") for s in steps.split("\n") if s.strip()]
        db.execute("INSERT INTO protocols(name,description,steps,builtin,created) VALUES(?,?,?,0,?) "
                   "ON CONFLICT(name) DO UPDATE SET description=excluded.description, steps=excluded.steps",
                   (name, a.get("description", ""), json.dumps(steps), time.time()))
        if a.get("trigger"):
            triggers = db.kv_get("protocol_triggers", {})
            triggers[a["trigger"].lower()] = name
            db.kv_set("protocol_triggers", triggers)
        return f"Protocol '{name}' saved with {len(steps)} steps."

    async def protocol_delete(a, ctx: ToolContext):
        db.execute("DELETE FROM protocols WHERE name=? AND builtin=0", (a["name"].lower(),))
        return "Deleted (built-in protocols can't be deleted, only overridden)."

    async def protocol_list(a, ctx: ToolContext):
        return "\n".join(f"- {p['name']}{' (built-in)' if p['builtin'] else ''}: {p['description']}"
                         for p in protocols.list_protocols(db))

    # ── people ──────────────────────────────────────────────────────
    async def people_list(a, ctx: ToolContext):
        rows = edwin.people.list()
        if not rows:
            return "No people registered yet (single-user mode: everyone is treated as the owner)."
        return "\n".join(f"- {r['name']} — {r['role']}, voice samples: {r['sample_count']}" +
                         (f", last heard {datetime.fromtimestamp(r['last_seen']).strftime('%d %b %H:%M')}"
                          if r["last_seen"] else "") for r in rows)

    async def person_update(a, ctx: ToolContext):
        cur = edwin.people.get(a["name"])
        p = edwin.people.upsert(a["name"], a.get("role") or (cur["role"] if cur else "member"), a.get("honorific", ""),
                                a.get("notes", ""))
        extra = ""
        if a.get("assistant_name") is not None:
            edwin.people.set_assistant_name(p["id"], a["assistant_name"])
            extra = (f" They call me {a['assistant_name']} now, and I'll answer to it." if a["assistant_name"]
                     else " They use my usual name again.")
        return f"{p['name']} is a {p['role']}.{extra} To teach me their voice, use Settings → People → Train voice."

    async def person_remove(a, ctx: ToolContext):
        return "Removed." if edwin.people.delete(a["name"]) else "No such person."

    # ── settings & integrations (voice-controllable) ────────────────
    async def settings_get(a, ctx: ToolContext):
        d = edwin.settings.public_dict()
        keys = a.get("keys")
        if keys:
            d = {k: d.get(k) for k in keys}
        return json.dumps(d, indent=1, default=str)

    async def settings_update(a, ctx: ToolContext):
        changes = a["changes"]
        bad = [k for k in changes if k in SECRET_FIELDS]
        if bad:
            return ToolResult("Secrets (API keys, tokens) can only be entered in the Settings screen, not by voice.",
                              is_error=True)
        edwin.apply_settings(changes)
        out = "Updated: " + ", ".join(f"{k}={v}" for k, v in changes.items())
        if "assistant_name" in changes:
            out += f". From now on I'm {edwin.settings.assistant_name}; the wake word is now “{edwin.settings.wake_word}”."
        return out

    async def integrations_list(a, ctx: ToolContext):
        rows = integrations.status(edwin.settings)
        return "\n".join(
            f"- {r['id']} ({r['name']}): {'ON' if r['enabled'] else ('switched on but needs setup: ' + ', '.join(r['needs']) if r['switched_on'] else 'off')}"
            for r in rows)

    async def integration_toggle(a, ctx: ToolContext):
        i = integrations.find(a["name"])
        if not i:
            return ToolResult(f"No integration matching '{a['name']}'.", is_error=True)
        cur = dict(edwin.settings.integrations or {})
        cur[i.id] = bool(a["enabled"])
        update_settings({"integrations": cur})
        edwin.on_settings_changed()
        note = "" if i.configured(edwin.settings) or not a["enabled"] else \
            f" It still needs setup in Settings: {i.setup}"
        return f"{i.name} integration switched {'on' if a['enabled'] else 'off'}.{note}"

    # ── background tasks ("I'll get on it, sir") ───────────────────
    async def background_task(a, ctx: ToolContext):
        job_id = await edwin.scheduler.run_background(a["task"], a.get("title") or a["task"][:60],
                                                      ctx.person, report_to=ctx.session_id)
        return f"Background task #{job_id} started. Tell the user you'll report back when it's done."

    # ── conversation / privacy ──────────────────────────────────────
    async def conversation_clear(a, ctx: ToolContext):
        edwin.sessions.clear(ctx.session_id)
        await ctx.emit({"type": "cleared"})
        return "Conversation context cleared. Long-term memories are untouched."

    async def privacy_mode(a, ctx: ToolContext):
        on = bool(a["enabled"])
        db.kv_set("privacy_mode", on)
        edwin.hub.broadcast_nowait({"type": "status", "privacy": on})
        return "Privacy lockdown ON: microphones muted, owner-only." if on else "Privacy lockdown lifted."

    async def standby(a, ctx: ToolContext):
        if a.get("enabled", True):
            edwin.set_standby(True)
            return (f"Standby ON. Tell the user in one short sentence that you're standing by and that "
                    f"\"{edwin.settings.wake_word}, wake up\" brings you back.")
        held = edwin.set_standby(False)
        return f"Standby OFF. {len(held)} item(s) arrived meanwhile: " + "; ".join(x["title"] for x in held[:8])

    # ── diagnostics ─────────────────────────────────────────────────
    async def system_status(a, ctx: ToolContext):
        return json.dumps(await edwin.diagnostics(), indent=1, default=str)

    async def usage_report(a, ctx: ToolContext):
        days = int(a.get("days", 7))
        rows = db.query("SELECT date(ts,'unixepoch','localtime') d, SUM(cost) c, SUM(input) i, SUM(output) o, "
                        "SUM(web_searches) w FROM usage WHERE ts>? GROUP BY d ORDER BY d",
                        (time.time() - days * 86400,))
        return "\n".join(f"{r['d']}: ${r['c']:.3f} ({r['i']} in / {r['o']} out tokens, {r['w']} searches)"
                         for r in rows) or "No usage yet."

    owner_only = "owner"
    return [
        Tool("get_time", "Current date/time (optionally in another IANA timezone).",
             schema({"timezone": {"type": "string"}}), now, min_role="guest", group="core"),
        Tool("hud_display", "Show a card on the holographic HUD display: markdown text, a table, an image URL, "
             "or a chart. chart = {type: 'line'|'bar', labels: [...], series: [{name, values:[...]}], unit}. "
             "table = {columns:[...], rows:[[...]]}.",
             schema({"title": {"type": "string"}, "markdown": {"type": "string"},
                     "image_url": {"type": "string"},
                     "table": {"type": "object", "properties": {"columns": {"type": "array", "items": {"type": "string"}},
                                                                "rows": {"type": "array", "items": {"type": "array"}}}},
                     "chart": {"type": "object"}}, ["title"]),
             hud_display, min_role="guest", group="core"),
        Tool("open_url", "Open a web page on the user's own screen (in their browser, not Edwin's).",
             schema({"url": {"type": "string"}}, ["url"]), open_url, group="core"),
        Tool("play_music", "Play music/video for the user by opening a search on YouTube, YouTube Music, Spotify or "
             "Apple Music on their device.",
             schema({"query": {"type": "string"},
                     "service": {"type": "string", "enum": ["youtube", "youtube_music", "spotify", "apple_music"]}},
                    ["query"]), play_music, group="core"),
        Tool("copy_to_clipboard", "Copy text to the user's clipboard on their device.",
             schema({"text": {"type": "string"}}, ["text"]), clipboard, group="core"),
        Tool("notify", "Send the user a notification: shown on every open HUD and, if configured, pushed to their "
             "phone (ntfy/Telegram). Use for alerts and when reporting back from background work.",
             schema({"message": {"type": "string"}, "title": {"type": "string"},
                     "priority": {"type": "string", "enum": ["low", "normal", "high", "urgent"]},
                     "push": {"type": "boolean"}}, ["message"]), notify, group="core"),
        Tool("protocol_run", "Engage a named protocol (routine). Returns the steps to execute.",
             schema({"name": {"type": "string"}, "context": {"type": "string"}}, ["name"]),
             protocol_run, group="core"),
        Tool("protocol_save", "Create or update a protocol: a named routine of plain-English steps. Optional trigger "
             "phrase (e.g. 'I'm home').",
             schema({"name": {"type": "string"}, "description": {"type": "string"},
                     "steps": {"type": "array", "items": {"type": "string"}}, "trigger": {"type": "string"}},
                    ["name", "steps"]), protocol_save, min_role=owner_only, group="core"),
        Tool("protocol_delete", "Delete a custom protocol.", schema({"name": {"type": "string"}}, ["name"]),
             protocol_delete, min_role=owner_only, confirm="ask", group="core"),
        Tool("protocol_list", "List protocols.", schema({}), protocol_list, group="core"),
        Tool("people_list", "List the people Edwin knows and their roles.", schema({}), people_list, group="core"),
        Tool("person_update", "Add or update a person (role: owner/member/guest). assistant_name = their own name for "
             "you (e.g. Jess calls you Friday; '' to reset).",
             schema({"name": {"type": "string"}, "role": {"type": "string", "enum": ["owner", "member", "guest"]},
                     "honorific": {"type": "string"}, "notes": {"type": "string"},
                     "assistant_name": {"type": "string"}}, ["name"]),
             person_update, min_role=owner_only, confirm="ask", group="core"),
        Tool("person_remove", "Remove a person and their memories/voiceprint.", schema({"name": {"type": "string"}}, ["name"]),
             person_remove, min_role=owner_only, confirm="always", group="core"),
        Tool("settings_get", "Read Edwin's settings (secrets shown only as set/unset).",
             schema({"keys": {"type": "array", "items": {"type": "string"}}}), settings_get, min_role=owner_only,
             group="core"),
        Tool("settings_update", "Change Edwin's settings by voice, e.g. {\"tts_voice\": \"en-GB-SoniaNeural\"}, "
             "{\"effort\": \"high\"}, {\"autonomy\": \"auto\"}, {\"honorific\": \"boss\"}. Not for API keys.",
             schema({"changes": {"type": "object"}}, ["changes"]), settings_update, min_role=owner_only,
             confirm="ask", group="core"),
        Tool("integrations_list", "List integrations and whether each is on/off/needs setup.", schema({}),
             integrations_list, group="core"),
        Tool("integration_toggle", "Switch an integration on or off (e.g. 'sports', 'quickbooks', 'telegram').",
             schema({"name": {"type": "string"}, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
             integration_toggle, min_role=owner_only, group="core"),
        Tool("background_task", "Hand off a long multi-step job to run in the background (research, monitoring "
             "setup, compiling reports). Edwin notifies when finished.",
             schema({"task": {"type": "string", "description": "Complete, self-contained instructions"},
                     "title": {"type": "string"}}, ["task"]), background_task, group="core"),
        Tool("conversation_clear", "Clear this conversation's context (Clean Slate). Memories are kept.",
             schema({}), conversation_clear, confirm="ask", group="core"),
        Tool("privacy_mode", "Turn privacy lockdown on/off (mutes microphones on all devices, owner-only access).",
             schema({"enabled": {"type": "boolean"}}, ["enabled"]), privacy_mode, min_role=owner_only, group="core"),
        Tool("standby", "Put yourself into standby (stay silent and ignore everything except the wake-up phrase, "
             "hold announcements until later) or bring yourself out of it. Use when asked to stand by, go quiet "
             "until they're back, take a break, etc.",
             schema({"enabled": {"type": "boolean"}}), standby, min_role="member", group="core"),
        Tool("system_status", "Full diagnostics of Edwin's own systems and the host machine.", schema({}),
             system_status, group="core"),
        Tool("usage_report", "API spend and token usage per day (\"power levels\").",
             schema({"days": {"type": "integer"}}), usage_report, min_role=owner_only, group="core"),
    ]
