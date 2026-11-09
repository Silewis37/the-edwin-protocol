"""Text messages on Edwin's phone number (Twilio or SignalWire), both ways.

Inbound: set your number's "A message comes in" webhook to the address in Settings → Integrations → Phone calls.
  - Your own phone (and numbers in People → Access) reach the full Edwin, with the same access rules as calls.
    If that person's calls need a PIN or voice check, the first text must include their PIN; the phone then stays
    verified for sms_unlock_minutes.
  - Anyone else can text a PIN to log in as that person. Otherwise Edwin passes the message on to you and (once a day
    per number) replies that he has.
  - Photos (MMS) are shown to Edwin with the text.
Outbound: the sms_send tool (always asks first unless it's to you), automations, and reminders.

US numbers: carriers require A2P 10DLC registration (Twilio console → Messaging → Regulatory compliance) before texts
to US phones are delivered. Edwin shows the provider's error if a text is refused.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from typing import TYPE_CHECKING

from .phone import normalize_number, blocked_reason

if TYPE_CHECKING:
    from .app import Edwin
    from .tools.base import Person

log = logging.getLogger("edwin.sms")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sms_log(
  id INTEGER PRIMARY KEY, ts REAL, direction TEXT, number TEXT, person TEXT DEFAULT '', body TEXT, status TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_sms_ts ON sms_log(ts);
"""
MAX_LEN = 1500


