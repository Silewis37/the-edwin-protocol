"""Launch, find and close applications and games on your computers (this one or Edwin nodes)."""
from __future__ import annotations

from .base import ROLE_RANK, Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    def allowed(ctx: ToolContext) -> bool:
        return ctx.person.rank >= ROLE_RANK.get(edwin.settings.apps_min_role or "member", 1)

    async def run(action: str, computer: str, args: dict) -> dict:
        target = edwin.nodes.default_for_apps(computer)
        res = await edwin.nodes.command(target, f"apps.{action}", args, timeout=120)
        res["computer"] = edwin.nodes.find(target) or target
        return res

    def fmt(res: dict) -> ToolResult:
        import json
        return ToolResult(json.dumps(res, indent=1)[:12000], is_error=not res.get("ok", False))

    async def launch(a, ctx: ToolContext):
        if not allowed(ctx):
            return ToolResult("You're not allowed to launch apps on the owner's computers.", is_error=True)
        res = await run("launch", a.get("computer", ""), {"name": a["name"]})
        edwin.db.log("app_launch", {"by": ctx.person.name, "app": res.get("app") or a["name"], "computer": res.get("computer")})
        return fmt(res)

    async def find(a, ctx):
        return fmt(await run("list" if not a.get("query") else "search", a.get("computer", ""),
                             {"query": a.get("query", ""), "kind": a.get("kind", "")}))

    async def close(a, ctx: ToolContext):
        if not allowed(ctx):
            return ToolResult("You're not allowed to close apps on the owner's computers.", is_error=True)
        return fmt(await run("close", a.get("computer", ""), {"name": a["name"]}))

    async def running(a, ctx):
        return fmt(await run("running", a.get("computer", ""), {"name": a["name"]}))

    async def rescan(a, ctx):
        return fmt(await run("rescan", a.get("computer", ""), {}))

    comp = {"computer": {"type": "string", "description": "e.g. desktop, laptop; empty = the default computer"}}
    return [
        Tool("app_launch", "Launch an application or game on the user's computer by name — Steam/Epic games, Roblox, "
             "Discord, Chrome, Spotify, Office, Store apps, anything in the Start menu. Fuzzy names are fine "
             "('phasmo', 'minecraft'). If the result has did_you_mean, ask which one.",
             schema({"name": {"type": "string"}, **comp}, ["name"]), launch, group="core"),
        Tool("app_find", "List or search installed apps/games on a computer (kind: 'steam game', 'epic game', 'app').",
             schema({"query": {"type": "string"}, "kind": {"type": "string"}, **comp}), find, group="core"),
        Tool("app_close", "Close (quit) a running application or game on a computer.",
             schema({"name": {"type": "string"}, **comp}, ["name"]), close, confirm="ask",
             confirm_text=lambda a: f"Close {a.get('name')} on {a.get('computer') or 'the default computer'}? Unsaved work in it would be lost.",
             group="core"),
        Tool("app_running", "Check whether an app or game is running on a computer.",
             schema({"name": {"type": "string"}, **comp}, ["name"]), running, group="core"),
        Tool("apps_rescan", "Re-scan a computer for newly installed apps and games.", schema(comp), rescan, group="core"),
    ]
