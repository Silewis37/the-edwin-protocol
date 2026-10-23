"""Lists: shopping, groceries, packing, to-do — quick household lists by voice."""
from __future__ import annotations

from .base import Tool, schema


def tools(edwin) -> list[Tool]:
    db = edwin.db

    def all_lists() -> dict:
        return db.kv_get("lists", {})

    def save(d: dict) -> None:
        db.kv_set("lists", d)
        edwin.hub.broadcast_nowait({"type": "lists"})

    async def add(a, ctx):
        d = all_lists()
        name = a["list"].strip().lower()
        items = d.setdefault(name, [])
        added = []
        for it in a["items"]:
            it = it.strip()
            if it and it.lower() not in (x.lower() for x in items):
                items.append(it)
                added.append(it)
        save(d)
        return f"Added to {name}: {', '.join(added) or 'nothing new'}. ({len(items)} items)"

    async def remove(a, ctx):
        d = all_lists()
        name = a["list"].strip().lower()
        items = d.get(name, [])
        gone = [x for x in items if any(r.lower() in x.lower() for r in a["items"])]
        d[name] = [x for x in items if x not in gone]
        save(d)
        return f"Removed {', '.join(gone) or 'nothing'} from {name}."

    async def show(a, ctx):
        d = all_lists()
        if a.get("list"):
            name = a["list"].strip().lower()
            items = d.get(name, [])
            return f"{name} ({len(items)}):\n" + "\n".join(f"- {x}" for x in items) if items else f"The {name} list is empty."
        return "\n".join(f"- {k}: {len(v)} items" for k, v in d.items()) or "No lists yet."

    async def clear(a, ctx):
        d = all_lists()
        d.pop(a["list"].strip().lower(), None)
        save(d)
        return "List cleared."

    return [
        Tool("list_add", "Add items to a named list (shopping, groceries, packing, todo, gifts…). Creates it if needed.",
             schema({"list": {"type": "string"}, "items": {"type": "array", "items": {"type": "string"}}}, ["list", "items"]),
             add, group="core"),
        Tool("list_remove", "Remove/check off items from a list.",
             schema({"list": {"type": "string"}, "items": {"type": "array", "items": {"type": "string"}}}, ["list", "items"]),
             remove, group="core"),
        Tool("list_show", "Show one list, or all lists.", schema({"list": {"type": "string"}}), show, group="core"),
        Tool("list_clear", "Delete a whole list.", schema({"list": {"type": "string"}}, ["list"]), clear, confirm="ask",
             group="core"),
    ]
