"""Signature features from other AI apps, rebuilt on Claude:
artifacts (Claude), audio overviews (Gemini), personas (GPTs/Gems), project instructions (Projects)."""
from __future__ import annotations

import asyncio
import json
import re
import time

from .base import Tool, ToolContext, ToolResult, schema

HOSTS = {"A": "en-GB-RyanNeural", "B": "en-US-AriaNeural"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50] or "untitled"


def tools(edwin) -> list[Tool]:
    async def artifact(a, ctx: ToolContext):
        html = a["html"]
        if "<html" not in html.lower():
            html = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
                    "initial-scale=1'><style>body{font-family:system-ui,sans-serif;background:#03080F;color:#CFE9F5;"
                    "margin:16px}a{color:#8FE3FF}</style></head><body>" + html + "</body></html>")
        rel = f"artifacts/{slug(a['title'])}.html"
        p = edwin.settings.workspace_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(html, encoding="utf-8")
        await ctx.emit({"type": "display", "card": {"id": str(time.time()), "title": a["title"], "artifact": rel,
                                                    "height": a.get("height", 420)}})
        return f"Artifact saved as {rel} and shown on the HUD (the user can open it full-screen)."

    async def audio_overview(a, ctx: ToolContext):
        material = a.get("material", "")
        if a.get("file"):
            from .files import safe_path
            fp = safe_path(edwin.settings.workspace_path, a["file"])
            material = fp.read_text(encoding="utf-8", errors="replace")[:60000] if fp.exists() else material
        if not material.strip():
            return ToolResult("Give me material (text, research notes) or a workspace file to turn into an overview.",
                              is_error=True)
        minutes = max(1, min(int(a.get("minutes", 3)), 10))
        script_raw = await edwin.agent.quick(
            f"Write a lively, accurate two-host audio overview ({minutes} minutes, ~{minutes * 140} words) of the material "
            f"below{' focusing on: ' + a['focus'] if a.get('focus') else ''}. Host A is a calm British presenter, host B a "
            "curious American co-host. Natural back-and-forth, no stage directions, no markdown. Output ONLY a JSON array "
            "of objects {\"speaker\":\"A\"|\"B\",\"line\":\"...\"}.\n\nMATERIAL:\n" + material[:50000],
            max_tokens=4000)
        m = re.search(r"\[.*\]", script_raw, re.S)
        try:
            script = json.loads(m.group()) if m else []
        except Exception:
            script = []
        if not script:
            return ToolResult("Couldn't write the script; try again.", is_error=True)
        title = a.get("title") or "Audio overview"
        try:
            import edge_tts
        except ImportError:
            return "edge-tts isn't installed, so here's the script instead:\n" + "\n".join(f"{x['speaker']}: {x['line']}" for x in script)

        async def synth(line: dict) -> bytes:
            com = edge_tts.Communicate(line["line"], HOSTS.get(line.get("speaker", "A"), HOSTS["A"]), rate="+4%")
            buf = bytearray()
            async for ch in com.stream():
                if ch["type"] == "audio":
                    buf.extend(ch["data"])
            return bytes(buf)

        parts: list[bytes] = []
        for i in range(0, len(script), 6):  # modest parallelism
            parts += await asyncio.gather(*(synth(x) for x in script[i:i + 6]))
        rel = f"audio/{time.strftime('%Y%m%d-%H%M')}-{slug(title)}.mp3"
        p = edwin.settings.workspace_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"".join(parts))
        await ctx.emit({"type": "display", "card": {"id": str(time.time()), "title": title, "audio_url": f"/api/files/{rel}",
                                                    "markdown": f"{len(script)} lines · two hosts · saved as `{rel}`"}})
        return f"Audio overview ready ({len(script)} lines) and playing controls are on the HUD; saved as {rel}."

    async def persona_set(a, ctx: ToolContext):
        name = (a.get("name") or "").strip()
        edwin.sessions.set_meta(ctx.session_id, persona="")
        if edwin.modes.channel_agent(ctx.session_id) is not None:
            # a Discord channel / agent page: switch who answers here only, never the HUD's active agent
            ok, m = edwin.modes.find(name)
            if not ok:
                return ToolResult("Unknown agent. Agents: " + ", ".join(edwin.modes.label(x) for x in edwin.modes.all()),
                                  is_error=True)
            edwin.modes.set_channel_agent(ctx.session_id, m)
            return f"{edwin.modes.label(m)} answers in this conversation from now on (the HUD is unchanged)."
        try:
            m = edwin.modes.set_active(ctx.person, name)
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        await ctx.emit({"type": "sessions"})
        if not m:
            return "Back to normal mode."
        return (f"{m['name']} mode on (it stays on until changed). Its instructions apply from your next reply; "
                "acknowledge briefly.")

    async def persona_create(a, ctx):
        from ..config import update_settings
        ps = [p for p in (edwin.settings.personas or []) if p["name"].lower() != a["name"].lower()]
        old = next((p for p in (edwin.settings.personas or []) if p["name"].lower() == a["name"].lower()), {})
        ps.append({**old, "name": a["name"], "instructions": a["instructions"],
                   **({"color": a["color"]} if a.get("color") else {})})
        update_settings({"personas": ps})
        edwin.hub.broadcast_nowait({"type": "modes"})
        return f"Persona '{a['name']}' saved. Say 'switch to {a['name']}' to use it."

    async def project_instructions(a, ctx: ToolContext):
        edwin.sessions.set_meta(ctx.session_id, instructions=a.get("instructions", ""))
        if a.get("title"):
            edwin.sessions.set_title(ctx.session_id, a["title"])
        await ctx.emit({"type": "sessions"})
        return "Standing instructions set for this conversation."

    return [
        Tool("artifact_create", "Build an interactive artifact — a self-contained HTML page (with inline CSS/JS) such as "
             "a calculator, dashboard, checklist, game, diagram or form — and show it on the HUD. Also how you draw "
             "pictures: use inline SVG.",
             schema({"title": {"type": "string"}, "html": {"type": "string"}, "height": {"type": "integer"}},
                    ["title", "html"]), artifact, min_role="guest", group="core"),
        Tool("audio_overview", "Turn material (text you've gathered, research, or a workspace file) into a two-host "
             "podcast-style audio overview the user can play.",
             schema({"material": {"type": "string"}, "file": {"type": "string"}, "title": {"type": "string"},
                     "focus": {"type": "string"}, "minutes": {"type": "integer"}}), audio_overview, group="core"),
        Tool("mode_set", "Switch the speaker's MODE / agent (e.g. Coding, Business, Research, Home, Tutor, Analyst, or a "
             "custom one), or 'normal' to go back. The mode sticks across conversations and recolours the reactor.",
             schema({"name": {"type": "string"}}), persona_set, min_role="guest", group="core"),
        Tool("persona_create", "Create or update a custom mode / agent (like a custom GPT or Gem) with its own "
             "instructions and optional reactor colour (#RRGGBB).",
             schema({"name": {"type": "string"}, "instructions": {"type": "string"}, "color": {"type": "string"}},
                    ["name", "instructions"]),
             persona_create, min_role="owner", group="core"),
        Tool("project_instructions", "Give this conversation standing instructions (a 'project'): goals, context, "
             "style. Optionally retitle it.",
             schema({"instructions": {"type": "string"}, "title": {"type": "string"}}, ["instructions"]),
             project_instructions, group="core"),
    ]
