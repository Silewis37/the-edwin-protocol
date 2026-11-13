"""Command line: `edwin` (start), `edwin chat`, `edwin setup`, `edwin integrations`, `edwin settings`,
`edwin apis verify`, `edwin people`, `edwin sensor`, `edwin token`, `edwin doctor`."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .config import get_settings, load_settings, update_settings

BANNER = r"""
   ███████╗██████╗ ██╗    ██╗██╗███╗   ██╗
   ██╔════╝██╔══██╗██║    ██║██║████╗  ██║
   █████╗  ██║  ██║██║ █╗ ██║██║██╔██╗ ██║
   ██╔══╝  ██║  ██║██║███╗██║██║██║╚██╗██║
   ███████╗██████╔╝╚███╔███╔╝██║██║ ╚████║
   ╚══════╝╚═════╝  ╚══╝╚══╝ ╚═╝╚═╝  ╚═══╝   personal assistant · powered by Claude
"""


def _local_url(s) -> str:
    host = "localhost" if s.host in ("127.0.0.1", "0.0.0.0", "::") else s.host
    return f"http://{host}:{s.port}"


def _port_in_use(host: str, port: int) -> bool:
    import socket
    h = "127.0.0.1" if host in ("0.0.0.0", "::", "localhost") else host
    with socket.socket() as sk:
        sk.settimeout(0.5)
        return sk.connect_ex((h, port)) == 0


def _edwin_answers(url: str) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(url + "/health", timeout=2) as r:
            return b"version" in r.read()
    except Exception:
        return False


def _find_app_browser() -> str | None:
    """Edge or Chrome, for a standalone app window (full microphone support)."""
    import shutil
    cands = []
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("PROGRAMFILES", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                      Path(base) / "Google/Chrome/Application/chrome.exe"]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                  Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                  Path("/Applications/Chromium.app/Contents/MacOS/Chromium")]
    else:
        for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            w = shutil.which(n)
            if w:
                cands.append(Path(w))
    for c in cands:
        if c and c.exists():
            return str(c)
    return None


def open_window(s, app: bool) -> None:
    import subprocess
    target = f"{_local_url(s)}/?token={s.auth_token}"
    exe = _find_app_browser() if app else None
    if exe:
        profile = s.data_path / "app-window"
        subprocess.Popen([exe, f"--app={target}", f"--user-data-dir={profile}", "--window-size=1440,900",
                          "--no-first-run", "--no-default-browser-check"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(target)


def _message(text: str, title: str = "The E.D.W.I.N. Protocol", ask: bool = False) -> bool:
    """A Windows message box (the node's shortcut has no console). ask=True: Yes/No, returns True for Yes."""
    if os.name == "nt":
        try:
            import ctypes
            r = ctypes.windll.user32.MessageBoxW(0, text, title, (0x04 | 0x20) if ask else 0x40)
            return r == 6
        except Exception:
            pass
    print(f"{title}: {text}")
    return False


def cmd_window(a) -> None:
    """The node's shortcut runs this with pythonw (no console): never fail silently — log the error to
    ~/.edwin/window.log and show it in a message box."""
    try:
        _window(a)
    except Exception as ex:
        import traceback
        logf = Path.home() / ".edwin" / "window.log"
        try:
            logf.parent.mkdir(parents=True, exist_ok=True)
            with logf.open("a", encoding="utf-8") as f:
                f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} Edwin {_installed_version()}\n")
                traceback.print_exc(file=f)
        except Exception:
            pass
        _message(f"Edwin couldn't open: {type(ex).__name__}: {ex}\n\nDetails: {logf}", "Edwin couldn't open")


def _installed_version() -> str:
    try:
        from .updater import _read_version
        return _read_version()
    except Exception:
        return "?"