def plain(text: str) -> str:
    """Make a chat reply fit a text message: no markdown, nothing after '---', no giant blocks."""
    t = (text or "").split("\n---")[0]
    t = re.sub(r"```.*?```", "", t, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", t)
    t = re.sub(r"(\*\*|__|`|^#+\s*)", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*]\s+", "• ", t, flags=re.M)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if len(t) > MAX_LEN:
        t = t[:MAX_LEN - 1].rsplit(" ", 1)[0] + "…"
    return t


class SMS:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        edwin.db.conn.executescript(SCHEMA)
        self.sent: list[float] = []
        self.replies: dict[str, list[float]] = {}

    @property
    def s(self):
        return self.edwin.settings

    def log(self, direction: str, number: str, body: str, person: str = "", status: str = "") -> None:
        self.edwin.db.insert("INSERT INTO sms_log(ts,direction,number,person,body,status) VALUES(?,?,?,?,?,?)",
                             (time.time(), direction, number, person, body[:4000], status))

    def recent(self, limit: int = 30) -> list[dict]:
        return self.edwin.db.query("SELECT * FROM sms_log ORDER BY id DESC LIMIT ?", (limit,))

    # ── who is texting ──
    def _unlocked(self, number: str) -> dict | None:
        d = (self.edwin.db.kv_get("sms_unlock", {}) or {}).get(number)
        return d if d and d.get("until", 0) > time.time() else None

    def _unlock(self, number: str, kind: str, pid: int | None) -> None:
        cur = {k: v for k, v in (self.edwin.db.kv_get("sms_unlock", {}) or {}).items() if v.get("until", 0) > time.time()}
        cur[number] = {"kind": kind, "pid": pid, "until": time.time() + int(self.s.sms_unlock_minutes or 60) * 60}
        self.edwin.db.kv_set("sms_unlock", cur)

    def _pin_in(self, body: str) -> tuple[str, int | None, str] | None:
        """A PIN anywhere in the text → (kind, person id, text without the PIN)."""
        e, s = self.edwin, self.s
        for m in re.finditer(r"\b\d{4,10}\b", body):
            d = m.group(0)
            rest = (body[:m.start()] + body[m.end():]).strip(" ,.:-\n")
            if s.phone_pin and d == re.sub(r"\D", "", s.phone_pin):
                return "owner", None, rest
            hit = e.access.person_for_pin(d)
            if hit:
                return "person", hit["id"], rest
        return None

    def identify(self, number: str, body: str) -> tuple[str, int | None, bool, str]:
        """→ (kind owner|person|guest, person id, verified, body with any PIN removed)."""
        e, s = self.edwin, self.s
        unlocked = self._unlocked(number)
        if unlocked:
            return unlocked["kind"], unlocked["pid"], True, body
        kind, pid, verify = "guest", None, ""
        if number in e.phone.owner_numbers():
            kind = "owner"
            verify = s.owner_phone_verify or ("pin" if s.phone_pin else "caller_id")
            if not s.phone_pin:
                verify = "caller_id"
        else:
            hit = e.access.person_for_number(number)
            if hit and hit["profile"].get("phone_access", True):
                kind, pid = "person", hit["id"]
                verify = hit["profile"].get("verify") or "pin"
                if not hit["profile"].get("pin_hash"):
                    verify = "caller_id"
        if kind != "guest" and verify == "caller_id":
            return kind, pid, True, body
        pin = self._pin_in(body)
        if pin and (kind == "guest" or (pin[0] == kind and pin[1] == pid)):
            self._unlock(number, pin[0], pin[1])
            e.db.log("sms_login", {"number": number, "as": pin[0], "pid": pin[1]})
            return pin[0], pin[1], True, pin[2]
        return kind, pid, False, body

    def person_for(self, kind: str, pid: int | None) -> "Person":
        e = self.edwin
        if kind == "owner" or pid is None:
            return e.people.owner()
        row = e.people.get(pid)
        return e.people.as_person(row) if row else e.people.owner()

    # ── inbound ──
    async def incoming(self, frm: str, body: str, media: list[tuple[str, str]] | None = None) -> str:
        """Handle one inbound text. Returns what Edwin replied ('' if nothing)."""
        e, s = self.edwin, self.s
        num = normalize_number(frm) or frm
        body = (body or "").strip()
        if not s.sms_enabled or e.phone.is_blocked(num):
            return ""
        self.log("in", num, body + (f" [+{len(media)} photo(s)]" if media else ""))
        kind, pid, ok, text = self.identify(num, body)
        if kind == "guest" and not ok:
            return await self._message_for_owner(num, body, media)
        if not ok:
            reply = "Please reply with your PIN first (just the digits). You'll stay signed in for a while after that."
            return await self._reply(num, reply, "unverified")
        person = self.person_for(kind, pid)
        if not text and not media:
            return await self._reply(num, f"Thanks, {person.name.split()[0]}: you're verified. What can I do for you?",
                                     person.name)
        if not self._reply_ok(num):
            log.warning("sms: reply limit hit for %s", num)
            return ""
        images = await self._images(media or [])
        sid = "sms-" + re.sub(r"\D", "", num)
        try:
            out = await e.agent.respond(sid, text or "(They sent a photo.)", person, source="sms", images=images or None)
        except Exception as ex:
            log.exception("sms turn")
            out = f"Sorry, something went wrong on my side ({type(ex).__name__}). Please try again."
        return await self._reply(num, plain(out) or "Done.", person.name)

    async def _message_for_owner(self, num: str, body: str, media) -> str:
        e, s = self.edwin, self.s
        hit = e.contacts.find_number(num) if hasattr(e.contacts, "find_number") else None
        who = (hit or {}).get("name") or num
        await e.notify(f"Text from {who}", (body or "(photo)")[:500] + (f"  ·  {num}" if who != num else ""),
                       priority="high", speak=False)
        await e.inbox_add(f"Text from {who}", f"{body}\n(from {num})", "main")
        last = (e.db.kv_get("sms_auto_replied", {}) or {}).get(num, 0)
        if s.sms_auto_reply and time.time() - last > 86400:
            cur = e.db.kv_get("sms_auto_replied", {}) or {}
            cur[num] = time.time()
            e.db.kv_set("sms_auto_replied", cur)
            owner = e.people.owner().name.split()[0]
            return await self._reply(num, f"Hi, this is {s.assistant_name}, {owner}'s AI assistant. I've passed your "
                                          "message on.", "auto-reply")
        return ""

    def _reply_ok(self, num: str) -> bool:
        now = time.time()
        r = [t for t in self.replies.get(num, []) if now - t < 3600]
        self.replies[num] = r
        return len(r) < 20

    async def _reply(self, num: str, text: str, person: str) -> str:
        try:
            await self.send(num, text, by=person, reply=True)
        except Exception as ex:
            log.warning("sms reply failed: %s", ex)
            await self.edwin.notify("Text not sent", f"Couldn't reply to {num}: {ex}", priority="normal")
        self.replies.setdefault(num, []).append(time.time())
        return text

    async def _images(self, media: list[tuple[str, str]]) -> list[dict]:
        out = []
        for url, ctype in media[:3]:
            if not (ctype or "").startswith("image/"):
                continue
            try:
                r = await self.edwin.http.get(url, auth=(self.s.phone_account_sid, self.s.phone_auth_token), timeout=30)
                if r.status_code < 400 and len(r.content) < 4_500_000:
                    out.append({"type": "image", "source": {"type": "base64", "media_type": ctype.split(";")[0],
                                                            "data": base64.b64encode(r.content).decode()}})
            except Exception as ex:
                log.info("couldn't fetch MMS image: %s", ex)
        return out

    # ── outbound ──
    def resolve(self, to: str, person: "Person | None" = None) -> str:
        """'me', a person's name (their access-profile phone), a contact name, or a number → E.164."""
        e = self.edwin
        t = (to or "").strip()
        if t.lower() in ("me", "myself", "my phone", "owner"):
            if person is not None and person.role != "owner" and person.id is not None:
                phones = (e.access.profile(person.id) or {}).get("phones") or []
                if phones:
                    return phones[0]
            n = normalize_number(self.s.owner_phone)
            if not n:
                raise RuntimeError("Add your mobile number in Settings → Integrations → Phone calls (Your phone).")
            return n
        n = normalize_number(t)
        if n:
            return n
        row = e.people.get(t)
        if row:
            phones = (e.access.profile(row["id"]) or {}).get("phones") or []
            if phones:
                return phones[0]
        owner_id = e.contacts.owner_of(person) if person is not None else None
        for c in e.contacts.list(owner_id, t) if owner_id is not None else []:
            if c.get("phones"):
                return normalize_number(c["phones"][0]) or c["phones"][0]
        raise RuntimeError(f"I don't have a phone number for {to}.")

    async def send(self, to: str, body: str, *, by: str = "", reply: bool = False) -> str:
        e, s = self.edwin, self.s
        missing = e.phone.configured() if not (s.phone_account_sid and s.phone_auth_token and s.phone_number) else ""
        if missing:
            raise RuntimeError(missing)
        num = normalize_number(to)
        why = blocked_reason(num, bool(s.phone_allow_international))
        if why:
            raise RuntimeError(why)
        if e.lockdown_on and not reply and num not in e.phone.owner_numbers():
            raise RuntimeError("Lockdown is on (Settings → Security), so Edwin only texts you.")
        now = time.time()
        self.sent = [t for t in self.sent if now - t < 3600]
        if len(self.sent) >= int(s.sms_per_hour or 30):
            raise RuntimeError("Edwin has hit the hourly text limit (Settings → Integrations → Phone calls).")
        body = plain(body)
        try:
            sid = await e.phone.provider.send_sms(num, body)
        except Exception as ex:
            self.log("out", num, body, by, f"failed: {ex}"[:200])
            raise
        self.sent.append(now)
        self.log("out", num, body, by, "sent")
        e.db.log("sms", {"to": num, "by": by, "chars": len(body)})
        return sid

    def context_note(self, session_id: str) -> str:
        if not session_id.startswith("sms-"):
            return ""
        return ("# You are replying by TEXT MESSAGE (SMS). Plain text only: no markdown, tables, headings or emoji "
                "spam. Be brief — usually one to three sentences, never more than about 600 characters. If something "
                "needs a long answer, give the gist and offer to put the rest on the HUD or in an email.")
