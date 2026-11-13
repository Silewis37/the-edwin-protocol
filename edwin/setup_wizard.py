"""Interactive first-run setup (called by the installers, or `edwin setup`)."""
from __future__ import annotations

import getpass
import json
import os
import platform
import re
import socket
import sys
from pathlib import Path

from .config import load_settings, update_settings

# (pythonw — the node's shortcut and sign-in task — has no console: sys.stdout is None there)
_tty = sys.stdout is not None and sys.stdout.isatty()
C = "\033[96m" if _tty and (os.name != "nt" or os.environ.get("WT_SESSION")) else ""
R = "\033[0m" if C else ""


def ask(q: str, default: str = "", secret: bool = False) -> str:
    sfx = f" [{default}]" if default and not secret else ""
    try:
        v = (getpass.getpass if secret else input)(f"{C}?{R} {q}{sfx}: ").strip()
    except EOFError:
        v = ""
    return v or default


def yes(q: str, default: bool = True) -> bool:
    v = ask(q + (" (Y/n)" if default else " (y/N)"), "").lower()
    return default if not v else v.startswith("y")


def check_key(key: str) -> tuple[bool, str]:
    try:
        import anthropic
        anthropic.Anthropic(api_key=key).models.list(limit=1)
        return True, ""
    except Exception as ex:
        return False, str(ex)[:200]


def local_tz() -> str:
    try:
        import tzlocal  # type: ignore
        return str(tzlocal.get_localzone())
    except Exception:
        pass
    if platform.system() != "Windows":
        p = Path("/etc/localtime")
        if p.is_symlink():
            return str(p.resolve()).split("zoneinfo/")[-1]
    return ""


def run(mode: str | None = None, **node_args) -> None:
    s = load_settings()
    print(f"\n{C}━━ Edwin setup ━━{R}\n")
    if not mode:
        print("  1) Desktop  — Edwin runs on this computer (voice, HUD, desktop shortcut)")
        print("  2) Server   — always-on Edwin you reach from your computer/phone")
        print("  3) Node     — this computer lets a remote Edwin control its VPN and see your phones")
        mode = {"1": "desktop", "2": "server", "3": "node"}.get(ask("Choose 1, 2 or 3", "1"), "desktop")

    if mode == "node":
        return setup_node(**node_args)

    changes: dict = {}
    print(f"\n{C}Claude API key{R}  (platform.claude.com → API keys; starts with sk-ant-)")
    print("  A claude.ai subscription can't be used here — the API is billed separately, pay as you go.")
    while True:
        key = ask("Paste your Anthropic API key (Enter to skip for now)", secret=True)
        if not key:
            print("  Skipped — add it later in the HUD: Settings → General.")
            break
        ok, err = check_key(key)
        if ok:
            changes["anthropic_api_key"] = key
            print("  ✔ Key works.")
            break
        print(f"  ✘ That key didn't work: {err}")
        if not yes("Try again?"):
            break

    print(f"\n{C}About you{R}")
    changes["owner_name"] = ask("Your first name", s.owner_name)
    changes["honorific"] = ask("How should Edwin address you? (sir, ma'am, boss, your name…)", s.honorific or "sir")
    changes["city"] = ask("Home city (for weather & presence)", s.city)
    changes["region"] = ask("State / region", s.region)
    changes["country"] = ask("Country code", s.country or "US").upper()[:2]
    changes["timezone"] = ask("Time zone (IANA, e.g. America/New_York)", s.timezone or local_tz())
    changes["units"] = "metric" if ask("Units: imperial or metric", s.units).lower().startswith("m") else "imperial"

    if mode == "server":
        print(f"\n{C}Server{R}")
        changes["host"] = "0.0.0.0"
        changes["port"] = int(ask("Port", str(s.port)))
        dom = ask("Public https URL you'll use (e.g. https://edwin.mydomain.com) — blank if not yet", s.public_base_url)
        changes["public_base_url"] = dom.rstrip("/")
        changes["presence_lan_scan"] = False
    else:
        changes["host"] = "127.0.0.1"
        print(f"\n{C}Voice{R}")
        changes["whisper_model"] = "small.en" if yes("Is this a fast computer (recent CPU or NVIDIA GPU)?", False) else "base.en"
        changes["presence_ble_scan"] = yes("Use Bluetooth to sense how close your phone is?", False)
        if yes("Allow Edwin to switch VPNs on this computer? (you'll list them in node.json)", False):
            changes["node_name"] = ask("Name for this computer", socket.gethostname().split(".")[0].lower())
            write_node_template(changes["node_name"])
    update_settings(changes)
    s = load_settings()
    print(f"\n{C}All set.{R}")
    print(f"  Access token (keep it private): {s.auth_token}")
    if mode == "server":
        print(f"  Remote login link: {(s.public_base_url or 'http://<server-ip>:' + str(s.port))}/?token={s.auth_token}")
        print("  Microphones only work over https — see INSTALL.md → HTTPS (Caddy or Tailscale, both free).")
    else:
        print("  Start Edwin with the desktop shortcut, or run:  edwin")
    print("  Then open Settings in the HUD → People & voices to train your voice.\n")