def _window(a) -> None:
    """Edwin in his own app window. On a node PC that's the main Edwin it's linked to (its saved address and token),
    signed in with its own window profile, and only when both PCs run the same version; elsewhere it's this
    computer's Edwin."""
    import subprocess
    from .setup_wizard import load_node_run
    from . import updater
    node = load_node_run()
    if not node.get("server"):
        open_window(load_settings(), app=True)
        return
    server = node["server"].rstrip("/")
    try:
        from .netssl import urlopen as _sopen
        with _sopen(server + "/health", timeout=10) as r:
            main = json.loads(r.read().decode("utf-8")).get("version", "")
    except Exception:
        _message(f"Can't reach your main Edwin at {server}.\n\nCheck that it's running and that Tailscale is "
                 "connected on both computers, then try again.")
        return
    mine = updater._read_version()
    if main != mine:
        if updater._vkey(mine) > updater._vkey(main):
            _message(f"This PC has Edwin v{mine}, but your main Edwin is still on v{main}.\n\nUpdate the main Edwin "
                     "first (Settings → Plugins & updates there), then open Edwin here again.", "Update needed")
            return
        if os.environ.get("EDWIN_JUST_UPDATED"):
            _message(f"This PC is on the newest published release (v{mine}), but your main Edwin is on v{main}.\n\n"
                     "Install the same release on both computers, then try again.", "Update needed")
            return
        if not _message(f"Your main Edwin is on v{main}, and this PC has v{mine}. Both computers must run the same "
                        "version.\n\nUpdate this PC now? It takes about a minute; Edwin opens when it's done.",
                        "Update needed", ask=True):
            return
        try:
            updater.update_node()
        except Exception as ex:
            _message(f"The update didn't finish: {ex}", "Update failed")
            return
        # open with the new code, which checks the versions again
        exe = Path(sys.executable)
        exe = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
        subprocess.Popen([str(exe), "-m", "edwin", "window"], env={**os.environ, "EDWIN_JUST_UPDATED": "1"})
        return
    target = f"{server}/?token={node.get('token', '')}"
    exe = _find_app_browser()
    if not exe:
        webbrowser.open(target)
        return
    profile = Path.home() / ".edwin" / "app-window"      # remembers the sign-in and the microphone permission
    profile.mkdir(parents=True, exist_ok=True)
    pr = subprocess.Popen([exe, f"--app={target}", f"--user-data-dir={profile}", "--window-size=1440,900",
                           "--no-first-run", "--no-default-browser-check"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = pr.wait(5)
    except Exception:
        return                                           # still running: the window is open
    if code:                                             # the browser quit with an error: use the normal browser
        webbrowser.open(target)


def _setup_logging(s) -> Path:
    import logging
    from logging.handlers import RotatingFileHandler
    log_path = s.data_path / "edwin.log"
    handlers: list = [RotatingFileHandler(log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=handlers, force=True)
    return log_path


def _fatal(msg: str, log_path: Path | None) -> None:
    full = msg + (f"\n\nDetails are in:\n{log_path}" if log_path else "")
    if sys.stdout is not None:
        print("\n✘ " + full)
    if os.name == "nt" and (sys.stdout is None or "pythonw" in sys.executable.lower()):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, full, "Edwin couldn't start", 0x10)
        except Exception:
            pass


def cmd_serve(a) -> None:
    import logging
    s = load_settings()
    if a.host:
        s.host = a.host
    if a.port:
        s.port = a.port
    log_path = _setup_logging(s)
    try:
        import faulthandler
        _crash = open(s.data_path / "crash.log", "a", buffering=1)
        _crash.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} Edwin started ===\n")
        faulthandler.enable(file=_crash, all_threads=True)
        cmd_serve._crash = _crash  # keep the file open
    except Exception:
        pass
    url = _local_url(s)
    # Already running (e.g. it starts at login and you clicked the shortcut): just open the window.
    if _port_in_use(s.host, s.port):
        if _edwin_answers(url):
            if a.open or a.app:
                open_window(s, a.app)
            if sys.stdout is not None:
                print(f"Edwin is already running at {url} — opened the window.")
            return
        _fatal(f"Port {s.port} is being used by another program.\nChange Edwin's port with:\n"
               f"  edwin settings set port 8751", log_path)
        sys.exit(1)
    if sys.stdout is not None:
        try:
            print(BANNER)
        except UnicodeEncodeError:
            print("EDWIN")
        print(f"  HUD:          {url}")
        if s.host not in ("127.0.0.1", "localhost"):
            print(f"  Remote login: {s.public_base_url or url}/?token={s.auth_token}")
        print(f"  Access token: {s.auth_token}")
        print(f"  Log file:     {log_path}")
        if not s.anthropic_api_key:
            print("\n  No Anthropic API key yet — add it in the HUD (Settings) or run `edwin setup`.\n")
    try:
        import uvicorn
        from . import server  # import now so missing libraries are reported clearly
    except Exception as ex:
        logging.exception("startup import failed")
        _fatal(f"A required library is missing or broken:\n{type(ex).__name__}: {ex}\n\n"
               "Fix: run Install-Edwin.bat again (it repairs the installation).", log_path)
        sys.exit(1)
    if a.open or a.app:
        def opener():
            for _ in range(60):  # wait until the server answers (first start can take a while)
                time.sleep(0.5)
                if _edwin_answers(url):
                    break
            open_window(s, a.app)
        threading.Thread(target=opener, daemon=True).start()
    try:
        config = uvicorn.Config(server.app, host=s.host, port=s.port, log_level="warning", proxy_headers=True,
                                forwarded_allow_ips="*", log_config=None)
        uvicorn.Server(config).run()
    except Exception as ex:
        logging.exception("server crashed")
        _fatal(f"Edwin stopped because of an error:\n{type(ex).__name__}: {ex}", log_path)
        sys.exit(1)


def cmd_tray(a) -> None:
    from .tray import run_tray
    run_tray(a.server, a.token, open_window=a.open)


def cmd_token(a) -> None:
    s = get_settings()
    print(f"Access token: {s.auth_token}\nLocal HUD:    {_local_url(s)}/?token={s.auth_token}")
    if s.public_base_url:
        print(f"Remote HUD:   {s.public_base_url}/?token={s.auth_token}")


def cmd_standby(a) -> None:
    """edwin standby [on|off] — talks to the running Edwin."""
    import json as _j
    import urllib.request
    s = get_settings()
    url = f"{_local_url(s)}/api/extras"
    hdr = {"Authorization": f"Bearer {s.auth_token}", "Content-Type": "application/json"}
    try:
        if a.state in ("on", "off"):
            req = urllib.request.Request(url, data=_j.dumps({"standby": a.state == "on"}).encode(), method="POST", headers=hdr)
            urllib.request.urlopen(req, timeout=10).read()
        st = _j.loads(urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=10).read())
        print("Edwin is on standby." if st.get("standby") else "Edwin is online (not on standby).")
    except Exception as ex:
        sys.exit(f"Couldn't reach Edwin ({ex}). Is he running?")


