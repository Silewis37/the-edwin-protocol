"""System-tray watchdog ("hidden icons" on Windows, menu bar on macOS).

`edwin tray` starts Edwin's server as a child process, keeps checking that he answers, restarts him if he
crashes, and shows his status as a coloured arc-reactor icon. With --server URL it only monitors a remote
Edwin (e.g. your Ubuntu server) and offers to open it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

COLORS = {"ok": (143, 227, 255), "starting": (255, 181, 71), "down": (255, 90, 78), "muted": (150, 160, 170),
          "standby": (70, 110, 150)}



_NAME = {"v": "Edwin", "t": 0.0}


def nm() -> str:
    """The software's name (Settings → General), re-read at most every 10 s."""
    import time as _t
    if _t.time() - _NAME["t"] > 10:
        try:
            from .config import load_settings
            from .names import app_name
            _NAME["v"] = app_name(load_settings())
        except Exception:
            pass
        _NAME["t"] = _t.time()
    return _NAME["v"]

def make_icon(state: str, size: int = 64):
    """Arc-reactor icon. Small sizes are drawn large and scaled down so the rings stay smooth."""
    from PIL import Image
    if size < 256:
        return _draw_icon(state, 512).resize((size, size), Image.LANCZOS)
    return _draw_icon(state, size)


def _draw_icon(state: str, size: int):
    from PIL import Image, ImageDraw
    c = COLORS.get(state, COLORS["down"])
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = size / 64
    d.ellipse((2 * s, 2 * s, 62 * s, 62 * s), fill=(3, 8, 15, 255))
    d.ellipse((7 * s, 7 * s, 57 * s, 57 * s), outline=c + (255,), width=max(2, int(4 * s)))
    d.ellipse((19 * s, 19 * s, 45 * s, 45 * s), outline=c + (255,), width=max(2, int(3 * s)))
    d.ellipse((26 * s, 26 * s, 38 * s, 38 * s), fill=(232, 251, 255, 255) if state != "down" else c + (255,))
    return im


