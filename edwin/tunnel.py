"""Keeps Edwin reachable from the internet through Tailscale Funnel.

Twilio, OwnTracks and the phone app reach Edwin at the Public URL (https://<pc>.<tailnet>.ts.net). That name only
exists on the internet while Funnel is on, so after a restart, a Tailscale sign-out or a crash, calls fail with
"Unknown host" / "application error". This watcher checks every few minutes, switches Funnel back on, and alerts
the owner (phone push / Telegram) when it can't fix it itself.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import time
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.tunnel")

CHECK_EVERY = 300          # seconds
WINDOWS_PATHS = (r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe")
MAC_PATHS = ("/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale")


def find_cli() -> str:
    found = shutil.which("tailscale")
    if found:
        return found
    for p in (WINDOWS_PATHS if os.name == "nt" else MAC_PATHS if sys.platform == "darwin" else ()):
        if os.path.exists(p):
            return p
    return ""


class Tunnel:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.cli = ""
        self.state = "unknown"     # ok | fixed | off | needs_login | stopped | no_funnel | not_installed | error | unused
        self.detail = ""
        self.checked = 0.0
        self.fixed_at = 0.0
        self._alerted = ""          # the problem we last told the owner about (so we don't repeat it every 5 min)
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # ── what we're responsible for ──
    def host(self) -> str:
        return (urlparse(self.edwin.settings.public_base_url or "").hostname or "").lower()

    def managed(self) -> bool:
        """Only a Public URL on a Tailscale name (…ts.net) is ours to keep up."""
        return bool(self.edwin.settings.auto_funnel) and self.host().endswith(".ts.net")

    # ── running the CLI ──
    async def _run(self, *args: str, timeout: float = 20) -> tuple[int, str]:
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000           # CREATE_NO_WINDOW: no flashing console
        try:
            p = await asyncio.create_subprocess_exec(self.cli, *args, stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.STDOUT, **kw)
            out, _ = await asyncio.wait_for(p.communicate(), timeout)
            return p.returncode or 0, out.decode("utf-8", "replace").strip()
        except asyncio.TimeoutError:
            try:
                p.kill()
            except Exception:
                pass
            return 124, "timed out"
        except OSError as e:
            return 127, str(e)

    async def _json(self, *args: str) -> dict:
        code, out = await self._run(*args, "--json")
        if code != 0:
            raise RuntimeError(out[-300:] or f"exit {code}")
        start = out.find("{")
        return json.loads(out[start:]) if start >= 0 else {}

    def _funnel_on(self, cfg: dict, host: str) -> bool:
        port = self.edwin.settings.port
        allow = cfg.get("AllowFunnel") or {}
        if not any(v and k.split(":")[0].lower() == host for k, v in allow.items()):
            return False
        for hp, web in (cfg.get("Web") or {}).items():
            if hp.split(":")[0].lower() != host:
                continue
            for h in (web.get("Handlers") or {}).values():
                proxy = str(h.get("Proxy", ""))
                if proxy.rstrip("/").endswith(f":{port}") or proxy.rstrip("/") == str(port):
                    return True
        return False

    # ── this computer on your tailnet (for linking a laptop: Settings → Computers & VPN → Add a computer) ──
    def _served(self, cfg: dict, host: str) -> bool:
        """Is Edwin's port shared at https://<host> (Tailscale Serve, or Funnel which includes it)?"""
        port = self.edwin.settings.port
        for hp, web in (cfg.get("Web") or {}).items():
            if hp.split(":")[0].lower() != host:
                continue
            for h in (web.get("Handlers") or {}).values():
                proxy = str(h.get("Proxy", "")).rstrip("/")
                if proxy.endswith(f":{port}") or proxy == str(port):
                    return True
        return False

    async def tailnet(self) -> dict:
        """This computer's Tailscale name and whether Edwin is shared there with your own devices."""
        self.cli = self.cli or find_cli()
        if not self.cli:
            return {"installed": False, "running": False, "name": "", "serving": False}
        try:
            st = await self._json("status")
        except Exception:
            return {"installed": True, "running": False, "name": "", "serving": False}
        name = (st.get("Self") or {}).get("DNSName", "").rstrip(".").lower()
        running = st.get("BackendState") == "Running"
        try:
            cfg = await self._json("serve", "status")
        except Exception:
            cfg = {}
        return {"installed": True, "running": running, "name": name,
                "serving": bool(name) and self._served(cfg, name)}

    async def share_with_tailnet(self) -> dict:
        """`tailscale serve --bg <port>`: Edwin at https://<pc>.<tailnet>.ts.net for your own devices only (not the
        internet — that's Funnel). Requests through it still need the access token."""
        info = await self.tailnet()
        if not info["running"] or not info["name"]:
            return {**info, "ok": False, "error": "Tailscale isn't running and signed in on this computer."}
        if info["serving"]:
            return {**info, "ok": True}
        code, out = await self._run("serve", "--bg", str(self.edwin.settings.port), timeout=40)
        info = await self.tailnet()
        if info["serving"]:
            log.info("Shared Edwin with the tailnet at https://%s", info["name"])
            return {**info, "ok": True}
        low = out.lower()
        if "access denied" in low or "permission" in low or "operator" in low:
            err = (f"Tailscale refused (permissions). Run `tailscale serve --bg {self.edwin.settings.port}` once in an "
                   "administrator PowerShell (Linux: `sudo tailscale set --operator=$USER`), then try again.")
        elif "https" in low and ("enable" in low or "login.tailscale.com" in low):
            err = ("HTTPS isn't enabled on your tailnet yet. Open the link Tailscale prints for "
                   f"`tailscale serve --bg {self.edwin.settings.port}` (or admin console → DNS → HTTPS Certificates "
                   "→ Enable), then try again.")
        else:
            err = f"Couldn't share Edwin over Tailscale: {out[-200:] or 'no output'}"
        return {**info, "ok": False, "error": err}

    # ── check & repair ──
    async def check(self, repair: bool = True) -> dict:
        async with self._lock:
            await self._check(repair)
        self.checked = time.time()
        await self._maybe_alert()
        return self.status()

    async def _check(self, repair: bool) -> None:
        if not self.managed():
            self.state, self.detail = "unused", ""
            return
        self.cli = self.cli or find_cli()
        if not self.cli:
            self.state = "not_installed"
            self.detail = "Tailscale isn't installed on this computer, so the Public URL can't work from here."
            return
        try:
            st = await self._json("status")
        except Exception as e:
            # The Tailscale service/app isn't running: start it, give it a moment, ask again.
            started = await self.start_tailscale() if repair else ""
            try:
                if not started:
                    raise RuntimeError(str(e))
                st = {}
                for _ in range(6):
                    await asyncio.sleep(3)
                    try:
                        st = await self._json("status")
                        break
                    except Exception:
                        continue
                if not st:
                    raise RuntimeError(str(e))
            except Exception:
                self.state = "stopped"
                self.detail = ("Tailscale isn't running on this computer and Edwin couldn't start it"
                               + (f" ({started})" if started and started != "ok" else "") +
                               ". Open the Tailscale app. To make this automatic, run Edwin as administrator or "
                               "set the Tailscale service to start automatically (see the guide).")
                return
        backend = st.get("BackendState", "")
        me = (st.get("Self") or {}).get("DNSName", "").rstrip(".").lower()
        if backend == "NeedsLogin" or backend == "NeedsMachineAuth":
            self.state, self.detail = "needs_login", "Tailscale is signed out. Open Tailscale on this computer and log in."
            return
        if backend in ("NoState", "Starting", ""):
            # the Tailscale service is still starting (after a reboot) or isn't connected yet
            if repair:
                await asyncio.sleep(3)
                await self._run("up", timeout=30)
                try:
                    backend = (await self._json("status")).get("BackendState", "")
                except Exception:
                    backend = "NoState"
            if backend in ("NoState", "Starting", ""):
                self.state = "stopped"
                self.detail = ("Tailscale isn't connected (\"No State\"). Open the Tailscale app and sign in or click "
                               "Connect. If it won't start, run Restart-Service Tailscale in an administrator PowerShell.")
                return
            if backend in ("NeedsLogin", "NeedsMachineAuth"):
                self.state, self.detail = "needs_login", "Tailscale is signed out. Open Tailscale on this computer and log in."
                return
        if backend == "Stopped":
            if repair:
                await self._run("up", timeout=30)
                try:
                    backend = (await self._json("status")).get("BackendState", "")
                except Exception:
                    backend = "Stopped"
            if backend != "Running":
                self.state, self.detail = "stopped", "Tailscale is switched off. Open Tailscale and click Connect."
                return
        if backend != "Running":
            self.state, self.detail = "error", f"Tailscale is {backend or 'not ready'}."
            return
        host = self.host()
        if me and me != host:
            self.state = "error"
            self.detail = (f"The Public URL is {host}, but this computer is {me} on Tailscale. "
                           f"Set the Public URL to https://{me} (Settings → General).")
            return
        try:
            cfg = await self._json("funnel", "status")
        except Exception:
            cfg = {}
        if self._funnel_on(cfg, host):
            if self.state not in ("ok", "fixed"):
                self.state = "ok"
            self.detail = ""
            return
        if not repair:
            self.state, self.detail = "off", "Funnel is off, so calls and phone links can't reach Edwin."
            return
        code, out = await self._run("funnel", "--bg", str(self.edwin.settings.port), timeout=40)
        try:
            cfg = await self._json("funnel", "status")
        except Exception:
            cfg = {}
        if self._funnel_on(cfg, host):
            self.state, self.detail, self.fixed_at = "fixed", "", time.time()
            log.info("Tailscale Funnel was off — switched it back on.")
            self.edwin.db.log("alert", {"title": "Remote access restored",
                                        "body": "Tailscale Funnel was off; Edwin switched it back on."})
            return
        low = out.lower()
        if "funnel" in low and ("not enabled" in low or "enable" in low or "https://login.tailscale.com" in low):
            self.state = "no_funnel"
            self.detail = ("Funnel isn't allowed on your Tailscale account yet. Run `tailscale funnel 8750` once on this "
                           "computer and open the link it prints to enable it.")
        elif "access denied" in low or "permission" in low or "operator" in low:
            self.state = "error"
            self.detail = ("Tailscale refused (permissions). On Windows, open PowerShell as administrator once and run "
                           "`tailscale funnel --bg 8750`; on Linux run `sudo tailscale set --operator=$USER`.")
        else:
            self.state, self.detail = "error", f"Couldn't switch Funnel on: {out[-200:] or 'no output'}"

    async def start_tailscale(self) -> str:
        """Start the Tailscale background service and app. Returns 'ok' when a start was attempted successfully,
        or a short reason it couldn't be (e.g. needs administrator)."""
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}

        async def run(*cmd: str) -> tuple[int, str]:
            try:
                p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.STDOUT, **kw)
                out, _ = await asyncio.wait_for(p.communicate(), 30)
                return p.returncode or 0, out.decode("utf-8", "replace")
            except Exception as ex:
                return 1, str(ex)
        ok = False
        reason = ""
        if os.name == "nt":
            code, out = await run("sc.exe", "start", "Tailscale")
            # 0 = started, 1056 = already running
            ok = code == 0 or "1056" in out
            if not ok and ("1060" in out or "does not exist" in out.lower()):
                reason = "the Tailscale service isn't installed"
            elif not ok and ("5" == str(code) or "access is denied" in out.lower()):
                reason = "starting the service needs administrator"
            gui = os.path.join(os.path.dirname(self.cli), "tailscale-ipn.exe")
            if os.path.exists(gui):
                try:
                    await asyncio.create_subprocess_exec(gui, **kw)    # the tray app (it reconnects the user's session)
                    ok = True
                except Exception:
                    pass
        elif sys.platform == "darwin":
            code, _ = await run("open", "-a", "Tailscale")
            ok = code == 0
        else:
            for cmd in (("systemctl", "start", "tailscaled"), ("sudo", "-n", "systemctl", "start", "tailscaled")):
                code, out = await run(*cmd)
                if code == 0:
                    ok = True
                    break
            if not ok:
                reason = "starting tailscaled needs root (sudo systemctl enable --now tailscaled)"
        if ok:
            log.info("Tailscale wasn't running — started it.")
            self.edwin.db.log("alert", {"title": "Started Tailscale", "body": "Tailscale wasn't running; Edwin started it."})
            return "ok"
        return reason or "couldn't start it"

    async def _maybe_alert(self) -> None:
        bad = self.state in ("needs_login", "stopped", "no_funnel", "not_installed", "error", "off")
        if not bad:
            if self._alerted:
                self._alerted = ""
            return
        if self._alerted == self.state + self.detail:
            return
        self._alerted = self.state + self.detail
        try:
            await self.edwin.notify("Remote access is down",
                                    f"Phone calls, location and the phone app can't reach Edwin. {self.detail}",
                                    priority="high")
        except Exception:
            pass

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail, "checked": self.checked, "fixed_at": self.fixed_at,
                "host": self.host(), "managed": self.managed()}

    # ── loop ──
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        await asyncio.sleep(5)               # let Tailscale finish starting after a reboot
        while True:
            try:
                await self.check()
            except Exception as e:           # never let the watcher die
                log.warning("tunnel check failed: %s", e)
            await asyncio.sleep(CHECK_EVERY if self.state in ("ok", "fixed", "unused") else 60)
