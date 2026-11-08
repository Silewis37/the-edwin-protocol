"""People: owner / members / guests, with voiceprints for speaker recognition."""
from __future__ import annotations

import time
from typing import TYPE_CHECKING

import numpy as np

from .tools.base import Person
from .voice.speaker import MAX_SAMPLES, SpeakerEngine, pack, unpack_samples

if TYPE_CHECKING:
    from .app import Edwin

ROLES = ("owner", "member", "guest")


class People:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.db = edwin.db
        self.engine = SpeakerEngine(edwin.settings.data_path / "models")
        if edwin.settings.voice_isolation:
            from .voice.worker import IsolatedSpeaker
            self.embedder = IsolatedSpeaker(self.engine, edwin.settings)
        else:
            self.embedder = self.engine

    # ── CRUD ────────────────────────────────────────────────────────
    def count(self) -> int:
        r = self.db.one("SELECT COUNT(*) n FROM people")
        return r["n"] if r else 0

    def _ensure_name_col(self) -> None:
        if getattr(self, "_name_col", False):
            return
        cols = {r["name"] for r in self.db.query("PRAGMA table_info(people)")}
        if "assistant_name" not in cols:
            self.db.execute("ALTER TABLE people ADD COLUMN assistant_name TEXT DEFAULT ''")
        self._name_col = True

    def set_assistant_name(self, name_or_id, assistant_name: str) -> None:
        """What this person calls the assistant ("" = the usual name)."""
        self._ensure_name_col()
        row = self.get(name_or_id)
        if row:
            self.db.execute("UPDATE people SET assistant_name=? WHERE id=?", ((assistant_name or "").strip()[:40], row["id"]))

    def assistant_names(self) -> dict[int, str]:
        self._ensure_name_col()
        return {r["id"]: r["assistant_name"] for r in
                self.db.query("SELECT id, assistant_name FROM people WHERE assistant_name != ''")}

    def list(self) -> list[dict]:
        self._ensure_name_col()
        rows = self.db.query("SELECT id,name,role,honorific,notes,sample_count,last_seen,created,assistant_name FROM people ORDER BY "
                             "CASE role WHEN 'owner' THEN 0 WHEN 'member' THEN 1 ELSE 2 END, name")
        return rows

    def get(self, name_or_id) -> dict | None:
        if isinstance(name_or_id, int) or (isinstance(name_or_id, str) and name_or_id.isdigit()):
            return self.db.one("SELECT * FROM people WHERE id=?", (int(name_or_id),))
        return self.db.one("SELECT * FROM people WHERE lower(name)=lower(?)", (name_or_id,))

    def upsert(self, name: str, role: str = "member", honorific: str = "", notes: str = "") -> dict:
        name = name.strip()
        if role not in ROLES:
            role = "member"
        now = time.time()
        existing = self.get(name)
        if existing:
            self.db.execute("UPDATE people SET role=?, honorific=COALESCE(NULLIF(?,''),honorific), "
                            "notes=COALESCE(NULLIF(?,''),notes), updated=? WHERE id=?",
                            (role, honorific, notes, now, existing["id"]))
        else:
            self.db.insert("INSERT INTO people(name,role,honorific,notes,created,updated) VALUES(?,?,?,?,?,?)",
                           (name, role, honorific, notes, now, now))
        if role == "owner":  # exactly one owner
            self.db.execute("UPDATE people SET role='member' WHERE role='owner' AND lower(name)!=lower(?)", (name,))
        self.edwin.hub.broadcast_nowait({"type": "people"})
        return self.get(name)

    def delete(self, name: str) -> bool:
        p = self.get(name)
        if not p:
            return False
        self.db.execute("DELETE FROM people WHERE id=?", (p["id"],))
        self.db.execute("DELETE FROM memories WHERE person_id=?", (p["id"],))
        self.edwin.hub.broadcast_nowait({"type": "people"})
        return True

    def reset_voice(self, name: str) -> None:
        p = self.get(name)
        if p:
            self.db.execute("UPDATE people SET embedding=NULL, samples=NULL, sample_count=0 WHERE id=?", (p["id"],))

    # ── Person objects for the agent ────────────────────────────────
    def owner(self) -> Person:
        r = self.db.one("SELECT * FROM people WHERE role='owner' LIMIT 1")
        if r:
            return Person(r["id"], r["name"], "owner", r["honorific"])
        s = self.edwin.settings
        return Person(None, s.owner_name or "Owner", "owner", s.honorific)

    def as_person(self, row: dict | None, confidence: float = 0.0) -> Person:
        if not row:
            return Person(None, "Guest", "guest")
        return Person(row["id"], row["name"], row["role"], row.get("honorific") or "", confidence)

    def resolve_typed(self, name: str | None) -> Person:
        """Text typed into an authenticated client: the chosen profile, else the owner."""
        if name:
            r = self.get(name)
            if r:
                return self.as_person(r)
        return self.owner()

    # ── Voice enrollment / recognition ─────────────────────────────
    def voice_enrolled(self) -> list[dict]:
        return self.db.query("SELECT id,name,role,honorific,embedding,samples FROM people WHERE embedding IS NOT NULL")

    def enroll_sample(self, name: str, audio: np.ndarray) -> dict:
        p = self.get(name)
        if not p:
            raise ValueError(f"No person named {name}. Add them first.")
        emb = self.embedder.embed(audio)
        if emb is None:
            return {"ok": False, "error": "That clip was too short or too quiet — try again a little louder."}
        dim = emb.shape[0]
        samples = unpack_samples(p["samples"], dim) if p["embedding"] and len(p["embedding"]) == dim * 4 else []
        # Consistency check against the existing profile (catches the wrong person recording)
        consistency = None
        if samples:
            prof = SpeakerEngine.build_profile(samples)
            consistency = float(prof @ emb)
        samples.append(emb)
        samples = samples[-MAX_SAMPLES:]
        prof = SpeakerEngine.build_profile(samples)
        self.db.execute("UPDATE people SET embedding=?, samples=?, sample_count=?, updated=? WHERE id=?",
                        (pack(prof), pack(np.stack(samples)), len(samples), time.time(), p["id"]))
        # How distinct is this voice from everyone else's?
        others = [o for o in self.voice_enrolled() if o["id"] != p["id"]]
        closest = 0.0
        for o in others:
            op = np.frombuffer(o["embedding"], dtype=np.float32)
            if op.shape == prof.shape:
                closest = max(closest, float(op @ prof))
        return {"ok": True, "samples": len(samples), "consistency": consistency,
                "closest_other": round(closest, 3), "backend": self.engine.backend}

    def voice_score(self, person_id: int, audio: np.ndarray) -> float | None:
        """How closely this clip matches one person's voiceprint (cosine, -1..1). None if it can't be measured
        (clip too short, nobody enrolled, voice recognition unavailable). Never adapts the profile."""
        row = self.db.one("SELECT embedding FROM people WHERE id=?", (person_id,))
        if not row or not row["embedding"]:
            return None
        emb = self.embedder.embed(audio)
        if emb is None:
            return None
        prof = np.frombuffer(row["embedding"], dtype=np.float32)
        if prof.shape != emb.shape:
            return None
        return float(prof @ emb)

    def identify(self, audio: np.ndarray, fallback: Person | None = None) -> tuple[Person, dict]:
        """fallback: the recently identified speaker on this device, used for very short clips ("yes")."""
        s = self.edwin.settings
        enrolled = self.voice_enrolled()
        if not s.speaker_id or not enrolled:
            # Nobody enrolled yet: single-user mode, the voice is the owner's.
            return self.owner(), {"mode": "single-user"}
        emb = self.embedder.embed(audio)
        if emb is None and self.engine.backend == "disabled":
            return (fallback or self.owner()), {"mode": "voice recognition unavailable"}
        if emb is None:
            return (fallback or Person(None, "Guest", "guest")), {"mode": "too-short", "sticky": bool(fallback)}
        m = self.engine.identify(emb, enrolled, s.speaker_threshold)
        info = {"mode": self.engine.backend, "score": round(m.score, 3), "runner_up": round(m.runner_up, 3),
                "scores": m.scores, "accepted": m.accepted}
        if not m.accepted:
            return Person(None, "Guest", "guest", confidence=m.score), info
        row = next(p for p in enrolled if p["id"] == m.person_id)
        self.db.execute("UPDATE people SET last_seen=? WHERE id=?", (time.time(), row["id"]))
        # Gentle adaptation from very confident matches keeps voiceprints fresh.
        if s.speaker_adapt and m.score >= s.speaker_threshold + 0.15:
            prof = np.frombuffer(row["embedding"], dtype=np.float32)
            new = 0.97 * prof + 0.03 * emb
            new /= np.linalg.norm(new)
            self.db.execute("UPDATE people SET embedding=? WHERE id=?", (pack(new), row["id"]))
        return Person(row["id"], row["name"], row["role"], row.get("honorific") or "", m.score), info
