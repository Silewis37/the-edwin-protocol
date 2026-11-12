"""Missions (long background jobs) from chat: "make that a mission", "how's the heat pump mission going?",
"pause it", "tell the mission to only look at Mitsubishi"."""
from __future__ import annotations

from .base import Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    M = lambda: edwin.missions  # noqa: E731

    def mine(ctx: ToolContext, mid: int) -> dict | None:
        m = M().get(mid)
        if not m or (ctx.person.role != "owner" and m["person_id"] != ctx.person.id):
            return None
        return m

    async def start(a, ctx: ToolContext):
        if ctx.person.role == "guest" or ctx.session_id.startswith("mission-"):
            return ToolResult("Missions can't be started from here.", is_error=True)
        try:
            m = M().create(ctx.person, a.get("goal", ""), a.get("title", ""), a.get("agent", ""),
                           int(a.get("max_steps") or 12))
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        return (f"Mission #{m['id']} “{m['title']}” started in the background (up to {m['max_steps']} steps). "
                "It's on the Missions board; Edwin will tell you when it's done or needs you.")

    async def lst(a, ctx: ToolContext):
        rows = M().list(ctx.person.id, everyone=ctx.person.role == "owner", limit=15)
        if not rows:
            return "No missions yet."
        out = []
        for m in rows:
            p = M().public(m)
            line = f"#{m['id']} [{m['status']}] {m['title']} — step {m['step']}/{m['max_steps']}"
            if m["status"] == "waiting":
                line += f" · asks: {m['question']}"
            elif m["status"] == "done":
                line += f" · result: {m['result'][:300]}"
            elif p["last"]:
                line += f" · latest: {p['last'][:200]}"
            out.append(line)
        return "\n".join(out)

    async def control(a, ctx: ToolContext):
        mid = int(a.get("id") or 0)
        if not mine(ctx, mid):
            return ToolResult("No such mission.", is_error=True)
        act = a.get("action")
        try:
            if act == "pause":
                m = M().pause(mid)
            elif act == "resume":
                m = M().resume(mid)
            elif act == "stop":
                m = M().stop(mid)
            elif act in ("steer", "answer"):
                m = M().steer(mid, a.get("note", ""), ctx.person.name)
            elif act == "delete":
                M().delete(mid)
                return f"Mission #{mid} deleted."
            else:
                return ToolResult("action: pause | resume | stop | steer | delete", is_error=True)
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        return f"Mission #{mid} is now {m['status']}."

    return [
        Tool("mission_start", "Start a MISSION: a longer job Edwin works on by himself in the background, step by "
             "step, while the user does other things (research and compare, go through many emails/files, plan "
             "something, draft several documents). Use for 'make that a mission', 'work on this in the background', "
             "or anything that clearly needs many steps. agent = optional agent/mode name to do it (e.g. Forge). "
             "Not for quick questions.",
             schema({"goal": {"type": "string", "description": "the whole job, with any constraints"},
                     "title": {"type": "string"}, "agent": {"type": "string"},
                     "max_steps": {"type": "integer", "description": "default 12, max 40"}}, ["goal"]),
             start, min_role="member", group="core"),
        Tool("mission_list", "The missions board: what each mission is doing, its latest step, questions and results.",
             schema({}), lst, min_role="member", group="core"),
        Tool("mission_control", "Pause, resume, stop, delete a mission, or steer it with new instructions / answer its "
             "question (action=steer, note=…).",
             schema({"id": {"type": "integer"}, "action": {"type": "string",
                     "enum": ["pause", "resume", "stop", "steer", "answer", "delete"]},
                     "note": {"type": "string"}}, ["id", "action"]), control, min_role="member", group="core"),
    ]