class Watchdog:
    """Process supervision and health checks — independent of the tray UI (so it can be tested)."""

    def __init__(self, url: str, token: str, manage: bool, log_path: Path | None = None,
                 cmd: list[str] | None = None, notify=lambda title, msg: None):
        self.url = url.rstrip("/")
        self.token = token
        self.manage = manage
        self.log_path = log_path
        self.cmd = cmd or [sys.executable, "-m", "edwin", "serve"]
        self.proc: subprocess.Popen | None = None
        self.state = "starting"
        self.detail = ""
        self.privacy = False
        self.standby = False
        self.cost = 0.0
        self.restarts: list[float] = []
        self.stopping = False
        self.notify = notify
        self._listeners: list = []
        self.safe_mode = False

    # ── http helpers ────────────────────────────────────────────────
    def _req(self, path: str, body: dict | None = None, timeout: float = 4):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")

    def healthy(self) -> bool:
        try:
            return bool(self._req("/health", timeout=3).get("ok"))
        except Exception:
            return False

    def refresh_details(self) -> None:
        try:
            st = self._req("/api/extras")
            self.privacy = bool(st.get("privacy"))
            self.standby = bool(st.get("standby"))
            u = self._req("/api/usage?days=1").get("days", [])
            self.cost = float(u[-1]["c"]) if u else 0.0
        except Exception:
            pass

    # ── process control ─────────────────────────────────────────────
    def start_server(self) -> None:
        if not self.manage or (self.proc and self.proc.poll() is None):
            return
        if self.healthy():   # someone else already runs it (e.g. a login task) — just watch
            return
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        env = dict(os.environ)
        if self.safe_mode:  # switch off the native add-ons that can crash (voice engines, Bluetooth, browser)
            env.update(EDWIN_SAFE_MODE="1", EDWIN_STT_PROVIDER="browser", EDWIN_SPEAKER_ID="false",
                       EDWIN_PRESENCE_BLE_SCAN="false", EDWIN_ENABLE_BROWSER="false")
        self.proc = subprocess.Popen(self.cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
                                     creationflags=flags, cwd=str(Path(__file__).resolve().parent.parent))
        self.state = "starting"

    def stop_server(self) -> None:
        self.stopping = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def restart_server(self) -> None:
        self.stop_server()
        self.stopping = False
        self.state = "starting"
        self.start_server()

    def tick(self) -> None:
        """One health check. Called every few seconds by the loop."""
        ok = self.healthy()
        if ok:
            if self.state != "ok":
                self.state = "ok"
                self.detail = "running"
            self.refresh_details()
        else:
            crashed = self.manage and self.proc is not None and self.proc.poll() is not None and not self.stopping
            never_started = self.manage and self.proc is None and not self.stopping
            if crashed or never_started:
                now = time.time()
                self.restarts = [t for t in self.restarts if now - t < 600] + [now]
                if len(self.restarts) == 3 and not self.safe_mode:
                    self.safe_mode = True
                    self.notify(f"{nm()} is in safe mode", "He crashed 3 times, so he was restarted with voice "
                                "engines, Bluetooth and his browser switched off. Your browser's speech recognition "
                                "still works. Send data\\crash.log to get it fixed.")
                if len(self.restarts) > 6:
                    self.state, self.detail = "down", "keeps crashing — open the log"
                    if len(self.restarts) == 7:
                        self.notify(f"{nm()} keeps stopping", "He crashed 5 times in 10 minutes. Right-click the tray "
                                                           "icon → View log, or run Start-Edwin (debug).bat.")
                    return
                if crashed:
                    code = self.proc.returncode
                    if code == 3:   # asked to restart (update finished)
                        self.restarts.pop()
                        self.notify(f"{nm()} updated", "Restarting with the new version.")
                    else:
                        self.notify(f"{nm()} restarted", f"He stopped unexpectedly (code {code}) and was restarted.")
                self.proc = None
                self.start_server()
                self.state, self.detail = "starting", "restarting…" if crashed else "starting…"
            elif self.state == "starting" and self.proc is not None and self.proc.poll() is None:
                self.detail = "starting…"
            else:
                self.state, self.detail = "down", "not answering" if not self.manage else "stopped"
        for f in self._listeners:
            try:
                f()
            except Exception:
                pass

    def loop(self, interval: float = 4) -> None:
        self.start_server()
        while not self.stopping:
            self.tick()
            time.sleep(interval)

    def set_standby(self, on: bool) -> None:
        try:
            self._req("/api/extras", {"standby": on})
            self.standby = on
        except Exception:
            pass
        for f in self._listeners:
            try:
                f()
            except Exception:
                pass

    def set_privacy(self, on: bool) -> None:
        try:
            self._req("/api/extras", {"privacy": on})
            self.privacy = on
        except Exception:
            pass


def _task_name() -> str:
    """The login task's name: 'Edwin' for the normal copy (port 8750); a second copy (e.g. the dev branch on 8751)
    gets its own, so switching it on or off never touches the normal Edwin's."""
    try:
        from .config import load_settings
        port = int(load_settings().port)
    except Exception:
        port = 8750
    return "Edwin" if port == 8750 else f"Edwin {port}"


def _autostart_get() -> bool:
    if os.name != "nt":
        return False
    r = subprocess.run(["schtasks", "/Query", "/TN", _task_name()], capture_output=True, text=True)
    return r.returncode == 0


def _autostart_set(on: bool) -> None:
    if os.name != "nt":
        return
    root = Path(__file__).resolve().parent.parent
    pyw = root / ".venv" / "Scripts" / "pythonw.exe"
    if on:
        subprocess.run(["schtasks", "/Create", "/F", "/TN", _task_name(), "/TR", f'"{pyw}" -m edwin tray', "/SC",
                        "ONLOGON"], capture_output=True)
    else:
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", _task_name()], capture_output=True)


