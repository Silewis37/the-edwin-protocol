"""SQLite storage — one file, zero setup, survives restarts ("systems back online")."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS people(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, role TEXT NOT NULL DEFAULT 'member',
  honorific TEXT DEFAULT '', notes TEXT DEFAULT '',
  embedding BLOB, samples BLOB, sample_count INTEGER DEFAULT 0,
  last_seen REAL, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY, person_id INTEGER, content TEXT NOT NULL, tags TEXT DEFAULT '',
  created REAL);
CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, title TEXT DEFAULT '', summary TEXT DEFAULT '', created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
  speaker TEXT DEFAULT '', archived INTEGER DEFAULT 0, created REAL);
CREATE INDEX IF NOT EXISTS ix_msg_session ON messages(session_id, archived, id);
CREATE TABLE IF NOT EXISTS metrics(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, value REAL NOT NULL, unit TEXT DEFAULT '',
  note TEXT DEFAULT '', source TEXT DEFAULT 'manual', ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_metric ON metrics(name, ts);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, spec TEXT NOT NULL,
  next_run REAL, interval_s REAL, enabled INTEGER DEFAULT 1, last_run REAL, last_result TEXT,
  created_by TEXT DEFAULT '', created REAL);
CREATE TABLE IF NOT EXISTS protocols(
  name TEXT PRIMARY KEY, description TEXT DEFAULT '', steps TEXT NOT NULL, builtin INTEGER DEFAULT 0,
  created REAL);
CREATE TABLE IF NOT EXISTS activity(
  id INTEGER PRIMARY KEY, ts REAL, kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY, ts REAL, model TEXT, input INTEGER, output INTEGER,
  cache_read INTEGER, cache_write INTEGER, web_searches INTEGER, cost REAL);
CREATE TABLE IF NOT EXISTS devices(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, owner TEXT DEFAULT '', kind TEXT DEFAULT 'phone',
  lan_host TEXT DEFAULT '', ble_id TEXT DEFAULT '', ble_name TEXT DEFAULT '',
  ble_tx_power REAL DEFAULT -59, ble_n REAL DEFAULT 2.2, webhook_key TEXT,
  zones TEXT DEFAULT '[]', state TEXT DEFAULT '{}', updated REAL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""


class DB:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # ── primitives ──────────────────────────────────────────────────
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def insert(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            return self.conn.execute(sql, tuple(params)).lastrowid

    # ── key/value ───────────────────────────────────────────────────
    SEALED_PREFIXES = ("oauth:", "phone_secret")   # sign-in tokens and webhook secrets: encrypted at rest
    seal_secrets = True                            # follows Settings → Security → encrypt secrets

    def kv_get(self, k: str, default: Any = None) -> Any:
        r = self.one("SELECT v FROM kv WHERE k=?", (k,))
        if not r:
            return default
        v = json.loads(r["v"])
        if k.startswith(self.SEALED_PREFIXES) and isinstance(v, str) and v.startswith("enc1"):
            from . import secretbox
            try:
                out = secretbox.unseal(v)
                return default if out is None else out
            except Exception:
                return default
        return v

    def kv_set(self, k: str, v: Any) -> None:
        if k.startswith(self.SEALED_PREFIXES) and self.seal_secrets:
            from . import secretbox
            try:
                if secretbox.available():
                    v = secretbox.seal(v)
            except Exception:
                pass
        self.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                     (k, json.dumps(v)))

    def reseal_kv(self) -> int:
        """Re-save every protected kv entry so it matches seal_secrets. Returns how many were rewritten."""
        n = 0
        for r in self.query("SELECT k FROM kv"):
            if r["k"].startswith(self.SEALED_PREFIXES):
                self.kv_set(r["k"], self.kv_get(r["k"]))
                n += 1
        return n

    def kv_sealed_report(self) -> dict:
        rows = [r for r in self.query("SELECT k, v FROM kv") if r["k"].startswith(self.SEALED_PREFIXES)]
        enc = sum(1 for r in rows if r["v"].startswith('"enc1'))
        return {"total": len(rows), "encrypted": enc, "plain": len(rows) - enc}

    # ── activity log ────────────────────────────────────────────────
    def log(self, kind: str, data: Any) -> None:
        self.execute("INSERT INTO activity(ts,kind,data) VALUES(?,?,?)",
                     (time.time(), kind, json.dumps(data, default=str)[:20000]))
        # keep the table bounded
        if int(time.time()) % 50 == 0:
            self.execute("DELETE FROM activity WHERE id < (SELECT MAX(id) - 5000 FROM activity)")
