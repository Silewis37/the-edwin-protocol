"""Missions: long jobs Edwin works on in the background, step by step ("research the best heat pumps for our house
and write me a shortlist", "go through this week's invoices and draft the follow-up emails").

Each mission runs in its own conversation (mission-<id>), one step at a time. After every step the agent says whether
it's done, needs to keep going, or needs an answer from you. You can watch the step log on the HUD's Missions board,
pause / resume / stop it, steer it with new instructions mid-way, answer its questions, or open its conversation and
take over. Anything risky still asks for approval, on every open HUD. Missions never run forever: each has a step
limit (Resume adds more steps)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin
    from .people import Person

log = logging.getLogger("edwin.missions")

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions(
  id INTEGER PRIMARY KEY, person_id INTEGER, title TEXT NOT NULL, goal TEXT NOT NULL, agent TEXT DEFAULT '',
  status TEXT DEFAULT 'queued', step INTEGER DEFAULT 0, max_steps INTEGER DEFAULT 12, created REAL, updated REAL,
  log TEXT DEFAULT '[]', steer TEXT DEFAULT '[]', question TEXT DEFAULT '', result TEXT DEFAULT '', error TEXT DEFAULT '');
"""
# queued → running ⇄ paused / waiting (needs your answer) → done | stopped | failed
ACTIVE = ("queued", "running")
OPEN = ("queued", "running", "paused", "waiting")
MAX_RUNNING = 2
STATUS_RE = re.compile(r"^\s*STATUS:\s*(CONTINUE|DONE|NEED_INPUT)\s*:?\s*(.*)$", re.I | re.M)


