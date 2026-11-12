"""Real-time event hub: every connected HUD/CLI client gets live events over a websocket."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Client:
    id: str
    send_queue: asyncio.Queue
    session_id: str = "main"
    voice_out: bool = True          # wants spoken audio
    kind: str = "hud"               # hud | cli | sensor
    speaker: str = ""               # last identified speaker on this client
    computer: str = ""              # which Edwin computer this HUD is open on (for typing logins, Windows Hello)
    vision: dict | None = None      # live vision: {"data": jpeg base64, "source": camera|screen, "ts"}
    connected: float = field(default_factory=time.time)


class Hub:
    def __init__(self) -> None:
        self.clients: dict[str, Client] = {}
        self._confirm_waiters: dict[str, asyncio.Future] = {}

    def add(self, kind: str = "hud") -> Client:
        c = Client(id=uuid.uuid4().hex[:10], send_queue=asyncio.Queue(maxsize=2000), kind=kind)
        self.clients[c.id] = c
        return c

    def remove(self, cid: str) -> None:
        self.clients.pop(cid, None)

    def _put(self, c: Client, msg: str) -> None:
        try:
            c.send_queue.put_nowait(msg)
        except asyncio.QueueFull:
            pass  # slow client; drop rather than stall Edwin

    async def emit(self, event: dict[str, Any], *, session_id: str | None = None,
                   client_id: str | None = None) -> None:
        event.setdefault("ts", time.time())
        msg = json.dumps(event, default=str)
        for c in list(self.clients.values()):
            if c.kind in ("sensor", "node"):
                continue
            if client_id and c.id != client_id:
                continue
            if session_id and c.session_id != session_id and event.get("type") not in GLOBAL_EVENTS:
                continue
            self._put(c, msg)

    def emit_to_nowait(self, client_id: str, event: dict[str, Any]) -> None:
        """One event to one client, from sync code."""
        c = self.clients.get(client_id)
        if c is not None:
            event.setdefault("ts", time.time())
            self._put(c, json.dumps(event, default=str))

    def broadcast_nowait(self, event: dict[str, Any]) -> None:
        event.setdefault("ts", time.time())
        msg = json.dumps(event, default=str)
        for c in list(self.clients.values()):
            if c.kind not in ("sensor", "node"):
                self._put(c, msg)

    # ── confirmations (risky actions need a yes) ───────────────────
    async def ask_confirm(self, session_id: str, title: str, detail: str, timeout: float = 180) -> bool:
        cid = uuid.uuid4().hex[:10]
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._confirm_waiters[cid] = fut
        background = session_id.startswith("mission-")      # nobody has a mission's conversation open:
        where = None if background else session_id          # ask on every open HUD
        if background:
            title = f"Mission #{session_id.split('-', 1)[1]}: {title}"
        await self.emit({"type": "confirm_request", "id": cid, "title": title, "detail": detail}, session_id=where)
        hook = getattr(self, "confirm_hook", None)      # phone calls ask the question out loud too
        if hook:
            try:
                await hook(session_id, title, detail, cid)
            except Exception:
                pass
        try:
            return bool(await asyncio.wait_for(fut, timeout))
        except asyncio.TimeoutError:
            return False
        finally:
            self._confirm_waiters.pop(cid, None)
            await self.emit({"type": "confirm_closed", "id": cid}, session_id=where)

    def resolve_confirm(self, cid: str | None, approved: bool) -> bool:
        if cid is None:  # voice "yes"/"no" answers the newest pending request
            if not self._confirm_waiters:
                return False
            cid = list(self._confirm_waiters)[-1]
        fut = self._confirm_waiters.get(cid)
        if fut and not fut.done():
            fut.set_result(approved)
            return True
        return False

    @property
    def pending_confirmations(self) -> int:
        return len(self._confirm_waiters)


GLOBAL_EVENTS = {"missions", "intake", "notification", "presence", "metrics", "jobs", "people", "status", "settings",
                 "usage", "alert", "greeting"}
