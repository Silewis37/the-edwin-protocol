"""Find and launch applications and games on this computer.

Windows sources: Start Menu shortcuts (.lnk/.url), Get-StartApps (Store + installed apps), Steam libraries,
Epic Games manifests. macOS: .app bundles + Steam. Linux: .desktop entries + Steam.

Only apps found by this scan can be launched — never arbitrary commands. On Windows, launches go through
explorer.exe so apps start as you (not elevated), even if Edwin/the node runs as administrator.
"""
from __future__ import annotations

import difflib
import json
import os
import platform
import re
import subprocess
import time
from pathlib import Path

SYSTEM = platform.system()
CACHE = Path.home() / ".edwin" / "apps.json"
MAX_AGE = 12 * 3600
SKIP = re.compile(r"\b(uninstall|uninstaller|readme|read me|help|manual|documentation|website|web site|release notes|"
                  r"license|changelog|support|setup|repair|crash ?report|redistributable|redist|runtime)\b", re.I)
STEAM_SKIP = re.compile(r"(steamworks common|redistributable|proton|steam linux runtime|steamvr|soundtrack|dedicated server)", re.I)
ALIASES = {  # spoken names → app names
    "phasmo": "phasmophobia", "cod": "call of duty", "gta": "grand theft auto", "vs code": "visual studio code",
    "vscode": "visual studio code", "word": "microsoft word", "excel": "microsoft excel", "powerpoint": "microsoft powerpoint",
    "outlook": "microsoft outlook", "teams": "microsoft teams", "chrome": "google chrome", "edge": "microsoft edge",
    "file explorer": "explorer", "calculator": "calculator", "notepad": "notepad", "spotify": "spotify",
    "minecraft": "minecraft launcher", "league": "league of legends", "rl": "rocket league", "cs2": "counter-strike 2",
}


def norm(s: str) -> str:
    s = s.lower().replace("®", "").replace("™", "").replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# ── scanners ────────────────────────────────────────────────────────
