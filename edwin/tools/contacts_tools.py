"""Contacts tools — always the list of the person Edwin is talking to (none for unknown voices)."""
from __future__ import annotations

from .base import Tool, ToolResult, schema

NO_LIST = ("I don't recognise who's speaking, so I can't open a contact list. (Contacts are personal: train your "
           "voice in People & voices, or choose who this device belongs to in Settings → General.)")


def tools(edwin) -> list[Tool]:
    C = lambda: edwin.contacts  # noqa: E731  (created after the tools are registered)

    def who(ctx):
        return C().owner_of(ctx.person)

    async def search(a, ctx):
        pid = who(ctx)
        if pid is None:
            return NO_LIST
        rows = C().list(pid, a.get("query", ""))
        if not rows:
            return f"No contact matches “{a.get('query', '')}” in {ctx.person.name}'s contacts." if a.get("query") \
                else f"{ctx.person.name} has no contacts yet."
        return f"{ctx.person.name}'s contacts ({len(rows)}):\n" + "\n".join(C().brief(c) for c in rows[:25])

    async def add(a, ctx):
        pid = who(ctx)
        if pid is None:
            return NO_LIST
        dup = [c for c in C().list(pid, a["name"]) if c["name"].lower() == a["name"].lower()]
        if dup and not a.get("allow_duplicate"):
            return ToolResult(f"{a['name']} is already in the contacts as #{dup[0]['id']}. Use contact_update to "
                              "change it (or allow_duplicate=true).", is_error=True)
        try:
            c = C().save(pid, a)
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        return f"Added to {ctx.person.name}'s contacts: {C().brief(c)}"

    async def update(a, ctx):
        pid = who(ctx)
        if pid is None:
            return NO_LIST
        cid = a.get("id")
        if not cid:
            hits = C().list(pid, a.get("match", ""))
            if len(hits) != 1:
                return ToolResult("Which contact? " + ("; ".join(C().brief(c) for c in hits[:6]) or "No match.")
                                  + " Pass id.", is_error=True)
            cid = hits[0]["id"]
        cur = C().get(pid, int(cid))
        if not cur:
            return ToolResult("No such contact in this person's list.", is_error=True)
        ch = {k: v for k, v in a.items() if k not in ("id", "match", "add_phone", "add_email")}
        if a.get("add_phone"):
            ch["phones"] = cur["phones"] + [a["add_phone"]]
        if a.get("add_email"):
            ch["emails"] = cur["emails"] + [a["add_email"]]
        c = C().save(pid, ch, int(cid))
        return f"Updated: {C().brief(c)}"

    async def delete(a, ctx):
        pid = who(ctx)
        if pid is None:
            return NO_LIST
        c = C().get(pid, int(a["id"]))
        if not c:
            return ToolResult("No such contact in this person's list.", is_error=True)
        C().delete(pid, c["id"])
        return f"Deleted {c['name']} from {ctx.person.name}'s contacts."

    fields = {"name": {"type": "string"}, "nickname": {"type": "string"},
              "relation": {"type": "string", "description": "e.g. mom, boss, plumber"},
              "phones": {"type": "array", "items": {"type": "string"}}, "emails": {"type": "array", "items": {"type": "string"}},
              "address": {"type": "string"}, "company": {"type": "string"}, "birthday": {"type": "string"},
              "notes": {"type": "string"}, "favorite": {"type": "boolean"}}
    return [
        Tool("contacts_search", "Search the CURRENT speaker's own contacts (by name, nickname, relation like 'mom', "
             "company, or part of a number). Empty query lists them. Use it before calling, texting or emailing "
             "someone by name.", schema({"query": {"type": "string"}}), search, min_role="member", group="core"),
        Tool("contact_add", "Add someone to the current speaker's contacts.", schema(
            {**fields, "allow_duplicate": {"type": "boolean"}}, ["name"]), add, min_role="member", group="core"),
        Tool("contact_update", "Change a contact in the current speaker's list (id from contacts_search, or match= a "
             "name). Fields replace; add_phone/add_email append.", schema(
                 {"id": {"type": "integer"}, "match": {"type": "string"}, **fields,
                  "add_phone": {"type": "string"}, "add_email": {"type": "string"}}), update, min_role="member",
             group="core"),
        Tool("contact_delete", "Delete a contact from the current speaker's list.", schema({"id": {"type": "integer"}},
             ["id"]), delete, min_role="member", group="core", confirm="always",
             confirm_text=lambda a: f"Delete contact #{a.get('id')}?"),
    ]