def cmd_ollama(a) -> None:
    """edwin ollama recommend | status | pull MODEL | use MODEL [--helper MODEL] [--mode smart]"""
    import asyncio as _a
    from .local_llm import RECOMMENDED, detect_hardware, recommend
    if a.action == "recommend":
        hw = detect_hardware()
        r = recommend(hw["ram_gb"], hw["vram_gb"])
        print(f"This machine: {hw['ram_gb']} GB RAM" + (f", {hw['gpu']} with {hw['vram_gb']} GB VRAM" if hw["vram_gb"] else ", no GPU detected"))
        print(f"\nBest main model:  {r['main']}\n  {r['why']}")
        print(f"Helper model:     {r['helper']}  (titles, suggestions, summaries — instant)")
        print(f"Also good:        {', '.join(r['alternatives'])}")
        print(f"\nInstall them:\n  ollama pull {r['main']}\n  ollama pull {r['helper']}")
        print(f"\nThen in Edwin: Settings -> Local AI -> address http://<this-server-ip>:11434, main {r['main']}, "
              f"helper {r['helper']}, mode Smart.   (or: edwin ollama use {r['main']} --helper {r['helper']})")
        return
    from .app import Edwin
    from .config import update_settings
    e = Edwin()
    if a.action == "status":
        st = _a.run(e.local.status())
        if not st["ok"]:
            sys.exit(st["error"])
        print(f"Ollama {st['version']} at {st['url']} — mode: {e.local.mode}, main: {e.settings.local_model or '(none)'}, "
              f"helper: {e.settings.local_helper_model or '(same)'}")
        for m in st["models"]:
            print(f"  {m['name']:32} {m['params']:>8} {m['size_gb']:>6} GB" + ("  (loaded)" if m["name"] in st["loaded"] else ""))
        return
    if a.action == "pull":
        if not a.model:
            sys.exit("Which model? e.g. edwin ollama pull qwen3.5:4b   Recommended: " + ", ".join(m["tag"] for m in RECOMMENDED))
        last = {"s": ""}

        async def prog(ev):
            line = ev.get("status", "") + (f" {round(100 * ev['completed'] / ev['total'])}%" if ev.get("total") and ev.get("completed") else "")
            if line != last["s"]:
                print("\r" + line.ljust(60), end="", flush=True)
                last["s"] = line
        _a.run(e.local.pull(a.model, prog))
        print(f"\nDownloaded {a.model}.")
        return
    if a.action == "use":
        if not a.model:
            sys.exit("Which model? e.g. edwin ollama use qwen3:30b --helper qwen3.5:0.8b")
        ch = {"local_model": a.model, "local_mode": a.mode or (e.settings.local_mode if e.settings.local_mode != "off" else "smart")}
        if a.helper:
            ch["local_helper_model"] = a.helper
        if a.url:
            ch["ollama_url"] = a.url
        update_settings(ch)
        print(f"Edwin will use {a.model} ({ch['local_mode']} mode). Restart Edwin or reload the HUD.")


def cmd_settings(a) -> None:
    s = get_settings()
    if a.action == "get":
        d = s.public_dict()
        print(json.dumps(d if not a.key else {a.key: d.get(a.key)}, indent=2, default=str))
    elif a.action == "set":
        val = a.value
        try:
            val = json.loads(val)
        except Exception:
            pass
        update_settings({a.key: val})
        print(f"{a.key} updated. Restart Edwin if it's running (most settings apply live from the HUD).")