def write_node_template(name: str) -> Path:
    p = Path.home() / ".edwin" / "node.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        vpn = []
        if platform.system() == "Windows":
            vpn = [{"name": "home", "type": "wireguard", "config": "C:/VPN/home.conf"},
                   {"name": "proton-us", "type": "wireguard", "config": "C:/VPN/proton-US-NY-1.conf", "group": "proton"}]
        elif platform.system() == "Darwin":
            vpn = [{"name": "home", "type": "wireguard", "tunnel": "home"}]
        else:
            vpn = [{"name": "home", "type": "wireguard", "config": "/etc/wireguard/home.conf"}]
        p.write_text(json.dumps({"name": name, "vpn": vpn}, indent=2), encoding="utf-8")
        print(f"  Created {p} — edit the VPN profile paths to match your setup (INSTALL.md → VPN).")
    return p


NODE_RUN = Path.home() / ".edwin" / "node-run.json"


def load_node_run() -> dict:
    """The node's saved connection (server, token, name, ble), or {} if this computer isn't a node yet."""
    try:
        return json.loads(NODE_RUN.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_node(server: str, token: str, name: str, ble: bool) -> Path:
    """Write node.json (VPN profiles, kept if it exists) and node-run.json (how to reach the main Edwin)."""
    server = server.strip().rstrip("/")
    if not server.startswith(("http://", "https://")):
        # Tailscale names only answer on https; a bare LAN address (192.168.1.20:8750) is plain http
        server = ("https://" if ".ts.net" in server or ":" not in server and not server[:1].isdigit() else "http://") + server
    name = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-") or socket.gethostname().split(".")[0].lower()
    p = write_node_template(name)
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        cfg = {"vpn": []}
    cfg["name"] = name
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    NODE_RUN.parent.mkdir(parents=True, exist_ok=True)
    NODE_RUN.write_text(json.dumps({"server": server, "token": token, "name": name, "ble": ble}), encoding="utf-8")
    try:
        os.chmod(NODE_RUN, 0o600)
    except Exception:
        pass
    return NODE_RUN


def setup_node(server: str | None = None, token: str | None = None, name: str | None = None,
               ble: bool | None = None) -> None:
    """Interactive, or non-interactive when `server` is given (the Windows Setup.exe passes everything; the token
    comes from the EDWIN_NODE_TOKEN environment variable so it never shows in a process list). Values left out keep
    what this computer already had, so re-running Setup to update a node doesn't need the token again."""
    old = load_node_run()
    token = token or os.environ.get("EDWIN_NODE_TOKEN", "")
    if server:
        token = token or old.get("token", "")
        if not token:
            sys.exit("✘ No access token: run `edwin token` on your main Edwin and pass it.")
        name = name or old.get("name") or socket.gethostname().split(".")[0].lower()
        ble = old.get("ble", True) if ble is None else ble
        save_node(server, token, name, ble)
        print(f"  ✔ This computer is the node '{name}' for {server.rstrip('/')}"
              f" (Bluetooth {'on' if ble else 'off'}).")
        return
    print(f"\n{C}Edwin node{R}  — connects this computer to your main Edwin (a desktop or a server).")
    server = ask("Main Edwin's address (e.g. https://desktop.tailnet.ts.net or http://192.168.1.20:8750)",
                 old.get("server", ""))
    token = ask("Access token (run `edwin token` on the main Edwin" + (", Enter keeps the saved one)" if old.get("token") else ")"),
                secret=True) or old.get("token", "")
    name = ask("Name for this computer", old.get("name") or socket.gethostname().split(".")[0].lower())
    ble = yes("Scan Bluetooth for your phones from this computer?", old.get("ble", True))
    save_node(server, token, name, ble)
    print(f"\n  Saved. Start the node with:  edwin node   (it reads {NODE_RUN})")
    print("  The installer also starts it automatically at login.\n")

if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else None)
