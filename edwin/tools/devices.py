"""Device actions on your computers via Edwin nodes — VPN control."""
from __future__ import annotations

import json

from .base import ROLE_RANK, Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    async def computers(a, ctx):
        rows = edwin.nodes.list()
        return "\n".join(f"- {r['name']} ({r['where']}{', ' + r['system'] if r.get('system') else ''}) · VPN profiles: "
                         f"{', '.join(r['vpn']) or 'none'}" for r in rows)

    async def vpn(a, ctx: ToolContext):
        need = edwin.settings.vpn_min_role or "owner"
        if ctx.person.rank < ROLE_RANK.get(need, 2):
            return ToolResult(f"Only {need}s may switch VPNs.", is_error=True)
        action = a.get("action", "status")
        args = {"profile": a.get("profile", ""), "minutes": a.get("minutes") or 0}
        res = await edwin.nodes.command(a.get("computer", ""), f"vpn.{action}", args)
        edwin.db.log("vpn", {"by": ctx.person.name, "computer": a.get("computer"), **args, "action": action,
                             "ok": res.get("ok")})
        return ToolResult(json.dumps(res, indent=1), is_error=not res.get("ok", False))

    def needs_confirm(a: dict) -> str:
        return "ask" if a.get("action") in ("connect", "disconnect") else "never"

    def confirm_text(a: dict) -> str:
        m = f" for {a['minutes']} minutes (then it switches back automatically)" if a.get("minutes") else ""
        return f"{a.get('action', '').title()} VPN '{a.get('profile', '')}' on {a.get('computer') or 'this computer'}{m}."

    return [
        Tool("computers_list", "List the computers Edwin can act on (this one plus connected Edwin nodes) and "
             "their VPN profiles.", schema({}), computers, group="core"),
        Tool("vpn", "Control VPNs on the user's computers: action list | status | connect | disconnect. "
             "'minutes' makes it temporary — it switches back on its own (use it when dropping a VPN the computer "
             "needs to reach Edwin).",
             schema({"computer": {"type": "string", "description": "e.g. desktop, laptop; empty = this computer"},
                     "action": {"type": "string", "enum": ["list", "status", "connect", "disconnect"]},
                     "profile": {"type": "string"}, "minutes": {"type": "number"}}, ["action"]),
             vpn, confirm=needs_confirm, confirm_text=confirm_text, group="core"),
    ]
