"""Long-term memory: durable facts per person (and shared household facts)."""
from __future__ import annotations

import time

from .base import Tool, ToolContext, schema


def tools(edwin) -> list[Tool]:
    db = edwin.db

    async def save(a: dict, ctx: ToolContext) -> str:
        content = a["content"].strip()
        pid = None if a.get("shared") else ctx.person.id
        dup = db.one("SELECT id FROM memories WHERE content=? AND person_id IS ?", (content, pid))
        if dup:
            return "Already remembered."
        mid = db.insert("INSERT INTO memories(person_id,content,tags,created,updated,source) VALUES(?,?,?,?,?,?)",
                        (pid, content, a.get("tags", ""), time.time(), time.time(), ctx.session_id.split("-")[0]))
        await ctx.emit({"type": "memory", "action": "saved", "content": content})
        return f"Remembered (#{mid})."

    async def search(a: dict, ctx: ToolContext) -> str:
        q = a.get("query", "").strip()
        words = [w for w in q.lower().split() if len(w) > 2]
        rows = db.query("SELECT id,content,tags,created,person_id FROM memories WHERE person_id IS ? OR person_id IS NULL "
                        "ORDER BY id DESC LIMIT 500", (ctx.person.id,))
        if words:
            scored = [(sum(w in (r["content"] + " " + r["tags"]).lower() for w in words), r) for r in rows]
            rows = [r for s, r in sorted(scored, key=lambda x: -x[0]) if s > 0][:30]
        else:
            rows = rows[:30]
        if not rows:
            return "Nothing remembered about that."
        return "\n".join(f"#{r['id']}: {r['content']}" + (" (shared)" if r["person_id"] is None else "") for r in rows)

    async def forget(a: dict, ctx: ToolContext) -> str:
        mid = int(a["id"])
        r = db.one("SELECT person_id FROM memories WHERE id=?", (mid,))
        if not r:
            return "No such memory."
        if r["person_id"] not in (ctx.person.id, None) and ctx.person.role != "owner":
            return "That memory belongs to someone else."
        db.execute("DELETE FROM memories WHERE id=?", (mid,))
        return f"Forgotten #{mid}."

    async def update(a: dict, ctx: ToolContext) -> str:
        mid = int(a["id"])
        r = db.one("SELECT person_id FROM memories WHERE id=?", (mid,))
        if not r:
            return "No such memory."
        if r["person_id"] not in (ctx.person.id, None) and ctx.person.role != "owner":
            return "That memory belongs to someone else."
        db.execute("UPDATE memories SET content=?, updated=? WHERE id=?", (a["content"].strip(), time.time(), mid))
        return f"Updated #{mid}."

    return [
        Tool("memory_update", "Correct a remembered fact by id (e.g. they moved, changed jobs, new preference). Search "
             "first to get the id.", schema({"id": {"type": "integer"}, "content": {"type": "string"}},
                                            ["id", "content"]), update, group="core"),
        Tool("memory_save", "Remember a durable fact about the current speaker (preferences, people in their life, "
             "routines, important dates, how they like things done). Use shared=true for household/company facts "
             "everyone may know.",
             schema({"content": {"type": "string"}, "tags": {"type": "string"},
                     "shared": {"type": "boolean"}}, ["content"]), save, group="core"),
        Tool("memory_search", "Search long-term memories for the current speaker (plus shared ones).",
             schema({"query": {"type": "string"}}), search, group="core"),
        Tool("memory_forget", "Delete a memory by id (when asked to forget something).",
             schema({"id": {"type": "integer"}}, ["id"]), forget, group="core"),
    ]
