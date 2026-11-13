"""Saved addresses: each person's own address book of named spots ("Mom's", "the shop", "Ana's school").

Different from named places (Settings → Presence), which are the owner's arrive/leave alerts with a radius; and from
contacts, which can carry an address too. Routes understand all three: a saved address, a contact's address
("Mom's", "John's house") or a place.
"""
from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

MAX = 200


def norm(name: str) -> str:
    """'my Mom's house' → 'mom'  ·  'The Shop' → 'shop'  (how names are matched)."""
    n = (name or "").strip().lower()
    n = re.sub(r"^(my|our|the|to)\s+", "", n)
    n = re.sub(r"['’]s?\b", "", n)
    n = re.sub(r"\s+(house|home|place|address|apartment|apt)$", "", n)
    return re.sub(r"[^\w ]+", "", n).strip()


class Addresses:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    def _key(self, pid: int) -> str:
        return f"addresses:{pid}"

    def list(self, pid: int | None) -> list[dict]:
        if pid is None:
            return []
        return list(self.edwin.db.kv_get(self._key(pid), []) or [])

    def find(self, pid: int | None, name: str) -> dict | None:
        n = norm(name)
        if not n:
            return None
        rows = self.list(pid)
        return next((r for r in rows if norm(r["name"]) == n), None) or \
            next((r for r in rows if any(norm(a) == n for a in r.get("aliases", []))), None)

    def save(self, pid: int, name: str, address: str, *, lat: float | None = None, lon: float | None = None,
             note: str = "") -> dict:
        name, address = (name or "").strip()[:60], (address or "").strip()[:300]
        if not name or not (address or lat is not None):
            raise ValueError("Give the address a name and an address.")
        rows = [r for r in self.list(pid) if norm(r["name"]) != norm(name)]
        if len(rows) >= MAX:
            raise ValueError(f"That's the limit of {MAX} saved addresses; remove some first.")
        row = {"name": name, "address": address or f"{lat:.6f}, {lon:.6f}", "note": (note or "").strip()[:200],
               "saved": time.time()}
        if lat is not None and lon is not None:
            row["lat"], row["lon"] = round(float(lat), 6), round(float(lon), 6)
        rows.append(row)
        rows.sort(key=lambda r: r["name"].lower())
        self.edwin.db.kv_set(self._key(pid), rows)
        return row

    def remove(self, pid: int, name: str) -> bool:
        rows = self.list(pid)
        keep = [r for r in rows if norm(r["name"]) != norm(name)]
        self.edwin.db.kv_set(self._key(pid), keep)
        return len(keep) != len(rows)

    def contact_address(self, pid: int | None, name: str) -> tuple[str, str] | None:
        """A contact's address by name, nickname or relation ('Mom's' → mom's contact). → (label, address)."""
        if pid is None:
            return None
        n = norm(name)
        if not n:
            return None
        try:
            rows = self.edwin.contacts.list(pid, n)
        except Exception:
            return None
        for c in rows:
            if (c.get("address") or "").strip() and n in (norm(c["name"]), norm(c.get("nickname", "")),
                                                          norm(c.get("relation", "")), norm(c["name"].split()[0])):
                return c["name"], c["address"].strip()
        return None
