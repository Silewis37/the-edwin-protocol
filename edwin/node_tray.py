"""The node's tray icon on a linked PC (a laptop): `edwin node-tray`, started at sign-in.

Like the main Edwin's tray it runs in the hidden-icons area, keeps the node running (restarts it if it stops),
and shows its state as a coloured arc reactor:

    blue   connected to the main Edwin          gold  connecting / updating
    red    can't reach the main Edwin, or the main Edwin needs an update

Right-click: Open Edwin (the main Edwin's window, same as the shortcut) · Restart node · View log · Quit.
When the node updates itself it exits with RESTART_CODE; the tray then starts itself again on the new code.
Without a tray (no pystray/Pillow, or no desktop) it simply runs the node.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from .node import RESTART_CODE, STATUS_FILE

LOCK_PORT = 18751                       # one node tray per PC
LOG = Path.home() / ".edwin" / "node.log"
STATES = {"connected": "ok", "connecting": "starting", "updating": "starting", "offline": "down",
          "main_behind": "down", "stopped": "down"}


def _pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def _lock() -> socket.socket | None:
    s = socket.socket()
    for _ in range(20):                 # a restarting tray may still be letting go of it
        try:
            s.bind(("127.0.0.1", LOCK_PORT))
            s.listen(1)
            return s
        except OSError:
            time.sleep(0.5)
    s.close()
    return None


def read_status() -> dict:
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def describe(st: dict, running: bool) -> tuple[str, str]:
    """(icon state, tooltip) for the node's status."""
    host = (st.get("server") or "").split("://")[-1].split(".")[0] or "your main Edwin"
    name = st.get("name") or "this PC"
    state = st.get("state", "connecting") if running else "stopped"
    text = {
        "connected": f"Linked to {host} as '{name}'",
        "connecting": f"Connecting to {host}…",
        "updating": f"Updating to v{st.get('main_version', '')} to match {host}…",
        "offline": f"Can't reach {host}: {st.get('error', '')}",
        "main_behind": f"{host} is on v{st.get('main_version', '?')}: update it to link this PC",
        "stopped": "Node stopped — restarting…",
    }.get(state, state)
    return STATES.get(state, "starting"), f"Edwin node v{st.get('version', '?')} — {text}"[:127]


class Supervisor:
    """Runs `edwin node` as a child and keeps it running."""

    def __init__(self, on_restart_self):
        self.proc: subprocess.Popen | None = None
        self.stopping = False
        self.fails: list[float] = []
        self.on_restart_self = on_restart_self

    def start(self) -> None:
        env = {**os.environ, "EDWIN_NODE_SUPERVISED": "1"}
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        self.proc = subprocess.Popen([_pythonw(), "-m", "edwin", "node"], env=env, **kw)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(8)
            except Exception:
                self.proc.kill()

    def restart(self) -> None:
        self.stop()
        self.start()

    def running(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def loop(self) -> None:
        while not self.stopping:
            time.sleep(2)
            if self.stopping or self.proc is None:
                continue
            code = self.proc.poll()
            if code is None:
                continue
            if code == RESTART_CODE:                     # the node updated itself: restart everything on new code
                self.on_restart_self()
                return
            now = time.time()
            self.fails = [t for t in self.fails if now - t < 300] + [now]
            time.sleep(5 if len(self.fails) < 5 else 60)  # back off if it keeps crashing
            if not self.stopping:
                self.start()


def _respawn_tray() -> None:
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    subprocess.Popen([_pythonw(), "-m", "edwin", "node-tray"], **kw)


def run_node_tray() -> None:
    lock = _lock()
    if lock is None:
        print("The Edwin node is already running on this PC.")
        return
    try:
        import pystray
        from .tray import make_icon
        make_icon("ok")
    except Exception as ex:                     # no tray here: just run the node (this process stays alive)
        print(f"Tray unavailable ({ex}); running the node without it.")
        lock.close()
        os.environ["EDWIN_NODE_SUPERVISED"] = ""
        from .cli import main as cli_main
        sys.argv = [sys.argv[0], "node"]
        cli_main()
        return

    icon_ref: dict = {}

    def restart_self():
        sup.stopping = True
        lock.close()
        _respawn_tray()
        ic = icon_ref.get("icon")
        if ic:
            ic.stop()

    sup = Supervisor(restart_self)

    def open_edwin(*_):
        subprocess.Popen([_pythonw(), "-m", "edwin", "window"],
                         **({"creationflags": 0x08000000} if os.name == "nt" else {}))

    def view_log(*_):
        if LOG.exists():
            if os.name == "nt":
                os.startfile(str(LOG))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(LOG)])

    def quit_all(icon, _item):
        sup.stopping = True
        sup.stop()
        icon.stop()

    def title(_i=None) -> str:
        return describe(read_status(), sup.running())[1]

    menu = pystray.Menu(
        pystray.MenuItem(title, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Open Edwin", open_edwin, default=True),
        pystray.MenuItem("Restart node", lambda i, it: threading.Thread(target=sup.restart, daemon=True).start()),
        pystray.MenuItem("View log", view_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Edwin node", quit_all),
    )
    icon = pystray.Icon("EdwinNode", make_icon("starting"), "Edwin node — starting…", menu)
    icon_ref["icon"] = icon

    def watch():
        last = (None, None)
        while not sup.stopping:
            st = read_status()
            state, tip = describe(st, sup.running())
            if (state, st.get("state")) != last:
                icon.icon = make_icon(state)
                if last[1] == "connected" and st.get("state") == "offline":
                    try:
                        icon.notify(tip, "Edwin node")
                    except Exception:
                        pass
                last = (state, st.get("state"))
            icon.title = tip
            try:
                icon.update_menu()
            except Exception:
                pass
            time.sleep(3)

    def setup(ic):
        ic.visible = True
        sup.start()
        threading.Thread(target=sup.loop, daemon=True).start()
        threading.Thread(target=watch, daemon=True).start()

    icon.run(setup=setup)