def cmd_integrations(a) -> None:
    from . import integrations
    s = get_settings()
    if a.action in (None, "list"):
        cat = None
        for r in integrations.status(s):
            if r["category"] != cat:
                cat = r["category"]
                print(f"\n{cat}")
            state = "ON " if r["enabled"] else ("SETUP" if r["switched_on"] else "off")
            print(f"  [{state:5}] {r['id']:<14} {r['name']} — {r['cost']}")
            if r["switched_on"] and not r["configured"]:
                print(f"           needs: {', '.join(r['needs'])}  →  {r['setup']}")
        print("\nToggle with: edwin integrations enable <id>   /   edwin integrations disable <id>")
        return
    i = integrations.find(a.name or "")
    if not i:
        sys.exit(f"No integration '{a.name}'.")
    if a.action in ("enable", "disable"):
        cur = dict(s.integrations or {})
        cur[i.id] = a.action == "enable"
        update_settings({"integrations": cur})
        print(f"{i.name}: {'enabled' if a.action == 'enable' else 'disabled'}")
        if a.action == "enable" and not i.configured(s):
            print(f"Needs setup: {i.setup}")
            for f in i.fields:
                if f.key in i.needs:
                    print(f"  edwin settings set {f.key} <value>")
    elif a.action == "info":
        g = Path(__file__).resolve().parent / "data" / "guides" / f"{i.id}.md"
        print(g.read_text(encoding="utf-8") if g.exists() else f"{i.name} [{i.category}] — {i.cost}\n\n{i.description}\n\nSetup: {i.setup}")
        print("Settings for this integration:")
        for f in i.fields:
            print(f"  edwin settings set {f.key} <value>    # {f.label}")


def cmd_apis(a) -> None:
    catalog = Path(__file__).resolve().parent / "data" / "public_apis.json"
    if a.action == "rebuild":
        os.system(f'"{sys.executable}" "{Path(__file__).resolve().parent.parent / "scripts" / "build_api_catalog.py"}"')
        return
    d = json.loads(catalog.read_text(encoding="utf-8"))
    if a.action == "search":
        q = " ".join(a.query or []).lower().split()
        n = 0
        for x in d["apis"]:
            hay = f"{x['name']} {x['description']} {x['category']}".lower()
            if all(w in hay for w in q):
                print(f"[{x['tier']:7}] {x['category']:<22} {x['name']} — {x['description']}  {x['docs']}")
                n += 1
                if n >= 60:
                    break
        return
    if a.action == "stats":
        print(json.dumps(d["summary"], indent=1), f"\n{len(d['apis'])} APIs, {len(d['categories'])} categories")
        return
    if a.action == "verify":
        asyncio.run(_verify(d, a.concurrency))


