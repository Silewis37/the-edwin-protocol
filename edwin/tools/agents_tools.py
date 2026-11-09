"""Agents working together: hand a question to another agent (Forge, Ledger, Atlas…) and get its answer back.
On Discord the other agent's answer is posted in the channel under its own name; elsewhere it comes back to the
agent that asked, which passes it on."""
from __future__ import annotations

from .base import Tool, ToolContext, ToolResult, schema

MAX_DEPTH = 2          # Ledger → Forge → Atlas, but no further (and never in a loop)


def tools(edwin) -> list[Tool]:
    async def ask(a, ctx: ToolContext):
        M = edwin.modes
        ok, target = M.find(a.get("agent", ""))
        if not ok:
            names = [edwin.settings.assistant_name] + [M.label(m) for m in M.all()]
            return ToolResult("Unknown agent. The team: " + ", ".join(names), is_error=True)
        request = (a.get("request") or "").strip()
        if not request:
            return ToolResult("Say what to ask them.", is_error=True)
        me = M.current(ctx.person, ctx.session_id)
        if M.label(target) == M.label(me):
            return ToolResult("That's you — answer it yourself.", is_error=True)
        depth = ctx.session_id.count("~")
        if depth >= MAX_DEPTH:
            return ToolResult("Too many hand-offs in a row; answer with what you have.", is_error=True)
        # the other agent gets its own side conversation (so its history is its own), bound to it
        sub = f"{ctx.session_id}~{M.slug(target)}"
        M.set_channel_agent(sub, target)
        meta = edwin.sessions.meta(ctx.session_id)
        if meta.get("discord_channel"):
            edwin.sessions.set_meta(sub, discord_channel=meta["discord_channel"])
        prompt = (f"({M.label(me)} is handing you this on behalf of {ctx.person.name}"
                  + (f". Context: {a['context']}" if a.get("context") else "") + f")\n{request}")
        answer = await edwin.agent.respond(sub, prompt, ctx.person, source="agent")
        answer = (answer or "").split("\n---")[0].strip() if ctx.session_id.startswith("dc-") else (answer or "").strip()
        dc = getattr(edwin, "discord", None)
        if meta.get("discord_channel") and dc is not None and dc.client is not None:
            try:
                await dc.post_as(meta["discord_channel"], target, answer)
                return (f"{M.label(target)} answered in the channel already (as themselves). Don't repeat it; add only "
                        f"what's yours to add, or nothing. Their answer:\n{answer[:3000]}")
            except Exception:
                pass
        return f"{M.label(target)}'s answer (pass it on, credited to {M.label(target)}):\n{answer[:6000]}"

    return [
        Tool("ask_agent", "Hand a question or task to another agent on the team and get its answer — e.g. Ledger asks "
             "Forge to write a script, Forge asks Atlas to research a library. agent = the agent's name (or mode, or "
             "the assistant's name). Use when it's clearly another agent's speciality or the user asks for them.",
             schema({"agent": {"type": "string"}, "request": {"type": "string"},
                     "context": {"type": "string", "description": "Anything they need to know from this chat"}},
                    ["agent", "request"]), ask, min_role="member", group="core"),
    ]
