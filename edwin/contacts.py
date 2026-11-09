"""Contacts — each person has their own list (the owner's, a partner's, an employee's…).

Edwin only uses the list of whoever he's talking to (recognised by voice, phone number/PIN, or the device's profile).
Unknown voices (guests) get no contact list at all.
"""
from __future__ import annotations

import json
import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts(
  id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL, name TEXT NOT NULL, nickname TEXT DEFAULT '',
  relation TEXT DEFAULT '', phones TEXT DEFAULT '[]', emails TEXT DEFAULT '[]', address TEXT DEFAULT '',
  company TEXT DEFAULT '', birthday TEXT DEFAULT '', notes TEXT DEFAULT '', favorite INTEGER DEFAULT 0,
  created REAL, updated REAL);
CREATE INDEX IF NOT EXISTS ix_contacts_person ON contacts(person_id, name);
"""
FIELDS = ("name", "nickname", "relation", "phones", "emails", "address", "company", "birthday", "notes", "favorite")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


def _list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = re.split(r"[,;\n]+", v)
    return [str(x).strip() for x in v if str(x).strip()]


class Contacts:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        edwin.db.conn.executescript(SCHEMA)

    @property
    def db(self):
        return self.edwin.db

    def owner_of(self, person) -> int | None:
        """The person whose list to use, or None (guests and unknown voices have no contacts)."""
        if person is None or getattr(person, "role", "guest") == "guest" or getattr(person, "id", None) is None:
            return None
        return person.id

    def _row(self, r: dict) -> dict:
        r = dict(r)
        r["phones"], r["emails"] = json.loads(r["phones"] or "[]"), json.loads(r["emails"] or "[]")
        r["favorite"] = bool(r["favorite"])
        return r

    def list(self, person_id: int, query: str = "") -> list[dict]:
        rows = [self._row(r) for r in self.db.query(
            "SELECT * FROM contacts WHERE person_id=? ORDER BY favorite DESC, name COLLATE NOCASE", (person_id,))]
        if not query.strip():
            return rows
        q = _norm(query)
        digits = re.sub(r"\D", "", query)

        def score(c):
            hay = " ".join([c["name"], c["nickname"], c["relation"], c["company"], " ".join(c["emails"])])
            h = _norm(hay)
            if q and (q == _norm(c["name"]) or q == _norm(c["nickname"]) or q == _norm(c["relation"])):
                return 3
            if q and all(w in h for w in q.split()):
                return 2
            if len(digits) >= 4 and any(digits in re.sub(r"\D", "", p) for p in c["phones"]):
                return 2
            if q and any(w and w in h for w in q.split()):
                return 1
            return 0
        scored = sorted(((score(c), c) for c in rows), key=lambda x: -x[0])
        return [c for s, c in scored if s > 0]

    def find_number(self, number: str, person_id: int | None = None) -> dict | None:
        """The contact with this phone number (the owner's list unless a person is given)."""
        from .phone import normalize_number
        want = normalize_number(number)
        if not want:
            return None
        pid = person_id if person_id is not None else self.edwin.people.owner().id
        for r in self.db.query("SELECT * FROM contacts WHERE person_id=? AND phones LIKE ?",
                               (pid, f"%{want[-4:]}%")):
            c = self._row(r)
            if any(normalize_number(p) == want for p in c["phones"]):
                return c
        return None

    def get(self, person_id: int, cid: int) -> dict | None:
        r = self.db.one("SELECT * FROM contacts WHERE id=? AND person_id=?", (cid, person_id))
        return self._row(r) if r else None

    def save(self, person_id: int, data: dict, cid: int | None = None) -> dict:
        now = time.time()
        vals = {}
        for k in FIELDS:
            if k not in data or data[k] is None:
                continue
            v = data[k]
            if k in ("phones", "emails"):
                v = json.dumps(_list(v))
            elif k == "favorite":
                v = 1 if v else 0
            else:
                v = str(v).strip()
            vals[k] = v
        if cid is None:
            if not vals.get("name"):
                raise ValueError("A contact needs a name.")
            cols = ["person_id", *vals, "created", "updated"]
            cid = self.db.insert(f"INSERT INTO contacts({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                 (person_id, *vals.values(), now, now))
        else:
            if not self.get(person_id, cid):
                raise ValueError("No such contact.")
            if vals:
                sets = ", ".join(f"{k}=?" for k in vals)
                self.db.execute(f"UPDATE contacts SET {sets}, updated=? WHERE id=? AND person_id=?",
                                (*vals.values(), now, cid, person_id))
        self.edwin.hub.broadcast_nowait({"type": "contacts"})
        return self.get(person_id, cid)

    def delete(self, person_id: int, cid: int) -> bool:
        cur = self.db.execute("DELETE FROM contacts WHERE id=? AND person_id=?", (cid, person_id))
        self.edwin.hub.broadcast_nowait({"type": "contacts"})
        return bool(getattr(cur, "rowcount", 1))

    def import_vcf(self, person_id: int, text: str) -> int:
        """Import a .vcf export (iPhone/Android/Google Contacts)."""
        n = 0
        for card in re.findall(r"BEGIN:VCARD(.*?)END:VCARD", text.replace("\r\n ", "").replace("\n ", ""), re.S | re.I):
            d: dict = {"phones": [], "emails": []}
            for line in card.splitlines():
                if ":" not in line:
                    continue
                key, val = line.split(":", 1)
                k = key.split(";")[0].upper()
                val = val.strip().replace("\\,", ",").replace("\\n", "\n")
                if k == "FN":
                    d["name"] = val
                elif k == "N" and not d.get("name"):
                    parts = val.split(";")
                    d["name"] = " ".join(p for p in (parts[1] if len(parts) > 1 else "", parts[0]) if p).strip()
                elif k == "TEL":
                    d["phones"].append(val)
                elif k == "EMAIL":
                    d["emails"].append(val)
                elif k == "ORG":
                    d["company"] = val.replace(";", " ").strip()
                elif k == "BDAY":
                    d["birthday"] = val
                elif k == "NOTE":
                    d["notes"] = val
                elif k == "NICKNAME":
                    d["nickname"] = val
                elif k == "ADR":
                    d["address"] = ", ".join(p for p in val.split(";") if p.strip())
            if d.get("name"):
                self.save(person_id, d)
                n += 1
        return n

    @staticmethod
    def brief(c: dict) -> str:
        bits = [c["name"]]
        if c.get("nickname"):
            bits.append(f"“{c['nickname']}”")
        if c.get("relation"):
            bits.append(f"({c['relation']})")
        if c["phones"]:
            bits.append("☎ " + ", ".join(c["phones"]))
        if c["emails"]:
            bits.append("✉ " + ", ".join(c["emails"]))
        for k in ("company", "address", "birthday", "notes"):
            if c.get(k):
                bits.append(f"{k}: {c[k]}")
        return f"[#{c['id']}] " + " · ".join(bits)