async def _verify(d: dict, conc: int) -> None:
    import httpx
    s = get_settings()
    out_file = s.data_path / "api_status.json"
    targets = [x for x in d["apis"] if x["https"]]
    status: dict[str, bool] = {}
    sem = asyncio.Semaphore(conc)
    done = 0

    async def check(c, x):
        nonlocal done
        async with sem:
            ok = False
            try:
                r = await c.get(x["docs"], timeout=12)
                ok = r.status_code < 400 or r.status_code in (401, 403, 405, 429)
            except Exception:
                ok = False
            status[x["id"]] = ok
            done += 1
            if done % 100 == 0:
                print(f"  checked {done}/{len(targets)}…")

    print(f"Checking {len(targets)} APIs (HTTPS only)… this takes a few minutes.")
    async with httpx.AsyncClient(follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 Edwin-verify"}) as c:
        await asyncio.gather(*(check(c, x) for x in targets))
    out_file.write_text(json.dumps(status))
    alive = sum(status.values())
    print(f"Done: {alive} reachable, {len(status) - alive} unreachable (hidden from Edwin). Saved to {out_file}")


def cmd_people(a) -> None:
    from .db import DB
    s = get_settings()
    db = DB(s.data_path / "edwin.db")
    if a.action == "list":
        for r in db.query("SELECT name, role, sample_count FROM people ORDER BY role, name"):
            print(f"  {r['name']:<20} {r['role']:<7} voice samples: {r['sample_count']}")
    elif a.action == "add":
        db.execute("INSERT INTO people(name,role,created,updated) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET role=excluded.role",
                   (a.name, a.role, time.time(), time.time()))
        if a.role == "owner":
            db.execute("UPDATE people SET role='member' WHERE role='owner' AND name!=?", (a.name,))
        print(f"{a.name} added as {a.role}. Train their voice in the HUD: Settings → People.")
    elif a.action == "remove":
        db.execute("DELETE FROM people WHERE lower(name)=lower(?)", (a.name,))
        print("Removed.")


def cmd_chat(a) -> None:
    asyncio.run(_chat(a))


async def _chat(a) -> None:
    import websockets
    s = get_settings()
    server = (a.server or _local_url(s)).rstrip("/")
    token = a.token or s.auth_token
    ws_url = server.replace("https://", "wss://").replace("http://", "ws://") + f"/ws?token={token}&kind=cli"
    print(f"Connecting to {server} … (Ctrl+C to quit, /deep for deep mode, /clear to reset)")
    async with websockets.connect(ws_url, max_size=50_000_000) as ws:
        await ws.send(json.dumps({"type": "hello", "session": a.session, "voice_out": False}))
        done = asyncio.Event()

        async def reader():
            async for raw in ws:
                m = json.loads(raw)
                t = m.get("type")
                if t == "delta":
                    print(m["text"], end="", flush=True)
                elif t == "tool_running":
                    print(f"\n  ⚙ {m['name']} …", flush=True)
                elif t == "tool_start" and m.get("server"):
                    print(f"\n  🌐 {m['name']} …", flush=True)
                elif t == "turn_end":
                    print("\n")
                    done.set()
                elif t == "error":
                    print(f"\n[error] {m['message']}")
                elif t == "confirm_request":
                    print(f"\n⚠  {m['title']}\n{m['detail']}\nApprove? [y/N] ", end="", flush=True)
                    ans = await asyncio.to_thread(input)
                    await ws.send(json.dumps({"type": "confirm", "id": m["id"], "approved": ans.strip().lower() in ("y", "yes")}))
                elif t == "notification":
                    print(f"\n🔔 {m['title']}: {m['body']}")
        rt = asyncio.create_task(reader())
        deep = False
        while True:
            try:
                line = await asyncio.to_thread(input, "you › ")
            except (EOFError, KeyboardInterrupt):
                break
            if not line.strip():
                continue
            if line.strip() == "/deep":
                deep = not deep
                print(f"deep mode {'on' if deep else 'off'}")
                continue
            if line.strip() == "/clear":
                await ws.send(json.dumps({"type": "chat", "text": "Clear our conversation context (clean slate).", "deep": False}))
                continue
            done.clear()
            await ws.send(json.dumps({"type": "chat", "text": line, "deep": deep}))
            print("edwin › ", end="", flush=True)
            await done.wait()
        rt.cancel()


def cmd_sensor(a) -> None:
    asyncio.run(_sensor(a))


async def _sensor(a) -> None:
    """Runs on a home computer: scans Wi-Fi/Bluetooth for phones and reports to a remote Edwin."""
    import httpx
    from .presence import BleScanner, LanScanner
    lan, ble = LanScanner(), BleScanner()
    url = a.server.rstrip("/") + "/api/presence/observe"
    headers = {"Authorization": f"Bearer {a.token}"}
    print(f"Edwin sensor reporting to {a.server} every {a.interval}s (Bluetooth: {'on' if a.ble else 'off'})")
    devices: list[dict] = []
    async with httpx.AsyncClient(timeout=20) as c:
        while True:
            obs: dict = {"lan": {}}
            for d in devices:
                if d.get("lan_host"):
                    obs["lan"][d["name"]] = await lan.seen(d["lan_host"])
            if a.ble:
                obs["ble"] = await ble.scan(5)
                if not ble.available:
                    print("Bluetooth:", ble.error)
                    a.ble = False
            try:
                r = await c.post(url, json=obs, headers=headers)
                devices = r.json().get("devices", devices)
            except Exception as ex:
                print("report failed:", ex)
            await asyncio.sleep(a.interval)


def cmd_node(a) -> None:
    from .node import run_node
    from .setup_wizard import load_node_run
    saved = load_node_run()      # written by `edwin setup --mode node` / the Setup.exe, so the login task needs no token
    server, token = a.server or saved.get("server"), a.token or saved.get("token")
    if not server or not token:
        sys.exit("✘ This computer isn't set up as a node yet: run `edwin setup --mode node`, or pass --server and --token.")
    ble = a.ble or (not a.server and bool(saved.get("ble")))
    if sys.stdout is None or "pythonw" in Path(sys.executable).name.lower():
        # run at sign-in with no console: keep what it says (and why it stopped) in ~/.edwin/node.log
        logf = Path.home() / ".edwin" / "node.log"
        logf.parent.mkdir(parents=True, exist_ok=True)
        try:
            if logf.stat().st_size > 1_000_000:
                logf.replace(logf.with_suffix(".log.1"))
        except OSError:
            pass
        sys.stdout = sys.stderr = open(logf, "a", encoding="utf-8", buffering=1)
        print(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} node starting (Edwin {_installed_version()})")
    try:
        asyncio.run(run_node(server, token, a.name or saved.get("name"), ble, a.interval,
                             Path(a.config) if a.config else None))
    except Exception:
        import traceback
        traceback.print_exc()
        raise


def cmd_node_task(a) -> None:
    from .node_task import status, start_at_login, remove
    if a.state == "on":
        print(start_at_login())
    elif a.state == "off":
        print(remove())
    else:
        print(status())


def cmd_update(a) -> None:
    from . import updater
    try:
        if a.rollback:
            print(updater.rollback())
        else:
            print(updater.update(a.git or a.zip or a.url, restart=not a.no_restart,
                                 latest=getattr(a, "latest", False)))
    except Exception as ex:
        sys.exit(f"✘ {ex}")


def cmd_plugin(a) -> None:
    import shutil
    import subprocess
    import urllib.request
    from . import updater
    s = get_settings()
    pdir = s.data_path / "plugins"
    pdir.mkdir(parents=True, exist_ok=True)
    if a.action == "list":
        files = sorted(pdir.glob("*.py"))
        print(f"Plugin folder: {pdir}")
        for f in files:
            print(f"  {f.stem}")
        if not files:
            print("  (none) — create one with: edwin plugin new \"My plugin\"")
    elif a.action == "new":
        from .plugins import TEMPLATE
        import re
        slug = re.sub(r"[^a-z0-9_]+", "_", a.target.lower()).strip("_")
        path = pdir / f"{slug}.py"
        if path.exists():
            sys.exit(f"{path} already exists.")
        path.write_text(TEMPLATE.format(name=a.target, description="Describe what it does", slug=slug), encoding="utf-8")
        print(f"Created {path}. Edit it, then restart Edwin (or toggle it in Settings → Plugins & updates).")
    elif a.action == "install":
        src = a.target
        name = src.rstrip("/").split("/")[-1].split("?")[0]
        if not name.endswith(".py"):
            sys.exit("Plugins are .py files.")
        dest = pdir / name
        if src.startswith(("http://", "https://")):
            if "github.com" in src and "/blob/" in src:
                src = src.replace("github.com", "raw.githubusercontent.com").replace("/blob/", "/")
            from .netssl import urlopen as _sopen
            dest.write_bytes(_sopen(src, timeout=60).read())
        else:
            shutil.copy2(src, dest)
        from .plugins import PluginManager
        PluginManager.save_code(dest, dest.read_bytes().decode("utf-8"))
        compile(dest.read_text(encoding="utf-8"), str(dest), "exec")
        reqs = updater.plugin_requirements(dest)
        if reqs:
            print("Installing requirements:", " ".join(reqs))
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", *reqs], check=False)
        print(f"Installed {dest.name}. It loads the next time Edwin starts (Settings → Plugins & updates → Reload).")
        print("⚠ Plugins run with Edwin's permissions — only install code you trust.")
    elif a.action == "remove":
        p = pdir / f"{a.target.removesuffix('.py')}.py"
        if p.exists():
            p.rename(p.with_suffix(".py.removed"))
            print("Removed (renamed to .removed).")
        else:
            print("No such plugin.")


def cmd_shortcuts(a) -> None:
    from .shortcuts import refresh
    print(refresh(create=a.create))


def cmd_doctor(a) -> None:
    s = load_settings()
    checks = []

    def ok(name, cond, fix=""):
        checks.append((name, cond, fix))
    ok("Python ≥ 3.10", sys.version_info >= (3, 10), "Install Python 3.11+ from python.org")
    for mod, fix in [("anthropic", "pip install anthropic"), ("fastapi", "pip install fastapi"),
                     ("uvicorn", "pip install uvicorn[standard]"), ("httpx", "pip install httpx")]:
        try:
            __import__(mod)
            ok(f"module {mod}", True)
        except ImportError:
            ok(f"module {mod}", False, fix)
    for mod, what in [("edge_tts", "natural voice"), ("faster_whisper", "offline speech recognition"),
                      ("sherpa_onnx", "speaker recognition"), ("playwright", "web browser"), ("bleak", "Bluetooth presence"),
                      ("mcp", "MCP plug-ins"), ("discord", "Discord bot"), ("pystray", "tray icon")]:
        try:
            __import__(mod)
            ok(f"optional {mod} ({what})", True)
        except ImportError:
            ok(f"optional {mod} ({what})", False, f"pip install {mod.replace('_', '-') if mod != 'webview' else 'pywebview'}".replace('pip install discord', 'pip install discord.py'))
    ok("Anthropic API key set", bool(s.anthropic_api_key), "edwin settings set anthropic_api_key sk-ant-…")
    if s.anthropic_api_key:
        try:
            import anthropic
            anthropic.Anthropic(api_key=s.anthropic_api_key).models.list(limit=1)
            ok("API key works", True)
        except Exception as ex:
            ok("API key works", False, str(ex)[:120])
    ok("Home location set", bool(s.city or s.home_lat), "edwin settings set city \"Raleigh\"")
    print()
    for name, cond, fix in checks:
        print(f"  {'✔' if cond else '✘'} {name}" + ("" if cond else f"   → {fix}"))
    print()


def cmd_stop(a) -> None:
    """Stop Edwin processes that belong to this installation (its own .venv), never another copy's."""
    import os
    import psutil
    root = Path(__file__).resolve().parent.parent
    me = os.getpid()
    mine = []
    def inside(path: str) -> bool:
        try:
            return bool(path) and Path(path).resolve().is_relative_to(root)
        except (OSError, ValueError):
            return False
    keep = {me, *(p.pid for p in psutil.Process(me).parents())}     # never this command or what started it
    for pr in psutil.process_iter(["pid", "exe", "cmdline", "cwd"]):
        try:
            args = pr.info["cmdline"] or []
            if pr.info["pid"] in keep or not args or "python" not in Path(args[0]).name.lower():
                continue
            if "-m" not in args or args[args.index("-m") + 1:args.index("-m") + 2] != ["edwin"]:
                continue
            # a Windows venv's pythonw.exe hands off to the main Python: match on the folder it runs in too
            if inside(pr.info["exe"] or "") or inside(pr.info["cwd"] or ""):
                for x in [pr, *pr.children(recursive=True)]:
                    if x.pid not in keep and x not in mine:
                        mine.append(x)
        except psutil.Error:
            continue
    for x in mine:
        try:
            x.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(mine, timeout=8)
    for pr in alive:
        try:
            pr.kill()
        except psutil.Error:
            pass
    n = len(mine)
    print(f"Stopped {n} Edwin process{'es' if n != 1 else ''}." if n else "Edwin wasn't running.")


def cmd_autostart(a) -> None:
    from .tray import _autostart_get, _autostart_set
    if a.state in ("on", "off"):
        _autostart_set(a.state == "on")
    print("Starts at sign-in: " + ("yes" if _autostart_get() else "no"))


def cmd_setup(a) -> None:
    from .setup_wizard import run
    if a.mode == "node":
        run(mode="node", server=a.server, token=None, name=a.name, ble=a.ble)
    else:
        run(mode=a.mode)


def _utf8_output() -> None:
    """Windows consoles and redirected logs default to an old code page that can't hold → ✔ … — printing one used
    to crash whatever was running (an update failed while writing its own error). Use UTF-8, never crash."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main() -> None:
    _utf8_output()
    p = argparse.ArgumentParser(prog="edwin", description="Edwin — your personal J.A.R.V.I.S.")
    sub = p.add_subparsers(dest="cmd")
    sp = sub.add_parser("serve", help="start Edwin (default)")
    sp.add_argument("--host")
    sp.add_argument("--port", type=int)
    sp.add_argument("--open", action="store_true", help="open the HUD in your browser")
    sp.add_argument("--app", action="store_true", help="open the HUD in its own app window (Edge/Chrome)")
    sp.set_defaults(fn=cmd_serve)
    tr = sub.add_parser("tray", help="run Edwin with a system-tray icon that keeps him running (watchdog)")
    tr.add_argument("--open", action="store_true", help="also open the HUD window")
    tr.add_argument("--server", help="only monitor a remote Edwin at this URL (e.g. your Ubuntu server)")
    tr.add_argument("--token", help="access token for --server")
    tr.set_defaults(fn=cmd_tray)
    sub.add_parser("token", help="show the access token / login link").set_defaults(fn=cmd_token)
    ol = sub.add_parser("ollama", help="local AI: edwin ollama recommend | status | pull MODEL | use MODEL")
    ol.add_argument("action", choices=["recommend", "status", "pull", "use"])
    ol.add_argument("model", nargs="?")
    ol.add_argument("--helper")
    ol.add_argument("--mode", choices=["helpers", "smart", "fallback", "local"])
    ol.add_argument("--url")
    ol.set_defaults(fn=cmd_ollama)
    sb = sub.add_parser("standby", help="put Edwin on standby or wake him: edwin standby on|off")
    sb.add_argument("state", nargs="?", choices=["on", "off", "status"], default="status")
    sb.set_defaults(fn=cmd_standby)
    st = sub.add_parser("settings", help="get/set settings")
    st.add_argument("action", choices=["get", "set"])
    st.add_argument("key", nargs="?")
    st.add_argument("value", nargs="?")
    st.set_defaults(fn=cmd_settings)
    it = sub.add_parser("integrations", help="list / enable / disable / info")
    it.add_argument("action", nargs="?", choices=["list", "enable", "disable", "info"])
    it.add_argument("name", nargs="?")
    it.set_defaults(fn=cmd_integrations)
    ap = sub.add_parser("apis", help="public API catalog: verify | search | stats | rebuild")
    ap.add_argument("action", choices=["verify", "search", "stats", "rebuild"])
    ap.add_argument("query", nargs="*")
    ap.add_argument("--concurrency", type=int, default=32)
    ap.set_defaults(fn=cmd_apis)
    pp = sub.add_parser("people", help="list / add / remove people")
    pp.add_argument("action", choices=["list", "add", "remove"])
    pp.add_argument("name", nargs="?")
    pp.add_argument("--role", default="member", choices=["owner", "member", "guest"])
    pp.set_defaults(fn=cmd_people)
    ch = sub.add_parser("chat", help="chat in the terminal (local or remote Edwin)")
    ch.add_argument("--server")
    ch.add_argument("--token")
    ch.add_argument("--session", default="cli")
    ch.set_defaults(fn=cmd_chat)
    se = sub.add_parser("sensor", help="presence sensor for a home PC reporting to a remote Edwin")
    se.add_argument("--server", required=True)
    se.add_argument("--token", required=True)
    se.add_argument("--ble", action="store_true")
    se.add_argument("--interval", type=int, default=20)
    se.set_defaults(fn=cmd_sensor)
    nd = sub.add_parser("node", help="run this computer as an Edwin node (VPN control + presence) for a remote Edwin")
    nd.add_argument("--server", help="main Edwin's address (default: the one saved by `edwin setup --mode node`)")
    nd.add_argument("--token", help="access token (default: the saved one)")
    nd.add_argument("--name", help="e.g. desktop, laptop")
    nd.add_argument("--ble", action="store_true", help="also scan Bluetooth for phones")
    nd.add_argument("--interval", type=int, default=20)
    nd.add_argument("--config", help="path to node.json (default ~/.edwin/node.json)")
    nd.set_defaults(fn=cmd_node)
    up = sub.add_parser("update", help="update Edwin (git, a .zip file, or a .zip URL); backs up first")
    up.add_argument("--zip", help="path to a newer New-Edwin.zip")
    up.add_argument("--url", help="URL of a newer Edwin .zip")
    up.add_argument("--git", help="link this install to a git repository (e.g. https://github.com/you/edwin.git) and update from it")
    up.add_argument("--latest", action="store_true", help="update from git (or the latest GitHub release), ignoring a saved update_source link")
    up.add_argument("--rollback", action="store_true", help="restore the version before the last update")
    up.add_argument("--no-restart", action="store_true")
    up.set_defaults(fn=cmd_update)
    pl = sub.add_parser("plugin", help="plugins: list | new NAME | install FILE_OR_URL | remove NAME")
    pl.add_argument("action", choices=["list", "new", "install", "remove"])
    pl.add_argument("target", nargs="?")
    pl.set_defaults(fn=cmd_plugin)
    sc = sub.add_parser("shortcuts", help="refresh the Edwin desktop/Start-menu shortcut icons")
    sc.add_argument("--create", action="store_true", help="create the shortcuts if they're missing")
    sc.set_defaults(fn=cmd_shortcuts)
    sub.add_parser("doctor", help="check the installation").set_defaults(fn=cmd_doctor)
    sub.add_parser("stop", help="stop this copy's running Edwin (used by the installer before updating)"
                   ).set_defaults(fn=cmd_stop)
    au = sub.add_parser("autostart", help="start Edwin when you sign in (Windows): edwin autostart on|off|status")
    au.add_argument("state", nargs="?", choices=["on", "off", "status"], default="status")
    au.set_defaults(fn=cmd_autostart)
    su = sub.add_parser("setup", help="guided configuration wizard")
    su.add_argument("--mode", choices=["desktop", "server", "node"])
    su.add_argument("--server", help="node mode: main Edwin's address; with it, setup asks nothing "
                                     "(token from EDWIN_NODE_TOKEN, or the saved one)")
    su.add_argument("--name", help="node mode: this computer's name (e.g. laptop)")
    su.add_argument("--ble", action=argparse.BooleanOptionalAction, default=None,
                    help="node mode: scan Bluetooth for phones")
    su.set_defaults(fn=cmd_setup)
    sub.add_parser("node-tray", help="node PCs: run the node with a tray icon that keeps it running (sign-in task)"
                   ).set_defaults(fn=lambda a: __import__("edwin.node_tray", fromlist=["x"]).run_node_tray())
    sub.add_parser("window", help="open Edwin in his own app window (on a node PC: the main Edwin it's linked to)"
                   ).set_defaults(fn=cmd_window)
    nt = sub.add_parser("node-task", help="Windows: start this node at sign-in, as administrator for WireGuard: "
                                          "edwin node-task on|off|status")
    nt.add_argument("state", nargs="?", choices=["on", "off", "status"], default="status")
    nt.set_defaults(fn=cmd_node_task)
    a = p.parse_args()
    if not a.cmd:
        a = p.parse_args(["tray", "--open"] if sys.platform in ("win32", "darwin") else ["serve", "--open"])
    a.fn(a)


if __name__ == "__main__":
    main()
