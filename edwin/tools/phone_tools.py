"""Phone tools: call a business for the owner, call the owner's phone, hang up, list calls."""
from __future__ import annotations

import asyncio

from .base import Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    class _Ph:                       # edwin.phone is created after the tools load
        def __getattr__(self, k):
            return getattr(edwin.phone, k)
    ph = _Ph()

    async def phone_call(a, ctx: ToolContext):
        try:
            c = await ph.place("task", a["number"], name=a.get("contact_name", ""), task=a["task"])
        except Exception as ex:
            return ToolResult(str(ex), is_error=True)
        return (f"Calling {c.name or c.number} now (call id {c.id}). Tell the user in one short sentence that you're "
                "ringing them and will report back when the call ends. Don't wait for the result.")

    async def call_me(a, ctx: ToolContext):
        try:
            if ctx.person.role != "owner" and ctx.person.id is not None:
                c = await ph.call_person(ctx.person.id, a.get("message") or "", reason=a.get("message", ""))
                return f"Ringing {ctx.person.name}'s phone now (call id {c.id})."
            c = await ph.call_owner(a.get("message") or "", reason=a.get("message", ""))
        except Exception as ex:
            return ToolResult(str(ex), is_error=True)
        return f"Ringing the owner's phone now (call id {c.id})."

    async def phone_hangup(a, ctx: ToolContext):
        c = ph.by_session(ctx.session_id)
        if not c:
            return ToolResult("You're not on a phone call.", is_error=True)
        c.__dict__["hangup_after_reply"] = True

        async def later():
            await asyncio.sleep(6)            # let the goodbye play
            await ph.finish(c, outcome="completed")
        asyncio.create_task(later())
        return "Hanging up after your goodbye. Say goodbye now (one short sentence)."

    async def phone_calls(a, ctx: ToolContext):
        live = [c.public() for c in ph.calls.values()]
        rows = edwin.db.query("SELECT ts, data FROM activity WHERE kind='phone_call' ORDER BY id DESC LIMIT 10")
        return {"live_or_recent": live, "history": rows}

    def show(a):
        return (f"Number: {a.get('number')}\nWho: {a.get('contact_name', '')}\n\nWhat I'll do on the call:\n{a.get('task', '')}\n\n"
                "I'll say I'm an AI assistant, stay within this brief, and check with you before agreeing to anything else.")

    P = dict(group="phone")
    return [
        Tool("phone_call",
             "Phone a business or person for the owner and handle the conversation yourself (book a table, ask opening "
             "hours, reschedule an appointment…). Only use a number you actually found (web search, contacts, email, "
             "the user) — never guess one. Write a clear brief: goal, name to book under, party size/times/flexibility, "
             "what you may and may not agree to, and a callback number only if the user gave it. The call runs in the "
             "background; you'll get a report when it ends.",
             schema({"number": {"type": "string", "description": "Phone number, e.g. +1 919 555 0134"},
                     "contact_name": {"type": "string", "description": "Who you're calling, e.g. 'Luigi's Trattoria'"},
                     "task": {"type": "string", "description": "The brief for the call"}}, ["number", "task"]),
             phone_call, min_role="owner", confirm="always", confirm_text=show, **P),
        Tool("call_me", "Ring the owner's own phone now (e.g. 'call me when the build finishes', 'call me in 10 minutes' "
             "via a scheduled task). Speak the message when they answer and then talk with them.",
             schema({"message": {"type": "string"}}), call_me, min_role="owner", **P),
        Tool("phone_hangup", "End the phone call you're on (after saying goodbye).", schema({}), phone_hangup, **P),
        Tool("phone_calls", "Live and recent phone calls with outcomes and summaries.", schema({}), phone_calls,
             min_role="owner", **P),
    ]
