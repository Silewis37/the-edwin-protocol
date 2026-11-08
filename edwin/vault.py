"""Password vault: per-person, encrypted, unlocked only after Windows Hello, a webcam face check, or a vault PIN.

- Each entry (site, address, username, password, notes) is encrypted with AES-256-GCM. The vault key lives in
  data/vault.key; on Windows it's additionally sealed with DPAPI (only your Windows account on this PC can open it).
- The AI model never sees a password: tools only say "typed your Netflix login". Passwords are revealed only in
  Settings → Passwords after verification, and are typed straight into the window you're using.
- Unlocking lasts a few minutes (vault_unlock_minutes) per person, then the vault locks again.
"""
from __future__ import annotations

import asyncio
import base64
import csv
import io
import json
import logging
import os
import re
import secrets
import string
import time
import uuid
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.vault")

SCHEMA = """
CREATE TABLE IF NOT EXISTS vault(
  id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL, site TEXT NOT NULL, url TEXT DEFAULT '', username TEXT DEFAULT '',
  secret BLOB NOT NULL, created REAL, updated REAL, last_used REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_vault_person ON vault(person_id, site);
"""
METHODS = {"auto": "Best available", "hello": "Windows Hello", "face": "Webcam face check", "pin": "Vault PIN"}


class Locked(Exception):
    pass


# ── key protection ─────────────────────────────────────────────────
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = BLOB(len(data), buf), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out)):   # 0x1 = UI forbidden
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


