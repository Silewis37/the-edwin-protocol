"""Conversation persistence + automatic compaction of long histories."""
from __future__ import annotations

import copy
import json
import time
from typing import Any

from .db import DB

# Roughly 4 chars per token. Compact when the live history gets this big.
COMPACT_AT_CHARS = 450_000
KEEP_RECENT_MESSAGES = 24
IMAGE_KEEP_TURNS = 2


class Sessions:
    def __init__(self, db: DB):
        self.db = db

    def ensure(self, sid: str, title: str = "") -> None:
        if not self.db.one("SELECT id FROM sessions WHERE id=?", (sid,)):
            now = time.time()
            self.db.execute("INSERT INTO sessions(id,title,created,updated) VALUES(?,?,?,?)",
                            (sid, title or "Conversation", now, now))

    def list(self) -> list[dict]:
        rows = self.db.query("SELECT id,title,created,updated FROM sessions WHERE id NOT LIKE 'tmp-%' "
                             "ORDER BY updated DESC LIMIT 100")
        for r in rows:
            r["meta"] = self.meta(r["id"])
        return rows

    def meta(self, sid: str) -> dict:
        return self.db.kv_get(f"session_meta:{sid}", {}) or {}

    def set_meta(self, sid: str, **kw) -> dict:
        m = self.meta(sid)
        m.update({k: v for k, v in kw.items() if v is not None})
        self.db.kv_set(f"session_meta:{sid}", m)
        return m

    def summary(self, sid: str) -> str:
        r = self.db.one("SELECT summary FROM sessions WHERE id=?", (sid,))
        return (r or {}).get("summary") or ""

    def load(self, sid: str) -> list[dict]:
        rows = self.db.query(
            "SELECT role, content FROM messages WHERE session_id=? AND archived=0 ORDER BY id", (sid,))
        return [{"role": r["role"], "content": json.loads(r["content"])} for r in rows]

    def _ensure_engine(self) -> None:
        """messages.engine: which AI wrote an assistant message (e.g. 'Claude · claude-sonnet-4-5', 'Local · qwen3.5:9b')."""
        if getattr(self, "_engine_col", False):
            return
        cols = {r["name"] for r in self.db.query("PRAGMA table_info(messages)")}
        if "engine" not in cols:
            self.db.execute("ALTER TABLE messages ADD COLUMN engine TEXT DEFAULT ''")
        self._engine_col = True

    def load_with_ids(self, sid: str) -> list[dict]:
        self._ensure_engine()
        rows = self.db.query(
            "SELECT id, role, content, speaker, created, engine FROM messages WHERE session_id=? AND archived=0 ORDER BY id",
            (sid,))
        for r in rows:
            r["content"] = json.loads(r["content"])
        return rows

    def append(self, sid: str, role: str, content: Any, speaker: str = "", engine: str = "") -> None:
        self.ensure(sid)
        now = time.time()
        self._ensure_engine()
        self.db.insert("INSERT INTO messages(session_id,role,content,speaker,created,engine) VALUES(?,?,?,?,?,?)",
                       (sid, role, json.dumps(content, default=str), speaker, now, engine))
        self.db.execute("UPDATE sessions SET updated=? WHERE id=?", (now, sid))

    def clear(self, sid: str) -> None:
        self.db.execute("UPDATE messages SET archived=1 WHERE session_id=?", (sid,))
        self.db.execute("UPDATE sessions SET summary='' WHERE id=?", (sid,))

    def set_title(self, sid: str, title: str) -> None:
        self.db.execute("UPDATE sessions SET title=? WHERE id=?", (title[:80], sid))

    # ── compaction ──────────────────────────────────────────────────
    def needs_compaction(self, sid: str) -> bool:
        r = self.db.one("SELECT SUM(LENGTH(content)) AS n FROM messages WHERE session_id=? AND archived=0", (sid,))
        return bool(r and r["n"] and r["n"] > COMPACT_AT_CHARS)

    def split_for_compaction(self, sid: str) -> tuple[list[dict], int | None]:
        """Return (old messages to summarise, id of first message to keep)."""
        rows = self.load_with_ids(sid)
        if len(rows) <= KEEP_RECENT_MESSAGES:
            return [], None
        # The kept history must start on a plain user turn (not a tool_result reply).
        cut = len(rows) - KEEP_RECENT_MESSAGES
        while cut < len(rows) and not _is_plain_user(rows[cut]):
            cut += 1
        if cut >= len(rows):
            return [], None
        return rows[:cut], rows[cut]["id"]

    def archive_before(self, sid: str, keep_from_id: int, summary: str) -> None:
        self.db.execute("UPDATE messages SET archived=1 WHERE session_id=? AND id<?", (sid, keep_from_id))
        self.db.execute("UPDATE sessions SET summary=? WHERE id=?", (summary, sid))