def run_tray(server_url: str | None = None, token: str | None = None, open_window: bool = False) -> None:
    from .config import load_settings
    s = load_settings()
    manage = server_url is None
    host = "localhost" if s.host in ("127.0.0.1", "0.0.0.0", "::") else s.host
    url = server_url or f"http://{host}:{s.port}"
    token = token or s.auth_token
    log_path = s.data_path / "edwin.log"
    if manage:
        # one tray per computer: if it's already running, just open the window and leave
        import socket
        lock = socket.socket()
        try:
            lock.bind(("127.0.0.1", s.port + 1000))
            lock.listen(1)
            run_tray._lock = lock  # type: ignore[attr-defined]  (keep it open for the tray's lifetime)
        except OSError:
            if open_window:
                from .cli import open_window as ow
                ow(s, True)
            return
    try:
        import pystray
    except Exception as ex:  # no tray available (e.g. headless) — fall back to plain serving
        print(f"System tray unavailable ({ex}); running Edwin without it.")
        if manage:
            from .cli import main as cli_main
            sys.argv = [sys.argv[0], "serve"] + (["--app"] if open_window else [])
            cli_main()
        return

    icon_ref: dict = {}

    def notify(title: str, msg: str) -> None:
        ic = icon_ref.get("icon")
        if ic is not None:
            try:
                ic.notify(msg, title)
            except Exception:
                pass

    wd = Watchdog(url, token, manage, log_path, notify=notify)

    def open_edwin(*_):
        if manage:
            from .cli import open_window as ow
            ow(s, True)
        else:
            webbrowser.open(f"{url}/?token={token}")

    def view_log(*_):
        crash = log_path.parent / "crash.log"
        if crash.exists() and crash.stat().st_size > 0 and os.name == "nt":
            os.startfile(str(crash))  # type: ignore[attr-defined]
        if log_path.exists():
            if os.name == "nt":
                os.startfile(str(log_path))  # type: ignore[attr-defined]
            else:
                webbrowser.open(log_path.as_uri())

    def quit_all(icon, _item):
        wd.stopping = True
        if manage:
            wd.stop_server()
        icon.stop()

    def title() -> str:
        where = (" — SAFE MODE" if wd.safe_mode else "") if manage else f" ({url})"
        extra = f" · ${wd.cost:.2f} today" if wd.state == "ok" else ""
        mic = (" · mics muted" if wd.privacy else "") + (" · on standby" if wd.standby else "")
        return f"{nm()}{where} — {wd.detail or wd.state}{extra}{mic}"[:127]

    menu = pystray.Menu(
        pystray.MenuItem(lambda _i: title(), None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _i: f"Open {nm()}", open_edwin, default=True),
        pystray.MenuItem("Standby", lambda i, it: threading.Thread(target=wd.set_standby, args=(not wd.standby,), daemon=True).start(),
                         checked=lambda _i: wd.standby),
        pystray.MenuItem("Mute all microphones (privacy)", lambda i, it: wd.set_privacy(not wd.privacy),
                         checked=lambda _i: wd.privacy),
        pystray.MenuItem(lambda _i: f"Restart {nm()}", lambda i, it: threading.Thread(target=wd.restart_server, daemon=True).start(),
                         visible=manage),
        pystray.MenuItem("View log", view_log, visible=manage),
        pystray.MenuItem("Leave safe mode", lambda i, it: (setattr(wd, "safe_mode", False), wd.restarts.clear(),
                                                           threading.Thread(target=wd.restart_server, daemon=True).start()),
                         visible=lambda _i: manage and wd.safe_mode),
        pystray.MenuItem("Start at login", lambda i, it: _autostart_set(not _autostart_get()),
                         checked=lambda _i: _autostart_get(), visible=manage and os.name == "nt"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _i: f"Quit {nm()}" if manage else "Close monitor", quit_all),
    )
    icon = pystray.Icon("Edwin", make_icon("starting"), f"{nm()} — starting…", menu)
    icon_ref["icon"] = icon
    last = {"state": None}

    def on_change():
        state = "muted" if wd.state == "ok" and wd.privacy else "standby" if wd.state == "ok" and wd.standby else wd.state
        if state != last["state"]:
            icon.icon = make_icon(state)
            last["state"] = state
        icon.title = title()
        try:
            icon.update_menu()
        except Exception:
            pass

    wd._listeners.append(on_change)

    def setup(ic):
        ic.visible = True
        threading.Thread(target=wd.loop, daemon=True).start()
        if open_window:
            def opener():
                for _ in range(90):
                    if wd.healthy():
                        break
                    time.sleep(0.5)
                open_edwin()
            threading.Thread(target=opener, daemon=True).start()

    icon.run(setup=setup)
