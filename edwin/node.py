"""Edwin nodes: small agents on your computers (desktop, laptop) that perform device actions —
VPN on/off today — and presence scanning (Wi-Fi/Bluetooth).

Security model: the commands a node can run are defined ONLY in that computer's own node.json.
The server can ask for "profile X: connect/disconnect/status" — never an arbitrary command.

node.json (next to Edwin's data, or pass --config):
{
  "name": "laptop",
  "vpn": [
    {"name": "home",   "type": "wireguard", "config": "C:/VPN/home.conf"},          # Windows / Linux wg-quick
    {"name": "home",   "type": "wireguard", "tunnel": "home"},                       # macOS WireGuard app tunnel
    {"name": "proton-us", "type": "wireguard", "config": "C:/VPN/proton-US-NY-12.conf", "group": "proton"},
    {"name": "office", "type": "networkmanager", "connection": "Office VPN"},       # Linux nmcli
    {"name": "proton-app", "type": "custom", "up": "...", "down": "...", "status": "...", "connected_if": "Connected"}
  ]
}
Profiles that share a "group" are mutually exclusive (connecting one disconnects the others).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__

log = logging.getLogger("edwin.node")
SYSTEM = platform.system()
WG_WIN = r"C:\Program Files\WireGuard\wireguard.exe"


def load_node_config(path: Path | None = None) -> dict:
    cands = [path] if path else []
    cands += [Path(os.environ.get("EDWIN_NODE_CONFIG", "")) if os.environ.get("EDWIN_NODE_CONFIG") else None,
              Path.home() / ".edwin" / "node.json"]
    for p in cands:
        if p and p.exists():
            try:
                cfg = json.loads(p.read_text(encoding="utf-8"))
                cfg["_path"] = str(p)
                return cfg
            except Exception as ex:
                log.warning("bad node config %s: %s", p, ex)
    return {"name": platform.node() or "this-computer", "vpn": []}


async def _sh(cmd: list[str] | str, timeout: int = 60) -> tuple[int, str]:
    if isinstance(cmd, str):
        if SYSTEM == "Windows":
            proc = await asyncio.create_subprocess_exec("powershell", "-NoProfile", "-Command", cmd,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        else:
            proc = await asyncio.create_subprocess_shell(cmd, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.STDOUT)
    else:
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, "timed out"
    return proc.returncode or 0, out.decode("utf-8", "replace").strip()


class VPNController:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._timers: dict[str, asyncio.Task] = {}

    @property
    def profiles(self) -> list[dict]:
        return self.cfg.get("vpn", [])

    def profile(self, name: str) -> dict | None:
        n = name.lower().strip()
        return next((p for p in self.profiles if p["name"].lower() == n), None) or \
            next((p for p in self.profiles if n in p["name"].lower()), None)

    def _wg_name(self, p: dict) -> str:
        return p.get("tunnel") or Path(p.get("config", p["name"])).stem

    async def status(self, p: dict) -> bool | None:
        t = p.get("type", "wireguard")
        if t == "custom":
            if not p.get("status"):
                return None
            code, out = await _sh(p["status"])
            pat = p.get("connected_if")
            return bool(re.search(pat, out, re.I)) if pat else code == 0
        if t == "networkmanager":
            code, out = await _sh(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"])
            return p["connection"] in out.splitlines()
        name = self._wg_name(p)
        if SYSTEM == "Windows":
            code, out = await _sh(["sc", "query", f"WireGuardTunnel${name}"])
            return "RUNNING" in out
        if SYSTEM == "Darwin" and p.get("tunnel"):
            code, out = await _sh(["scutil", "--nc", "status", p["tunnel"]])
            return out.splitlines()[0].strip().lower() == "connected" if out else False
        code, out = await _sh(["ip", "link", "show", name]) if shutil.which("ip") else await _sh(["ifconfig", name])
        return code == 0

    async def _up(self, p: dict) -> tuple[int, str]:
        t = p.get("type", "wireguard")
        if t == "custom":
            return await _sh(p["up"])
        if t == "networkmanager":
            return await _sh(["nmcli", "connection", "up", "id", p["connection"]])
        if SYSTEM == "Windows":
            exe = p.get("wireguard_exe") or WG_WIN
            return await _sh([exe, "/installtunnelservice", p["config"]])
        if SYSTEM == "Darwin" and p.get("tunnel"):
            return await _sh(["scutil", "--nc", "start", p["tunnel"]])
        return await _sh(["sudo", "-n", "wg-quick", "up", p.get("config") or p["name"]])

    async def _down(self, p: dict) -> tuple[int, str]:
        t = p.get("type", "wireguard")
        if t == "custom":
            return await _sh(p["down"])
        if t == "networkmanager":
            return await _sh(["nmcli", "connection", "down", "id", p["connection"]])
        if SYSTEM == "Windows":
            exe = p.get("wireguard_exe") or WG_WIN
            return await _sh([exe, "/uninstalltunnelservice", self._wg_name(p)])
        if SYSTEM == "Darwin" and p.get("tunnel"):
            return await _sh(["scutil", "--nc", "stop", p["tunnel"]])
        return await _sh(["sudo", "-n", "wg-quick", "down", p.get("config") or p["name"]])

    async def act(self, action: str, name: str = "", minutes: float = 0) -> dict:
        if action == "list":
            out = []
            for p in self.profiles:
                out.append({"name": p["name"], "type": p.get("type", "wireguard"), "group": p.get("group", ""),
                            "connected": await self.status(p)})
            return {"ok": True, "profiles": out}
        p = self.profile(name)
        if not p:
            return {"ok": False, "error": f"No VPN profile '{name}' on this computer. Profiles: "
                                          f"{', '.join(x['name'] for x in self.profiles) or 'none (edit node.json)'}"}
        if action == "status":
            return {"ok": True, "profile": p["name"], "connected": await self.status(p)}
        if action == "connect":
            if p.get("group"):
                for other in self.profiles:
                    if other is not p and other.get("group") == p["group"] and await self.status(other):
                        await self._down(other)
            code, out = await self._up(p)
            await asyncio.sleep(2)
            ok = await self.status(p)
            self._cancel_timer(p["name"])
            if minutes:
                self._timers[p["name"]] = asyncio.create_task(self._later(minutes, "disconnect", p))
            return {"ok": bool(ok) or code == 0, "profile": p["name"], "connected": ok, "output": out[-500:],
                    **({"hint": _admin_hint()} if not ok and code != 0 else {})}
        if action == "disconnect":
            code, out = await self._down(p)
            await asyncio.sleep(1.5)
            ok = await self.status(p)
            self._cancel_timer(p["name"])
            if minutes:
                self._timers[p["name"]] = asyncio.create_task(self._later(minutes, "connect", p))
            return {"ok": ok is False or code == 0, "profile": p["name"], "connected": ok, "output": out[-500:],
                    "auto_revert_minutes": minutes or None,
                    **({"hint": _admin_hint()} if code != 0 else {})}
        return {"ok": False, "error": "action must be list, status, connect or disconnect"}

    def _cancel_timer(self, name: str) -> None:
        t = self._timers.pop(name, None)
        if t:
            t.cancel()

    async def _later(self, minutes: float, action: str, p: dict) -> None:
        await asyncio.sleep(minutes * 60)
        log.info("auto-revert: %s %s", action, p["name"])
        if action == "connect":
            await self._up(p)
        else:
            await self._down(p)


def _admin_hint() -> str:
    if SYSTEM == "Windows":
        return "WireGuard needs administrator rights: run the Edwin node (or Edwin) as administrator — see INSTALL.md → VPN."
    if SYSTEM == "Linux":
        return "wg-quick needs root: add a sudoers rule for wg-quick (INSTALL.md → VPN) or import the tunnel into NetworkManager."
    return "Check the tunnel name matches the WireGuard app."


_APP_INDEX = None


def app_index():
    global _APP_INDEX
    if _APP_INDEX is None:
        from .apps import AppIndex
        _APP_INDEX = AppIndex()
    return _APP_INDEX


async def handle_command(vpn: VPNController, cmd: dict) -> dict:
    kind = cmd.get("action", "")
    if kind.startswith("apps."):
        from .apps import handle
        return await asyncio.to_thread(handle, kind[5:], cmd.get("args") or {}, app_index())
    if kind.startswith("vpn."):
        a = cmd.get("args") or {}
        return await vpn.act(kind[4:], a.get("profile", ""), float(a.get("minutes") or 0))
    if kind.startswith("auth."):
        from .autotype import handle as auth_handle
        return await auth_handle(kind[5:], cmd.get("args") or {})
    if kind == "ping":
        return {"ok": True, "system": SYSTEM}
    return {"ok": False, "error": f"unsupported action {kind}"}


class VersionMismatch(Exception):
    def __init__(self, main: str):
        super().__init__(main)
        self.main = main


def _vkey(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


STATUS_FILE = Path.home() / ".edwin" / "node-status.json"
RESTART_CODE = 3        # "start me again on the new code" (to the tray that supervises this node)


def node_status(state: str, **extra) -> None:
    """What the node is doing, for its tray icon: connecting | connected | offline | updating | main_behind."""
    import time
    try:
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"state": state, "version": __version__, "pid": os.getpid(), "ts": time.time(),
                                   **extra}), encoding="utf-8")
        tmp.replace(STATUS_FILE)
    except OSError:
        pass


def _relaunch() -> None:
    """Start this node again on the code now on disk, then end this (old) process."""
    if os.environ.get("EDWIN_NODE_SUPERVISED"):
        os._exit(RESTART_CODE)          # the tray restarts us (and itself) on the new code
    exe = sys.executable
    w = Path(exe).with_name("pythonw.exe")
    if os.name == "nt" and w.exists():
        exe = str(w)
    subprocess.Popen([exe, "-m", "edwin", *sys.argv[1:]] if sys.argv[1:2] == ["node"] else [exe, "-m", "edwin", "node"],
                     close_fds=True)
    os._exit(0)


async def _version_mismatch(main: str) -> float:
    """The main Edwin only accepts nodes on its own version. Behind: update this PC and restart. Ahead: the main
    Edwin must be updated first. Returns how long to wait before trying again."""
    from . import updater
    disk = updater._read_version()
    if disk != __version__ and disk == main:
        print(f"Edwin {disk} is installed (this node still runs {__version__}): restarting on it.")
        _relaunch()
    if _vkey(__version__) > _vkey(main):
        node_status("main_behind", main_version=main)
        print(f"The main Edwin is on v{main}, this PC on v{__version__}: update the main Edwin "
              "(Settings → Plugins & updates there). Retrying in 5 minutes.")
        return 300
    print(f"The main Edwin is on v{main}, this PC on v{__version__}: updating this PC …")
    node_status("updating", main_version=main)
    try:
        msg = await asyncio.to_thread(updater.update_node)
        print(msg)
    except Exception as ex:
        print(f"Update failed: {ex}. Retrying in 10 minutes.")
        return 600
    if updater._read_version() != __version__:
        _relaunch()
    print(f"No newer release than v{__version__} is published yet; the main Edwin's v{main} may be unreleased. "
          "Retrying in 30 minutes.")
    return 1800


async def run_node(server: str, token: str, name: str | None, ble: bool, interval: int, config: Path | None) -> None:
    """Remote node: keeps a websocket to Edwin, executes whitelisted actions, reports presence."""
    import websockets
    from .presence import BleScanner, LanScanner
    cfg = load_node_config(config)
    if name:
        cfg["name"] = name
    vpn = VPNController(cfg)
    lan, bles = LanScanner(), BleScanner()
    url = server.rstrip("/").replace("https://", "wss://").replace("http://", "ws://") + \
        f"/ws?token={token}&kind=node&name={cfg['name']}"
    print(f"Edwin node '{cfg['name']}' → {server}  (VPN profiles: {', '.join(p['name'] for p in vpn.profiles) or 'none'};"
          f" Bluetooth {'on' if ble else 'off'})")
    while True:
        try:
            node_status("connecting", server=server, name=cfg["name"])
            async with websockets.connect(url, max_size=20_000_000, ping_interval=25) as ws:
                await ws.send(json.dumps({"type": "node_hello", "name": cfg["name"], "system": SYSTEM,
                                          "vpn": [p["name"] for p in vpn.profiles], "apps": True,
                                          "version": __version__}))
                devices: list[dict] = []

                async def scanner():
                    while True:
                        obs: dict = {"lan": {}}
                        for d in devices:
                            if d.get("lan_host"):
                                obs["lan"][d["name"]] = await lan.seen(d["lan_host"])
                        if ble and bles.available:
                            obs["ble"] = await bles.scan(5)
                        await ws.send(json.dumps({"type": "node_observe", **obs}))
                        await asyncio.sleep(interval)

                st = asyncio.create_task(scanner())
                try:
                    async for raw in ws:
                        m = json.loads(raw)
                        if m.get("type") == "node_cmd":
                            res = await handle_command(vpn, m)
                            await ws.send(json.dumps({"type": "node_result", "id": m["id"], "result": res}))
                        elif m.get("type") == "node_devices":
                            node_status("connected", server=server, name=cfg["name"])
                            devices = m.get("devices", [])
                        elif m.get("type") == "node_version":
                            raise VersionMismatch(m.get("main", ""))
                finally:
                    st.cancel()
        except VersionMismatch as vm:
            await asyncio.sleep(await _version_mismatch(vm.main))
        except Exception as ex:
            print(f"connection lost ({type(ex).__name__}: {ex}); retrying in 10s")
            node_status("offline", server=server, name=cfg["name"], error=f"{type(ex).__name__}: {ex}"[:200])
            await asyncio.sleep(10)
