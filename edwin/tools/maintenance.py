"""Edwin maintaining himself: plugins (list, create, enable/disable) and updates."""
from __future__ import annotations

import asyncio
import sys

from .base import Tool, ToolContext, ToolResult, schema

PLUGIN_GUIDE = """Write a complete Edwin plugin (one Python file). Contract:
- NAME = "...", DESCRIPTION = "...", REQUIREMENTS = [pip packages] (optional)
- from edwin.tools.base import Tool, ToolResult, schema
- def tools(edwin): return [Tool(name, description, schema({...props}, [required]), async_handler, group="core",
  confirm="never"|"ask"|"always", min_role="guest"|"member"|"owner")]
- async def handler(args, ctx): ... return str | dict | ToolResult(...). Use `await edwin.http.get(...)` (httpx) for
  web calls, `edwin.plugin_setting("key")` for settings, `edwin.db.kv_get/kv_set` for small storage,
  `await edwin.notify(title, body)` for alerts.
- Optional INTEGRATION = {"id", "name", "category": "Plugins", "description", "setup",
  "needs": [setting keys required], "fields": [{"key", "label", "type": "text"|"secret"|"bool"|"number"|"list", "help"}]}
  and set group=<that id> on the tools so the integration switch controls them.
- Optional PROTOCOLS = {"name": ("description", ["step", ...])}
Anything that sends, buys, deletes or changes things outside Edwin must use confirm="ask" or "always"."""


def tools(edwin) -> list[Tool]:
    async def plugin_list(a, ctx):
        rows = edwin.plugins.list()
        if not rows:
            return f"No plugins installed. Plugin folder: {edwin.plugins.dir}"
        return "\n".join(f"- {r['id']}: {r.get('name', r['id'])} — {r['status']}"
                         + (f" · tools: {', '.join(r['tools'])}" if r["tools"] else "")
                         + (f" · {r['error']}" if r.get("error") else "") for r in rows)

    async def plugin_create(a, ctx: ToolContext):
        if not edwin.settings.plugins_allow_create:
            return ToolResult("Writing plugins is switched off (Settings → Plugins & updates → Let Edwin write "
                              "plugins). Tell the owner.", is_error=True)
        try:
            compile(a["code"], "plugin.py", "exec")
        except SyntaxError as ex:
            return ToolResult(f"Syntax error, fix and retry: {ex}", is_error=True)
        if not await ctx.confirm(f"Install plugin “{a['name']}”", a["code"][:8000]):
            return ToolResult("The owner declined the plugin.", is_error=True)
        path = edwin.plugins.write(a["name"], a["code"])
        from ..updater import plugin_requirements
        reqs = plugin_requirements(path)
        if reqs:
            p = await asyncio.create_subprocess_exec(sys.executable, "-m", "pip", "install", "-q", *reqs,
                                                     stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            out, _ = await p.communicate()
            if p.returncode:
                return ToolResult(f"Saved {path.name}, but installing {reqs} failed:\n{out.decode()[-1500:]}", is_error=True)
        edwin.plugins.load_all()
        info = edwin.plugins.loaded.get(path.stem, {})
        if info.get("status") == "error":
            return ToolResult(f"Saved {path.name} but it failed to load: {info['error']}. Fix the code and call "
                              "plugin_create again with the same name.", is_error=True)
        edwin.hub.broadcast_nowait({"type": "settings"})
        return f"Plugin {path.name} installed and loaded. New tools: {', '.join(info.get('tools', [])) or 'none'}."

    async def plugin_toggle(a, ctx):
        edwin.plugins.set_enabled(a["id"], bool(a["enabled"]))
        return f"Plugin {a['id']} {'enabled' if a['enabled'] else 'disabled'}."

    async def update_check(a, ctx):
        from .. import __version__
        from ..updater import ROOT
        src = edwin.settings.update_source or ("git" if (ROOT / ".git").exists() else "none set")
        info = await edwin.scheduler.check_for_update(announce=False)
        if info.get("available"):
            ch = "; ".join((info.get("changes") or [])[:6])
            return (f"An update is available: v{info['latest']} (you're on v{info['current']}). What's new: {ch}. "
                    "Say 'run the update protocol' to install it.")
        if info.get("error"):
            return f"Version {__version__}. I couldn't check for updates: {info['error']}"
        return f"Version {__version__} — that's the latest. (Update source: {src}.)"

    async def update_self(a, ctx: ToolContext):

        cmd = [sys.executable, "-m", "edwin", "update"]
        if a.get("source"):
            cmd += ["--url" if a["source"].startswith("http") else "--zip", a["source"]]
        from ..updater import start_background
        log = edwin.settings.data_path / "update.log"
        start_background(cmd, log, edwin.hub)
        return ("Update started in the background (backup first, then install, then restart). I'll be offline for "
                f"a minute. Progress is written to {log}.")

    return [
        Tool("plugin_list", "List installed plugins and their tools.", schema({}), plugin_list, min_role="owner",
             group="core"),
        Tool("plugin_create", "Give yourself a new ability: write a plugin (a Python file that adds tools, an "
             "integration card with settings, and/or protocols). The owner sees the full code and must approve. "
             + PLUGIN_GUIDE,
             schema({"name": {"type": "string"}, "code": {"type": "string"}}, ["name", "code"]), plugin_create,
             min_role="owner", group="core", enabled=lambda s: s.plugins_allow_create),
        Tool("plugin_toggle", "Enable or disable a plugin by id.",
             schema({"id": {"type": "string"}, "enabled": {"type": "boolean"}}, ["id", "enabled"]), plugin_toggle,
             min_role="owner", group="core"),
        Tool("update_check", "Check whether a newer version is available (and what's new). Doesn't install anything.",
             schema({}), update_check,
             min_role="owner", group="core"),
        Tool("update_self", "Update Edwin to the newest version (backs up first; restarts). Optional source: a .zip "
             "path or URL.", schema({"source": {"type": "string"}}), update_self, min_role="owner",
             confirm="always", confirm_text=lambda a: f"Update Edwin now{(' from ' + a['source']) if a.get('source') else ''}? "
             "He'll restart and be offline for about a minute.", group="core"),
    ]