class Missions:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        edwin.db.conn.executescript(SCHEMA)
        self._tasks: dict[int, asyncio.Task] = {}
        self._wake = asyncio.Event()
        self._loop_task: asyncio.Task | None = None
        # a restart interrupts running missions: they wait for you to resume them
        for r in edwin.db.query("SELECT id FROM missions WHERE status IN ('queued','running')"):
            self._set(r["id"], status="paused", error="Edwin restarted — press Resume to carry on.")

    # ── storage ──
    def _row(self, r: dict | None) -> dict | None:
        if not r:
            return None
        r = dict(r)
        r["log"] = json.loads(r.get("log") or "[]")
        r["steer"] = json.loads(r.get("steer") or "[]")
        r["session_id"] = f"mission-{r['id']}"
        return r

    def get(self, mid: int) -> dict | None:
        return self._row(self.edwin.db.one("SELECT * FROM missions WHERE id=?", (int(mid),)))

    def list(self, person_id: int | None = None, everyone: bool = False, limit: int = 30) -> list[dict]:
        if everyone:
            rows = self.edwin.db.query("SELECT * FROM missions ORDER BY (status IN ('done','stopped','failed')), "
                                       "updated DESC LIMIT ?", (limit,))
        else:
            rows = self.edwin.db.query("SELECT * FROM missions WHERE person_id=? ORDER BY "
                                       "(status IN ('done','stopped','failed')), updated DESC LIMIT ?",
                                       (person_id, limit))
        return [self._row(r) for r in rows]

    def _set(self, mid: int, **fields) -> None:
        fields["updated"] = time.time()
        for k in ("log", "steer"):
            if k in fields and not isinstance(fields[k], str):
                fields[k] = json.dumps(fields[k])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.edwin.db.execute(f"UPDATE missions SET {cols} WHERE id=?", (*fields.values(), int(mid)))

    def _broadcast(self) -> None:
        try:
            self.edwin.hub.broadcast_nowait({"type": "missions"})
        except Exception:
            pass

    def _person(self, m: dict) -> "Person | None":
        P = self.edwin.people
        if m["person_id"] is None:
            return P.owner()
        row = P.get(m["person_id"])
        return P.as_person(row, 1.0) if row else P.owner()

    # ── what you can do with a mission ──
    def create(self, person: "Person", goal: str, title: str = "", agent: str = "", max_steps: int = 12) -> dict:
        goal = (goal or "").strip()
        if len(goal) < 8:
            raise ValueError("Describe the mission in a sentence or two.")
        modes = getattr(self.edwin, "modes", None)
        if agent and modes is not None:
            ok, m = modes.find(agent)
            if not ok:
                raise ValueError(f"Unknown agent '{agent}'.")
            agent = m["name"] if m else ""
        title = (title or "").strip() or _title(goal)
        now = time.time()
        mid = self.edwin.db.insert(
            "INSERT INTO missions(person_id,title,goal,agent,status,max_steps,created,updated) VALUES(?,?,?,?,?,?,?,?)",
            (person.id, title[:80], goal[:4000], agent, "queued", max(2, min(int(max_steps or 12), 40)), now, now))
        sid = f"mission-{mid}"
        self.edwin.sessions.ensure(sid)
        self.edwin.sessions.set_meta(sid, title=f"Mission: {title[:60]}")
        if modes is not None:
            modes.set_channel_agent(sid, modes.get(agent) if agent else None)
        self._log(mid, "start", f"Mission started: {goal[:300]}")
        self._kick()
        return self.get(mid)

    def pause(self, mid: int) -> dict:
        m = self.get(mid)
        if m and m["status"] in ACTIVE:
            self._set(mid, status="paused")       # the current step finishes, then it stops
            self._log(mid, "pause", "Paused.")
        return self.get(mid)

    def resume(self, mid: int, extra_steps: int = 6) -> dict:
        m = self.get(mid)
        if not m:
            raise ValueError("No such mission.")
        if m["status"] in ("paused", "waiting", "failed") or (m["status"] == "done" and m["step"] >= m["max_steps"]):
            more = max(m["max_steps"], m["step"] + extra_steps) if m["step"] >= m["max_steps"] else m["max_steps"]
            self._set(mid, status="queued", error="", max_steps=more)
            self._log(mid, "resume", "Resumed.")
            self._kick()
        return self.get(mid)

    def stop(self, mid: int) -> dict:
        m = self.get(mid)
        if m and m["status"] in OPEN:
            self._set(mid, status="stopped")
            self._log(mid, "stop", "Stopped.")
            t = self._tasks.get(int(mid))
            if t and not t.done():
                t.cancel()
        self._broadcast()
        return self.get(mid)

    def steer(self, mid: int, note: str, by: str = "") -> dict:
        """New instructions (or the answer to its question). Taken into account at the next step."""
        m = self.get(mid)
        note = (note or "").strip()
        if not m or not note:
            raise ValueError("No such mission, or nothing to say.")
        if m["status"] in ("done", "stopped") and m["step"] < m["max_steps"]:
            self._set(mid, max_steps=m["max_steps"])            # reopening a finished one is a resume
        self._set(mid, steer=m["steer"] + [{"by": by, "text": note[:2000], "at": time.time()}])
        self._log(mid, "steer", f"{by or 'You'}: {note[:300]}")
        if m["status"] in ("waiting", "done", "stopped", "paused"):
            if m["step"] >= m["max_steps"]:
                self._set(mid, max_steps=m["step"] + 6)
            self._set(mid, status="queued", question="", error="")
            self._kick()
        return self.get(mid)

    def delete(self, mid: int) -> None:
        self.stop(mid)
        self.edwin.db.execute("DELETE FROM missions WHERE id=?", (int(mid),))
        self._broadcast()

    def _log(self, mid: int, kind: str, text: str, step: int | None = None) -> None:
        m = self.get(mid)
        if not m:
            return
        entries = (m["log"] + [{"at": time.time(), "kind": kind, "text": text[:1500], "step": step}])[-60:]
        self._set(mid, log=entries)
        self._broadcast()

    # ── the runner ──
    def start(self) -> None:
        if self._loop_task is None:
            self._loop_task = asyncio.create_task(self._loop())

    def _kick(self) -> None:
        try:
            self._wake.set()
        except Exception:
            pass

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), 30)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            try:
                self._schedule()
            except Exception:
                log.exception("missions loop")

    def _schedule(self) -> None:
        for mid, t in list(self._tasks.items()):
            if t.done():
                self._tasks.pop(mid, None)
        free = MAX_RUNNING - len(self._tasks)
        if free <= 0:
            return
        for r in self.edwin.db.query("SELECT id FROM missions WHERE status='queued' ORDER BY updated LIMIT ?", (free,)):
            self._tasks[r["id"]] = asyncio.create_task(self.run(r["id"]))

    async def run(self, mid: int) -> None:
        """Work through steps until done, waiting, paused, stopped or out of steps."""
        m = self.get(mid)
        if not m:
            return
        person = self._person(m)
        self._set(mid, status="running")
        self._broadcast()
        quiet = 0                                  # replies without a STATUS line in a row
        try:
            while True:
                m = self.get(mid)
                if not m or m["status"] != "running":
                    return
                if m["step"] >= m["max_steps"]:
                    self._set(mid, status="paused", error=f"Reached its {m['max_steps']}-step limit. Resume to give "
                                                          "it more steps, or read what it found so far.")
                    self._log(mid, "limit", "Step limit reached.")
                    await self._tell(m, f"Mission paused: “{m['title']}”", "It used all its steps. Resume it to "
                                     "continue.")
                    return
                step = m["step"] + 1
                self._set(mid, step=step, steer=[])
                reply = await self.edwin.agent.respond(m["session_id"], self._prompt(m, step, person), person,
                                                       source="mission")
                status, extra, body = _parse(reply)
                if status is None:
                    quiet += 1
                    status = "DONE" if quiet >= 2 else "CONTINUE"
                else:
                    quiet = 0
                self._log(mid, "step", body or "(no reply)", step)
                m = self.get(mid)
                if not m or m["status"] != "running":            # paused or stopped during the step
                    return
                if status == "DONE":
                    self._set(mid, status="done", result=body[:6000], question="")
                    self._log(mid, "done", "Finished.")
                    await self._tell(m, f"Mission done: “{m['title']}”", body[:400])
                    return
                if status == "NEED_INPUT":
                    q = extra or "It needs an answer from you to continue."
                    self._set(mid, status="waiting", question=q[:600])
                    self._log(mid, "question", q)
                    await self._tell(m, f"Mission needs you: “{m['title']}”", q[:300])
                    return
        except asyncio.CancelledError:
            return
        except Exception as ex:
            log.exception("mission %s", mid)
            self._set(mid, status="failed", error=f"{type(ex).__name__}: {ex}"[:500])
            self._log(mid, "error", f"Stopped by an error: {ex}")
        finally:
            self._broadcast()
            self._kick()

    def _prompt(self, m: dict, step: int, person: "Person") -> str:
        notes = "".join(f"\nNew from {n.get('by') or person.name}: {n['text']}" for n in m["steer"])
        rules = (f"Work on it yourself, one step per reply, using your tools. Keep each reply short: what you did "
                 f"and what you found. Never invent results. End EVERY reply with exactly one line:\n"
                 f"STATUS: CONTINUE   (more to do)\n"
                 f"STATUS: DONE   (finished: put the complete final result above this line)\n"
                 f"STATUS: NEED_INPUT: <your question for {person.name}>   (you can't continue without an answer)")
        if step == 1:
            return (f"[MISSION #{m['id']} — step 1 of up to {m['max_steps']}] {person.name} gave you this mission to "
                    f"work on in the background:\n{m['goal']}\n\n{rules}{notes}")
        return (f"[MISSION #{m['id']} — step {step} of up to {m['max_steps']}] Carry on with the mission."
                f"{notes}\n(Remember the STATUS line.)")

    async def _tell(self, m: dict, title: str, body: str) -> None:
        try:
            await self.edwin.notify(title, body, priority="normal", push=True)
        except Exception:
            pass

    def public(self, m: dict) -> dict:
        modes = getattr(self.edwin, "modes", None)
        label = (modes.label(modes.get(m["agent"])) if (modes is not None and m["agent"]) else
                 self.edwin.settings.assistant_name)
        last = next((e["text"] for e in reversed(m["log"]) if e["kind"] in ("step", "question", "error")), "")
        return {k: m[k] for k in ("id", "title", "goal", "status", "step", "max_steps", "question", "result", "error",
                                  "created", "updated", "session_id", "person_id")} | {
            "agent": label, "last": last[:300], "log": m["log"][-30:]}


def _title(goal: str) -> str:
    t = re.split(r"[.\n!?]", goal.strip(), 1)[0]
    return (t[:60].rsplit(" ", 1)[0] + "…") if len(t) > 60 else t


def _parse(reply: str) -> tuple[str | None, str, str]:
    """→ (CONTINUE | DONE | NEED_INPUT | None, question, the reply without its STATUS line)."""
    reply = (reply or "").strip()
    found = list(STATUS_RE.finditer(reply))
    if not found:
        return None, "", reply
    last = found[-1]
    body = (reply[:last.start()] + reply[last.end():]).strip()
    return last.group(1).upper(), last.group(2).strip(), body