def _is_plain_user(row: dict) -> bool:
    if row["role"] != "user":
        return False
    c = row["content"]
    if isinstance(c, str):
        return True
    return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def transcript_text(rows: list[dict], limit: int = 120_000) -> str:
    """Flatten messages into readable text for summarisation."""
    out = []
    for r in rows:
        c = r["content"]
        if isinstance(c, str):
            out.append(f"{r['role'].upper()}: {c}")
            continue
        for b in c:
            t = b.get("type")
            if t == "text":
                out.append(f"{r['role'].upper()}: {b['text']}")
            elif t in ("tool_use", "server_tool_use"):
                out.append(f"[tool {b.get('name')}: {json.dumps(b.get('input'))[:300]}]")
            elif t == "tool_result":
                cc = b.get("content")
                s = cc if isinstance(cc, str) else " ".join(x.get("text", "") for x in cc or [] if isinstance(x, dict))
                out.append(f"[result: {s[:400]}]")
    text = "\n".join(out)
    return text[-limit:]


THINKING = ("thinking", "redacted_thinking")


def _is_real_user(m: dict) -> bool:
    c = m.get("content")
    if m.get("role") != "user":
        return False
    if isinstance(c, str):
        return True
    return any(b.get("type") != "tool_result" for b in c)


def strip_thinking(h: list[dict], keep_current_turn: bool = True) -> None:
    """Thinking blocks carry a signature bound to the exact request they came from. Once earlier history changes
    (compaction, a model switch, an archived/retried message) the API rejects them. They are only needed inside
    the current tool loop, so drop them from every earlier turn (or from all turns when keep_current_turn=False)."""
    start = len(h)
    if keep_current_turn:
        for i in range(len(h) - 1, -1, -1):
            if _is_real_user(h[i]):
                start = i
                break
    for i, m in enumerate(h):
        if i >= start or m.get("role") != "assistant" or not isinstance(m.get("content"), list):
            continue
        kept = [b for b in m["content"] if b.get("type") not in THINKING]
        m["content"] = kept or [{"type": "text", "text": "(no reply)"}]


def prepare_for_api(history: list[dict], keep_thinking: bool = True) -> list[dict]:
    """Drop bulky images from older turns so screenshots don't pile up in context, and stale thinking blocks."""
    h = copy.deepcopy(history)
    strip_thinking(h, keep_current_turn=keep_thinking)
    user_turns = [i for i, m in enumerate(h) if m["role"] == "user"]
    keep_from = user_turns[-IMAGE_KEEP_TURNS * 3] if len(user_turns) > IMAGE_KEEP_TURNS * 3 else 0
    for i, m in enumerate(h[:keep_from]):
        if not isinstance(m["content"], list):
            continue
        for b in m["content"]:
            if b.get("type") == "tool_result" and isinstance(b.get("content"), list):
                b["content"] = [x if x.get("type") != "image" else {"type": "text", "text": "[image omitted]"}
                                for x in b["content"]]
            # images the user attached are kept only as a note after a while
        m["content"] = [b if b.get("type") != "image" else {"type": "text", "text": "[image omitted]"}
                        for b in m["content"]]
    return h
