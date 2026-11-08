"""Server side of Edwin nodes: the local computer plus any remote nodes (desktop/laptop agents)."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import TYPE_CHECKING

from .node import VPNController, handle_command, load_node_config

if TYPE_CHECKING:
    from .app import Edwin


class NodeManager:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        cfg = load_node_config(edwin.settings.data_path / "node.json"
                               if (edwin.settings.data_path / "node.json").exists() else None)
        if edwin.settings.node_name:
            cfg["name"] = edwin.settings.node_name
        self.local_cfg = cfg
        self.local_vpn = VPNController(cfg)
        self.remote: dict[str, dict] = {}        # name → {client_id, system, vpn}
        self._pending: dict[str, asyncio.Future] = {}

    @property
    def local_name(self) -> str:
        return self.local_cfg.get("name", "this-computer")

    def list(self) -> list[dict]:
        out = [{"name": self.local_name, "where": "local", "vpn": [p["name"] for p in self.local_vpn.profiles]}]
        for n, r in self.remote.items():
            out.append({"name": n, "where": "remote", "system": r.get("system"), "vpn": r.get("vpn", [])})
        return out

    def local_has_desktop(self) -> bool:
        import os
        import platform
        if platform.system() in ("Windows", "Darwin"):
            return True
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    def default_for_apps(self, requested: str = "") -> str:
        """Pick the computer for app actions: named → setting → this machine if it has a desktop → the only node."""
        if requested:
            return requested
        if self.edwin.settings.default_computer:
            return self.edwin.settings.default_computer
        if self.local_has_desktop() or not self.remote:
            return self.local_name
        return next(iter(self.remote))

    def find(self, name: str) -> str | None:
        n = (name or "").lower().strip()
        names = [self.local_name] + list(self.remote)
        if not n:
            return self.local_name
        for x in names:
            if x.lower() == n:
                return x
        for x in names:
            if n in x.lower() or x.lower() in n:
                return x
        return None

    # ── remote registration (called by the websocket handler) ─────
    async def probe_auth(self, name: str) -> dict:
        """What a computer can do for the vault: Windows Hello? typing? Remembered per computer."""
        r = await self.command(name, "auth.caps", {}, timeout=40)
        caps = self.edwin.db.kv_get("auth_caps", {}) or {}
        if r.get("ok"):
            caps[name] = {"hello": bool(r.get("hello")), "hello_state": r.get("state", ""), "why": r.get("why", ""),
                          "can_type": bool(r.get("can_type")), "platform": r.get("platform", ""), "checked": time.time()}
            self.edwin.db.kv_set("auth_caps", caps)
        return caps.get(name, {})

    def register(self, client_id: str, hello: dict) -> None:
        self.remote[hello.get("name") or client_id] = {"client_id": client_id, "system": hello.get("system"),
                                                       "vpn": hello.get("vpn", [])}
        try:
            asyncio.get_running_loop().call_later(3, lambda n=hello.get("name") or client_id:
                                                  asyncio.ensure_future(self.probe_auth(n)))
        except RuntimeError:
            pass
        self.edwin.hub.broadcast_nowait({"type": "nodes"})

    def unregister(self, client_id: str) -> None:
        for n, r in list(self.remote.items()):
            if r["client_id"] == client_id:
                self.remote.pop(n)
        self.edwin.hub.broadcast_nowait({"type": "nodes"})

    def resolve(self, rid: str, result: dict) -> None:
        f = self._pending.pop(rid, None)
        if f and not f.done():
            f.set_result(result)

    async def command(self, node: str, action: str, args: dict, timeout: float = 90) -> dict:
        name = self.find(node)
        if not name:
            return {"ok": False, "error": f"No computer called '{node}'. Known: {', '.join(x['name'] for x in self.list())}"}
        if name == self.local_name:
            return await handle_command(self.local_vpn, {"action": action, "args": args})
        r = self.remote[name]
        client = self.edwin.hub.clients.get(r["client_id"])
        if not client:
            return {"ok": False, "error": f"{name} is offline."}
        rid = uuid.uuid4().hex[:10]
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        client.send_queue.put_nowait(json.dumps({"type": "node_cmd", "id": rid, "action": action, "args": args}))
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            self._pending.pop(rid, None)
            return {"ok": False, "error": f"{name} didn't answer (it may have lost its connection — e.g. its VPN changed)."}
