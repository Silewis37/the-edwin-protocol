"""What Edwin remembers, made visible: list, edit, forget (Settings → Memory), plus a quiet nightly pass that merges
memories saying the same thing ("Prefers texts" + "Likes texting better than calls" → one line).

Memories belong to one person (person_id) or are shared by the household (person_id NULL). People with restricted
access only ever see and change their own.
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.memories")


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", (t or "").lower())).strip()


class Memories:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        db = edwin.db
        cols = {r["name"] for r in db.query("PRAGMA table_info(memories)")}
        if "updated" not in cols:
            db.execute("ALTER TABLE memories ADD COLUMN updated REAL")
        if "source" not in cols:
            db.execute("ALTER TABLE memories ADD COLUMN source TEXT DEFAULT ''")

    def owners(self) -> list[dict]:
        """Everyone who has memories, with counts (for the person picker)."""
        e = self.edwin
        counts = {r["person_id"]: r["n"] for r in e.db.query(
            "SELECT person_id, COUNT(*) n FROM memories GROUP BY person_id")}
        out = [{"id": p["id"], "name": p["name"], "count": counts.get(p["id"], 0)}
               for p in e.people.list() if p.get("role") != "guest"]
        out.append({"id": None, "name": "Household (shared)", "count": counts.get(None, 0)})
        return out

    def list(self, person_id: int | None, query: str = "") -> list[dict]:
        rows = self.edwin.db.query("SELECT id, person_id, content, tags, created, updated, source FROM memories "
                                   "WHERE person_id IS ? ORDER BY COALESCE(updated, created) DESC", (person_id,))
        if query:
            q = query.lower()
            rows = [r for r in rows if q in (r["content"] + " " + (r["tags"] or "")).lower()]
        return rows

    def get(self, mid: int) -> dict | None:
        return self.edwin.db.one("SELECT * FROM memories WHERE id=?", (mid,))

    def add(self, person_id: int | None, content: str, tags: str = "", source: str = "settings") -> int:
        content = content.strip()
        if not content:
            raise ValueError("Write what Edwin should remember.")
        return self.edwin.db.insert("INSERT INTO memories(person_id,content,tags,created,updated,source) "
                                    "VALUES(?,?,?,?,?,?)", (person_id, content, tags, time.time(), time.time(), source))

    def update(self, mid: int, content: str) -> None:
        if not content.strip():
            raise ValueError("A memory can't be empty — use Forget instead.")
        self.edwin.db.execute("UPDATE memories SET content=?, updated=? WHERE id=?", (content.strip(), time.time(), mid))

    def delete(self, mid: int) -> bool:
        return self.edwin.db.execute("DELETE FROM memories WHERE id=?", (mid,)).rowcount > 0

    def clear(self, person_id: int | None) -> int:
        return self.edwin.db.execute("DELETE FROM memories WHERE person_id IS ?", (person_id,)).rowcount

    # ── nightly tidy-up ──
    async def merge(self, person_id: int | None) -> dict:
        """Remove exact duplicates, then let the helper model merge lines that state the same fact."""
        db = self.edwin.db
        rows = self.list(person_id)
        seen: dict[str, int] = {}
        dropped = 0
        for r in sorted(rows, key=lambda r: r["id"]):
            k = _norm(r["content"])
            if k in seen:
                db.execute("DELETE FROM memories WHERE id=?", (r["id"],))
                dropped += 1
            else:
                seen[k] = r["id"]
        rows = self.list(person_id)
        merged = 0
        if len(rows) >= 6:
            listing = "\n".join(f"#{r['id']}: {r['content']}" for r in rows[:300])
            try:
                raw = await self.edwin.agent.quick(
                    "These are facts an assistant remembers about one person. Find groups that state the SAME fact "
                    "(duplicates or near-duplicates, or an old value replaced by a newer one). Do not group facts that "
                    "are merely related. Reply with JSON only: {\"merge\": [{\"ids\": [12, 40], \"content\": \"the "
                    "single merged fact, keeping every detail and the newest value\"}]}. Reply {\"merge\": []} if "
                    "nothing should be merged.\n\n" + listing, max_tokens=1500)
                m = re.search(r"\{.*\}", raw or "", re.S)
                groups = (json.loads(m.group(0)) if m else {}).get("merge") or []
            except Exception as ex:
                log.info("memory merge skipped: %s", ex)
                groups = []
            valid = {r["id"] for r in rows}
            used: set[int] = set()
            for g in groups[:25]:
                ids = [int(i) for i in g.get("ids") or [] if str(i).isdigit() and int(i) in valid and int(i) not in used]
                text = str(g.get("content") or "").strip()
                if len(ids) < 2 or not text or len(text) > 600:
                    continue
                keep, rest = ids[0], ids[1:]
                db.execute("UPDATE memories SET content=?, updated=?, tags=TRIM(COALESCE(tags,'') || ' merged') "
                           "WHERE id=?", (text, time.time(), keep))
                for i in rest:
                    db.execute("DELETE FROM memories WHERE id=?", (i,))
                used.update(ids)
                merged += len(rest)
        if dropped or merged:
            self.edwin.db.log("memory_merge", {"person": person_id, "duplicates": dropped, "merged": merged})
        return {"duplicates": dropped, "merged": merged}

    async def merge_all(self) -> dict:
        total = {"duplicates": 0, "merged": 0}
        for o in self.owners():
            if o["count"] >= 2:
                r = await self.merge(o["id"])
                total["duplicates"] += r["duplicates"]
                total["merged"] += r["merged"]
        return total