def _steam_roots() -> list[Path]:
    roots = []
    if SYSTEM == "Windows":
        try:
            import winreg
            for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                              (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        for name in ("SteamPath", "InstallPath"):
                            try:
                                roots.append(Path(winreg.QueryValueEx(k, name)[0]))
                            except OSError:
                                pass
                except OSError:
                    pass
        except ImportError:
            pass
        roots.append(Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Steam")
    elif SYSTEM == "Darwin":
        roots.append(Path.home() / "Library/Application Support/Steam")
    else:
        roots += [Path.home() / ".steam/steam", Path.home() / ".local/share/Steam",
                  Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    seen, out = set(), []
    for r in roots:
        try:
            rp = r.resolve()
        except Exception:
            continue
        if rp.exists() and rp not in seen:
            seen.add(rp)
            out.append(rp)
    return out


def scan_steam(roots: list[Path] | None = None) -> list[dict]:
    apps, libs = [], []
    for root in roots if roots is not None else _steam_roots():
        libs.append(root / "steamapps")
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                libs.append(Path(p.replace("\\\\", "\\")) / "steamapps")
    seen = set()
    for lib in libs:
        if not lib.exists():
            continue
        for acf in lib.glob("appmanifest_*.acf"):
            t = acf.read_text(encoding="utf-8", errors="ignore")
            aid = re.search(r'"appid"\s+"(\d+)"', t)
            name = re.search(r'"name"\s+"([^"]+)"', t)
            if not aid or not name or aid.group(1) in seen or STEAM_SKIP.search(name.group(1)):
                continue
            seen.add(aid.group(1))
            apps.append({"name": name.group(1), "kind": "steam game", "target": f"steam://rungameid/{aid.group(1)}",
                         "source": "Steam"})
    return apps


def scan_epic() -> list[dict]:
    d = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    out = []
    if SYSTEM != "Windows" or not d.exists():
        return out
    for f in d.glob("*.item"):
        try:
            j = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
            ns, iid, an = j.get("CatalogNamespace"), j.get("CatalogItemId"), j.get("AppName")
            if ns and iid and an and j.get("DisplayName"):
                out.append({"name": j["DisplayName"], "kind": "epic game", "source": "Epic Games",
                            "target": f"com.epicgames.launcher://apps/{ns}%3A{iid}%3A{an}?action=launch&silent=true"})
        except Exception:
            continue
    return out


def scan_windows_start_menu(dirs: list[Path] | None = None) -> list[dict]:
    if dirs is None:
        dirs = [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
                Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                Path.home() / "Desktop", Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    out = []
    for d in dirs:
        if not d or not d.exists():
            continue
        for f in list(d.rglob("*.lnk")) + list(d.rglob("*.url")):
            name = f.stem
            if SKIP.search(name):
                continue
            target = str(f)
            kind = "app"
            if f.suffix.lower() == ".url":
                try:
                    m = re.search(r"^URL=(.+)$", f.read_text(encoding="utf-8", errors="ignore"), re.M)
                    if m:
                        url = m.group(1).strip()
                        if url.startswith(("http://", "https://")):
                            continue  # plain website links aren't apps
                        target = url
                        kind = "steam game" if url.startswith("steam://") else "game" if "epicgames" in url else "app"
                except Exception:
                    pass
            out.append({"name": name, "kind": kind, "target": target, "source": "Start menu" if "Start Menu" in str(f) else "Desktop"})
    return out


def scan_windows_startapps() -> list[dict]:
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
                           capture_output=True, text=True, timeout=40, creationflags=0x08000000)
        data = json.loads(r.stdout or "[]")
        if isinstance(data, dict):
            data = [data]
        return [{"name": a["Name"], "kind": "app", "target": f"shell:AppsFolder\\{a['AppID']}", "source": "Windows"}
                for a in data if a.get("Name") and a.get("AppID") and not SKIP.search(a["Name"])
                and not str(a["AppID"]).startswith(("http://", "https://"))]
    except Exception:
        return []


def scan_mac() -> list[dict]:
    out = []
    for d in (Path("/Applications"), Path.home() / "Applications", Path("/System/Applications"),
              Path("/System/Applications/Utilities"), Path("/Applications/Utilities")):
        if d.exists():
            for app in d.glob("*.app"):
                out.append({"name": app.stem, "kind": "app", "target": str(app), "source": "Applications"})
    return out


def scan_linux(dirs: list[Path] | None = None) -> list[dict]:
    if dirs is None:
        dirs = [Path("/usr/share/applications"), Path("/usr/local/share/applications"),
                Path.home() / ".local/share/applications", Path("/var/lib/flatpak/exports/share/applications"),
                Path.home() / ".local/share/flatpak/exports/share/applications", Path("/var/lib/snapd/desktop/applications")]
    out = []
    for d in dirs:
        if not d.exists():
            continue
        for f in d.glob("*.desktop"):
            t = f.read_text(encoding="utf-8", errors="ignore")
            entry = t.split("[Desktop Action")[0]
            if re.search(r"^NoDisplay=true", entry, re.M) or re.search(r"^Type=(?!Application)", entry, re.M):
                continue
            m = re.search(r"^Name=(.+)$", entry, re.M)
            if not m or SKIP.search(m.group(1)):
                continue
            url = re.search(r"^Exec=steam steam://rungameid/(\d+)", entry, re.M)
            out.append({"name": m.group(1).strip(), "kind": "steam game" if url else "app",
                        "target": f"steam://rungameid/{url.group(1)}" if url else f.stem, "source": "Applications"})
    return out


def build_index() -> list[dict]:
    apps: list[dict] = []
    if SYSTEM == "Windows":
        apps += scan_steam() + scan_epic() + scan_windows_startapps() + scan_windows_start_menu()
    elif SYSTEM == "Darwin":
        apps += scan_steam() + scan_mac()
    else:
        apps += scan_steam() + scan_linux()
    # de-duplicate by name; prefer game launchers (steam/epic) > Windows app ids > shortcuts
    rank = {"steam game": 0, "epic game": 0, "game": 1, "app": 2}
    best: dict[str, dict] = {}
    for a in apps:
        k = norm(a["name"])
        if not k:
            continue
        if k not in best or rank.get(a["kind"], 3) < rank.get(best[k]["kind"], 3) or (
                a["target"].startswith("shell:AppsFolder") and best[k]["kind"] == "app"
                and not best[k]["target"].startswith("shell:")):
            best[k] = a
    return sorted(best.values(), key=lambda a: a["name"].lower())


class AppIndex:
    def __init__(self, cache: Path = CACHE):
        self.cache = cache
        self.apps: list[dict] = []
        self.scanned = 0.0

    def load(self, force: bool = False) -> list[dict]:
        if not force and not self.apps and self.cache.exists():
            try:
                d = json.loads(self.cache.read_text(encoding="utf-8"))
                self.apps, self.scanned = d["apps"], d["ts"]
            except Exception:
                pass
        if force or not self.apps or time.time() - self.scanned > MAX_AGE:
            self.apps = build_index()
            self.scanned = time.time()
            try:
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                self.cache.write_text(json.dumps({"ts": self.scanned, "apps": self.apps}), encoding="utf-8")
            except Exception:
                pass
        return self.apps

    def search(self, query: str, limit: int = 8) -> list[tuple[float, dict]]:
        apps = self.load()
        q = norm(query)
        q = norm(ALIASES.get(q, q))
        q = re.sub(r"^(the|my|game|app|application) ", "", q)
        if not q:
            return []
        qw = set(q.split())
        scored = []
        for a in apps:
            n = norm(a["name"])
            if n == q:
                s = 1.0
            elif n.startswith(q + " ") or n.startswith(q):
                s = 0.93 - min(len(n) - len(q), 30) * 0.004
            elif f" {q} " in f" {n} ":
                s = 0.86 - min(len(n) - len(q), 30) * 0.004
            elif qw and qw <= set(n.split()):
                s = 0.8
            else:
                s = difflib.SequenceMatcher(None, q, n).ratio() * 0.85
                initials = "".join(w[0] for w in n.split() if w)
                if q.replace(" ", "") == initials and len(initials) >= 2:
                    s = max(s, 0.82)
            if a["kind"] in ("steam game", "epic game") and s > 0.5:
                s += 0.01
            if s >= 0.55:
                scored.append((round(s, 3), a))
        scored.sort(key=lambda x: -x[0])
        return scored[:limit]

    def resolve(self, query: str) -> tuple[dict | None, list[dict]]:
        """(best app or None if ambiguous/none, alternatives)."""
        res = self.search(query)
        if not res:
            return None, []
        if len(res) == 1 or res[0][0] >= 0.99 or res[0][0] - res[1][0] >= 0.06:
            return res[0][1], [a for _, a in res[1:4]]
        return None, [a for _, a in res[:6]]


def launch(app: dict) -> tuple[bool, str]:
    t = app["target"]
    try:
        if SYSTEM == "Windows":
            subprocess.Popen(["explorer.exe", t], creationflags=0x08000000)
        elif SYSTEM == "Darwin":
            subprocess.Popen(["open", t] if not t.endswith(".app") else ["open", "-a", t])
        else:
            if t.startswith("steam://"):
                subprocess.Popen(["xdg-open", t], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                cmd = ["gtk-launch", t] if _which("gtk-launch") else ["xdg-open", t]
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True, f"Launching {app['name']}" + (" (via Steam)" if t.startswith("steam://") else "")
    except Exception as ex:
        return False, f"Couldn't launch {app['name']}: {ex}"


def _which(n: str) -> bool:
    import shutil
    return shutil.which(n) is not None


PROTECTED = {"explorer.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe",
             "system", "smss.exe", "wininit.exe", "fontdrvhost.exe", "finder", "loginwindow", "windowserver",
             "systemd", "init", "kernel_task", "launchd"}


def find_processes(query: str) -> list[dict]:
    import psutil
    q = norm(ALIASES.get(norm(query), query)).replace(" ", "")
    if len(q) < 3:
        return []
    me = os.getpid()
    out = []
    for p in psutil.process_iter(["pid", "name", "exe", "username"]):
        try:
            name = (p.info["name"] or "")
            if p.info["pid"] in (0, 4, me) or name.lower() in PROTECTED or "python" in name.lower():
                continue
            hay = norm(name).replace(" ", "") + " " + norm(Path(p.info["exe"] or "").parent.name).replace(" ", "")
            if q in hay:
                out.append({"pid": p.info["pid"], "name": name})
        except Exception:
            continue
    return out[:20]


def close(query: str) -> tuple[bool, str]:
    import psutil
    procs = find_processes(query)
    if not procs:
        return False, f"Nothing called '{query}' seems to be running."
    for pr in procs:
        try:
            psutil.Process(pr["pid"]).terminate()
        except Exception:
            pass
    time.sleep(3)
    for pr in procs:
        try:
            p = psutil.Process(pr["pid"])
            if p.is_running():
                p.kill()
        except Exception:
            pass
    names = sorted({p["name"] for p in procs})
    return True, f"Closed {', '.join(names)}."


def handle(action: str, args: dict, index: AppIndex) -> dict:
    if action == "rescan":
        apps = index.load(force=True)
        return {"ok": True, "count": len(apps)}
    if action == "list":
        apps = index.load()
        q = norm(args.get("query", ""))
        kind = args.get("kind", "")
        rows = [a for a in apps if (not q or q in norm(a["name"])) and (not kind or kind in a["kind"])]
        return {"ok": True, "count": len(rows), "apps": [{"name": a["name"], "kind": a["kind"], "source": a["source"]}
                                                         for a in rows[:300]]}
    if action == "search":
        return {"ok": True, "results": [{"name": a["name"], "kind": a["kind"], "score": s}
                                        for s, a in index.search(args.get("query", ""))]}
    if action == "launch":
        app, alts = index.resolve(args.get("name", ""))
        if app is None and not alts:
            index.load(force=True)       # maybe newly installed
            app, alts = index.resolve(args.get("name", ""))
        if app is None:
            return {"ok": False, "error": "Not sure which app you mean." if alts else
                    f"I couldn't find '{args.get('name')}' on this computer.",
                    "did_you_mean": [a["name"] for a in alts]}
        ok, msg = launch(app)
        return {"ok": ok, "message": msg, "app": app["name"], "kind": app["kind"],
                "other_matches": [a["name"] for a in alts]}
    if action == "close":
        ok, msg = close(args.get("name", ""))
        return {"ok": ok, "message": msg}
    if action == "running":
        procs = find_processes(args.get("name", ""))
        return {"ok": True, "running": bool(procs), "processes": procs}
    return {"ok": False, "error": f"unknown apps action {action}"}
