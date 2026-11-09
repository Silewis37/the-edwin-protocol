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
            c = await ph.place("task", a["number"], name=a.get("contact_name", ""), task=a["task"],
                               language=a.get("language", ""))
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

    async def call_notes(a, ctx: ToolContext):
        rows = edwin.phone.notes(int(a.get("limit") or 8), a.get("query", ""))
        if not rows:
            return "No call notes yet." if not a.get("query") else "No call notes match."
        import time as _t
        return "\n".join(
            f"- {_t.strftime('%a %d %b %I:%M %p', _t.localtime(r['ts']))} · {r['name'] or r['number']} "
            f"({r['direction']}, {r['outcome']}): {r['summary'] or '(no summary)'}"
            + (f" To do: {'; '.join(r['actions'])}" if r["actions"] else "") for r in rows)

    async def phone_block(a, ctx: ToolContext):
        num = await edwin.phone.block(number=a["number"])
        return f"Blocked {num}: calls are rejected and texts ignored. Unblock in Settings → Integrations → Phone calls."

    async def sms_send(a, ctx: ToolContext):
        to = a.get("to", "")
        try:
            num = edwin.sms.resolve(to, ctx.person)
            await edwin.sms.send(num, a["message"], by=ctx.person.name)
        except Exception as ex:
            return ToolResult(str(ex), is_error=True)
        return f"Texted {to} ({num})."

    def show_sms(a):
        return f"To: {a.get('to')}\n\n{a.get('message', '')}"

    def show(a):
        return (f"Number: {a.get('number')}\nWho: {a.get('contact_name', '')}"
                + (f"\nLanguage: {a['language']}" if a.get("language") else "")
                + f"\n\nWhat I'll do on the call:\n{a.get('task', '')}\n\n"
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
                     "task": {"type": "string", "description": "The brief for the call"},
                     "language": {"type": "string", "description": "Speak this language on the call (e.g. Spanish) "
                                  "when the business may not speak English; the HUD shows an English translation."}},
                    ["number", "task"]),
             phone_call, min_role="owner", confirm="always", confirm_text=show, **P),
        Tool("call_me", "Ring the owner's own phone now (e.g. 'call me when the build finishes', 'call me in 10 minutes' "
             "via a scheduled task). Speak the message when they answer and then talk with them.",
             schema({"message": {"type": "string"}}), call_me, min_role="owner", **P),
        Tool("phone_hangup", "End the phone call you're on (after saying goodbye).", schema({}), phone_hangup, **P),
        Tool("phone_calls", "Live and recent phone calls with outcomes and summaries.", schema({}), phone_calls,
             min_role="owner", **P),
        Tool("call_notes", "Notes from past phone calls (summary + to-dos), newest first. query filters by name, "
             "number or content — e.g. 'what did the plumber say?'.",
             schema({"query": {"type": "string"}, "limit": {"type": "integer"}}), call_notes, min_role="owner", **P),
        Tool("phone_block", "Block a phone number from calling or texting Edwin.",
             schema({"number": {"type": "string"}}, ["number"]), phone_block, min_role="owner", confirm="ask", **P),
        Tool("sms_send", "Send a text message from Edwin's number. to = a person in People, a contact name, 'me', or a "
             "phone number. Keep it short and sign it as the assistant when texting someone other than the owner.",
             schema({"to": {"type": "string"}, "message": {"type": "string"}}, ["to", "message"]), sms_send,
             min_role="member", confirm=lambda a: "never" if str(a.get("to", "")).strip().lower() in ("me", "myself")
             else "always", confirm_text=show_sms, **P),
    ]