class Vault:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        edwin.db.conn.executescript(SCHEMA)
        self._key: bytes | None = None
        self._unlocked: dict[int, float] = {}
        self._pending: dict[str, asyncio.Future] = {}

    @property
    def s(self):
        return self.edwin.settings

    # ── encryption ──
    def key(self) -> bytes:
        if self._key:
            return self._key
        p = self.s.data_path / "vault.key"
        if p.exists():
            raw = p.read_bytes()
            if raw.startswith(b"DPAPI:"):
                raw = _dpapi(base64.b64decode(raw[6:]), protect=False)
            self._key = base64.b64decode(raw) if len(raw) != 32 else raw
        else:
            k = secrets.token_bytes(32)
            if os.name == "nt":
                try:
                    p.write_bytes(b"DPAPI:" + base64.b64encode(_dpapi(k, protect=True)))
                except OSError:
                    p.write_bytes(base64.b64encode(k))
            else:
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(base64.b64encode(k))
            self._key = k
        return self._key

    def _enc(self, obj: dict, aad: bytes) -> bytes:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        n = secrets.token_bytes(12)
        return n + AESGCM(self.key()).encrypt(n, json.dumps(obj).encode(), aad)

    def _dec(self, blob: bytes, aad: bytes) -> dict:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return json.loads(AESGCM(self.key()).decrypt(blob[:12], blob[12:], aad))

    @staticmethod
    def _aad(person_id: int) -> bytes:
        return f"edwin-vault:{person_id}".encode()   # an entry can't be moved to another person's vault

    # ── entries ──
    def list(self, person_id: int, query: str = "") -> list[dict]:
        rows = self.edwin.db.query("SELECT id, site, url, username, created, updated, last_used FROM vault "
                                   "WHERE person_id=? ORDER BY site COLLATE NOCASE", (person_id,))
        if query:
            q = _norm(query)
            rows = [r for r in rows if q in _norm(r["site"]) or q in _norm(r["url"]) or q in _norm(r["username"])
                    or _norm(r["site"]) in q]
        return rows

    def find(self, person_id: int, site: str) -> list[dict]:
        rows = self.list(person_id)
        q = _norm(site)
        exact = [r for r in rows if _norm(r["site"]) == q or _host(r["url"]) == _host(site)]
        return exact or [r for r in rows if q and (q in _norm(r["site"]) or q in _norm(r["url"]) or _norm(r["site"]) in q)]

    def save(self, person_id: int, site: str, username: str = "", password: str | None = None, url: str = "",
             notes: str | None = None, entry_id: int | None = None) -> int:
        now = time.time()
        if entry_id:
            cur = self.reveal(person_id, entry_id, _internal=True)
            secret = {"password": cur["password"] if password is None else password,
                      "notes": cur["notes"] if notes is None else notes}
            self.edwin.db.execute("UPDATE vault SET site=?, url=?, username=?, secret=?, updated=? WHERE id=? AND "
                                  "person_id=?", (site, url, username, self._enc(secret, self._aad(person_id)), now,
                                                  entry_id, person_id))
            return entry_id
        return self.edwin.db.insert(
            "INSERT INTO vault(person_id, site, url, username, secret, created, updated) VALUES(?,?,?,?,?,?,?)",
            (person_id, site.strip(), url.strip(), username.strip(),
             self._enc({"password": password or "", "notes": notes or ""}, self._aad(person_id)), now, now))

    def delete(self, person_id: int, entry_id: int) -> None:
        self.edwin.db.execute("DELETE FROM vault WHERE id=? AND person_id=?", (entry_id, person_id))

    def reveal(self, person_id: int, entry_id: int, _internal: bool = False) -> dict:
        if not _internal:
            self.require(person_id)
        r = self.edwin.db.one("SELECT * FROM vault WHERE id=? AND person_id=?", (entry_id, person_id))
        if not r:
            raise KeyError("No such entry.")
        sec = self._dec(r["secret"], self._aad(person_id))
        return {"id": r["id"], "site": r["site"], "url": r["url"], "username": r["username"], **sec}

    def import_csv(self, person_id: int, text: str) -> int:
        """Chrome / Edge / Firefox / Bitwarden / 1Password CSV exports (name,url,username,password[,note])."""
        n = 0
        rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
        for row in rd:
            r = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            pw = r.get("password") or r.get("login_password") or ""
            url = r.get("url") or r.get("login_uri") or r.get("website") or ""
            user = r.get("username") or r.get("login_username") or r.get("email") or ""
            site = r.get("name") or r.get("title") or _host(url) or "Untitled"
            if not pw:
                continue
            self.save(person_id, site, user, pw, url, r.get("note") or r.get("notes") or "")
            n += 1
        return n

    @staticmethod
    def generate(length: int = 20) -> str:
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+?"
        while True:
            pw = "".join(secrets.choice(alphabet) for _ in range(max(12, min(64, length))))
            if (any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw)
                    and any(not c.isalnum() for c in pw)):
                return pw

    # ── locking ──
    def is_unlocked(self, person_id: int) -> bool:
        return self._unlocked.get(person_id, 0) > time.time()

    def require(self, person_id: int) -> None:
        if not self.is_unlocked(person_id):
            raise Locked("The vault is locked.")

    def unlock(self, person_id: int, how: str) -> None:
        self._unlocked[person_id] = time.time() + 60 * float(self.s.vault_unlock_minutes or 5)
        self.edwin.db.log("vault", {"person": person_id, "unlocked_by": how})
        log.info("vault unlocked for person %s by %s", person_id, how)

    def lock(self, person_id: int | None = None) -> None:
        if person_id is None:
            self._unlocked.clear()
        else:
            self._unlocked.pop(person_id, None)

    # ── vault PIN (fallback) ──
    def set_pin(self, person_id: int, pin: str) -> None:
        from .access import hash_pin
        d = re.sub(r"\D", "", pin)
        if not 4 <= len(d) <= 12:
            raise ValueError("A vault PIN must be 4 to 12 digits.")
        pins = self.edwin.db.kv_get("vault_pins", {}) or {}
        pins[str(person_id)] = hash_pin(d)
        self.edwin.db.kv_set("vault_pins", pins)

    def has_pin(self, person_id: int) -> bool:
        return bool((self.edwin.db.kv_get("vault_pins", {}) or {}).get(str(person_id)))

    def check_pin(self, person_id: int, pin: str) -> bool:
        from .access import pin_ok
        h = (self.edwin.db.kv_get("vault_pins", {}) or {}).get(str(person_id), "")
        ok = pin_ok(re.sub(r"\D", "", pin or ""), h)
        if not ok:
            self.edwin.db.log("vault", {"person": person_id, "failed": "pin"})
        return ok

    # ── which method a computer uses ──
    def method_for(self, computer: str, person_id: int) -> str:
        m = (self.s.vault_methods or {}).get(computer, "auto")
        if m != "auto":
            return m
        caps = (self.edwin.db.kv_get("auth_caps", {}) or {}).get(computer, {})
        owner = self.edwin.people.owner().id
        if caps.get("hello") and person_id == owner:       # Windows Hello verifies the PC's Windows user (you)
            return "hello"
        if self.edwin.faceid.enrolled(person_id):
            return "face"
        return "pin"

    # ── verification round-trips with the HUD (face / PIN) ──
    def new_challenge(self) -> tuple[str, asyncio.Future]:
        rid = uuid.uuid4().hex[:12]
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        return rid, fut

    def answer(self, rid: str, result: dict) -> bool:
        fut = self._pending.pop(rid, None)
        if fut and not fut.done():
            fut.set_result(result)
            return True
        return False

    async def verify(self, person_id: int, computer: str, reason: str, *, session_id: str = "",
                     client_id: str | None = None, timeout: float = 90) -> tuple[bool, str]:
        """Ask the person to prove it's them, using the method set for that computer. Unlocks on success."""
        if self.is_unlocked(person_id):
            return True, "already unlocked"
        method = self.method_for(computer, person_id)
        person = self.edwin.people.get(person_id)
        if method == "hello":
            r = await self.edwin.nodes.command(computer, "auth.hello", {"message": reason}, timeout=timeout)
            if r.get("ok"):
                self.unlock(person_id, f"Windows Hello on {computer}")
                return True, "Windows Hello"
            if r.get("unavailable") and (self.edwin.faceid.enrolled(person_id) or self.has_pin(person_id)):
                method = "face" if self.edwin.faceid.enrolled(person_id) else "pin"
            else:
                return False, r.get("error") or "Windows Hello didn't confirm it."
        if method == "pin" and not self.has_pin(person_id):
            return False, ("No way to verify yet: set a vault PIN or enroll face photos in Settings → Passwords.")
        rid, fut = self.new_challenge()
        await self.edwin.hub.emit({"type": "vault_verify", "id": rid, "method": method, "person": person["name"],
                                   "person_id": person_id, "reason": reason, "computer": computer},
                                  session_id=session_id or None, client_id=client_id)
        try:
            res = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            self._pending.pop(rid, None)
            return False, "No one confirmed in time."
        if res.get("cancel"):
            return False, "Cancelled."
        if res.get("pin") is not None:
            if self.check_pin(person_id, res["pin"]):
                self.unlock(person_id, "vault PIN")
                return True, "PIN"
            return False, "Wrong PIN."
        frames = res.get("frames") or []
        if method != "face" or not frames:
            return False, "Nothing to check."
        try:
            await self.edwin.faceid.ensure_models()
            out = await asyncio.to_thread(self.edwin.faceid.verify, person_id, frames)
        except Exception as ex:
            return False, f"Face check unavailable: {ex}"
        if out.get("ok"):
            self.unlock(person_id, f"face ({out.get('score')})")
            return True, "face"
        self.edwin.db.log("vault", {"person": person_id, "failed": "face", "score": out.get("score")})
        return False, out.get("reason") or "Face not recognised."


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _host(u: str) -> str:
    u = (u or "").strip().lower()
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    h = urlparse(u).hostname or ""
    return h[4:] if h.startswith("www.") else h
