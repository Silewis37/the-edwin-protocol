"""Updating Edwin safely: back up → get the new code (git pull, a .zip file, or a .zip URL) → reinstall
dependencies → restart. Your data/ folder (settings, memories, voiceprints, plugins) is never touched.
`edwin update --rollback` restores the previous version from the automatic backup."""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import __version__, netssl

ROOT = Path(__file__).resolve().parent.parent
KEEP = {"data", ".venv", ".env", ".git", "Edwin.exe"}          # never overwritten or deleted
REPO = "Silewis37/the-edwin-protocol"      # the (private) code repository
# Public copy of every release (installers + The-EDWIN-Protocol-Update.zip), published by the release workflow.
# Installed copies update from here with no GitHub sign-in; the private repository + token is the fallback.
PUBLIC_REPO = "Silewis37/the-edwin-protocol-releases"
UPDATE_ASSET = "The-EDWIN-Protocol-Update.zip"
CODE_ITEMS = ["edwin", "scripts", "tests", "deploy", "requirements.txt", "pyproject.toml", "README.md", "INSTALL.md",
              "INTEGRATIONS.md", "JARVIS_RESEARCH.md", "PLUGINS.md", "LOCAL_AI.md", "examples", "Install-Edwin.bat", "Install-Edwin.command", "install.sh",
              "Start-Edwin.bat", "Dockerfile", "docker-compose.yml", "node.json.example", ".env.example"]


def say(msg: str) -> None:
    """One line for the update log. Never raises: a character the log can't hold is replaced, not fatal."""
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode(), flush=True)


# Progress markers read by the HUD's "Edwin is updating" screen (GET /api/update/status).
STEPS = [("backup", "Backing up the current version"), ("fetch", "Downloading the new version"),
         ("libs", "Updating libraries"), ("plugins", "Updating plugin libraries"), ("engine", "Refreshing the browser engine"),
         ("icons", "Refreshing shortcuts and icons"), ("restart", "Restarting Edwin")]


def step(key: str) -> None:
    say(f"@@STEP {key}")


def backups_dir() -> Path:
    from .config import get_settings
    d = get_settings().data_path / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup() -> Path:
    out = backups_dir() / f"edwin-{__version__}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in CODE_ITEMS:
            p = ROOT / item
            if p.is_file():
                z.write(p, item)
            elif p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file() and "__pycache__" not in f.parts:
                        z.write(f, f.relative_to(ROOT).as_posix())
    # keep the newest 5
    for old in sorted(backups_dir().glob("edwin-*.zip"))[:-5]:
        old.unlink(missing_ok=True)
    return out


def _apply_zip(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        # the zip may contain a top folder ("New Edwin/…") or the files directly
        top = ""
        if names and all(n.split("/")[0] == names[0].split("/")[0] for n in names) and "/" in names[0]:
            first = names[0].split("/")[0]
            if not (first == "edwin" or first in CODE_ITEMS):
                top = first + "/"
        if not any(n == f"{top}edwin/__init__.py" for n in names):
            raise RuntimeError("That zip doesn't look like an Edwin release (no edwin/__init__.py).")
        tmp = Path(tempfile.mkdtemp(prefix="edwin-update-"))
        z.extractall(tmp)
    src = tmp / top.rstrip("/") if top else tmp
    # replace the edwin package wholesale (removes deleted files), overlay everything else
    for item in src.iterdir():
        if item.name in KEEP:
            continue
        dest = ROOT / item.name
        if item.is_dir():
            if item.name == "edwin" and dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)
    shutil.rmtree(tmp, ignore_errors=True)


def _git(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    """git in Edwin's folder. Never waits for a typed password (Edwin runs in the background, nobody would see the
    prompt) — a sign-in problem fails at once and the updater falls back to GitHub Releases."""
    import os
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, env=env,
                              timeout=timeout, **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 1, "", "git timed out talking to GitHub")
    except OSError as ex:
        return subprocess.CompletedProcess(args, 1, "", str(ex))


def _short(text: str, n: int = 200) -> str:
    t = " ".join((text or "").split())
    return t[-n:] or "no details"


def link_git(url: str, branch: str = "main") -> str:
    """Turn a zip install into a git checkout of `url` (your private GitHub repo). Data/.venv are kept."""
    if not shutil.which("git"):
        raise RuntimeError("git isn't installed. Windows: winget install Git.Git  ·  Ubuntu: sudo apt install git")
    if not (ROOT / ".git").exists():
        _git("init", "-q")
    remotes = _git("remote").stdout.split()
    _git("remote", "set-url" if "origin" in remotes else "add", "origin", url)
    f = _git("fetch", "origin", branch)
    if f.returncode != 0:
        raise RuntimeError("Couldn't download from GitHub:\n" + f.stderr.strip() +
                           "\n(For a private repo, sign in once — see PLUGINS.md → GitHub.)")
    r = _git("checkout", "-B", branch, "--force", f"origin/{branch}")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    _git("branch", "--set-upstream-to", f"origin/{branch}", branch)
    return f"linked to {url} ({branch})"


def fetch(source: str | None) -> str:
    """Bring in new code. Returns a description of what happened."""
    if source and (source.endswith(".git") or source.startswith("git@") or
                   (source.startswith("https://github.com/") and not source.endswith(".zip"))):
        return link_git(source)
    if source and source.lower().endswith(".zip") and Path(source).exists():
        _apply_zip(Path(source).read_bytes())
        return f"installed from {source}"
    if source and source.startswith(("http://", "https://")):
        say(f"Downloading {source} …")
        with netssl.urlopen(source, timeout=120) as r:
            _apply_zip(r.read())
        return f"installed from {source}"
    if (ROOT / ".git").exists() and shutil.which("git"):
        fe = _git("fetch", "origin")
        branch = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
        if fe.returncode != 0:
            if branch != "main":
                raise RuntimeError("Couldn't reach GitHub with git:\n" + fe.stderr.strip())
            # git can't sign in / connect: install the latest release's code instead (the next git update, once
            # git works again, simply lines the folder back up with main)
            try:
                return _fetch_release() + " — git couldn't reach GitHub, so the release download was used"
            except Exception as ex:
                raise RuntimeError(f"Couldn't reach GitHub with git:\n{_short(fe.stderr, 400)}\n\nThe release "
                                   f"download didn't work either: {ex}") from None
        if branch != "main":
            return _update_dev(branch)
        # main is managed by Edwin's updater, so local edits to tracked files are replaced (data/ is untracked)
        out = _git("reset", "--hard", f"origin/{branch}")
        if out.returncode != 0:
            raise RuntimeError("git update failed:\n" + out.stderr.strip())
        return out.stdout.strip() or "updated from git"
    if not source:
        try:
            return _fetch_release()            # Setup.exe / .deb / .run / zip installs: the latest GitHub release
        except PermissionError as ex:
            raise RuntimeError(str(ex)) from None
    raise RuntimeError("No update source. Use one of:\n"
                       "  edwin update --zip path/to/New-Edwin.zip\n"
                       "  edwin update --url https://…/edwin.zip   (or set update_source in settings)\n"
                       "  put Edwin in a git repository and run edwin update")


def _update_dev(branch: str) -> str:
    """A copy on another branch (e.g. 'development') is one you program yourself: never overwrite your work.
    Uncommitted changes stop the update; otherwise only a fast-forward to GitHub's version of the branch."""
    dirty = _git("status", "--porcelain", "--untracked-files=no").stdout.strip()
    if dirty:
        raise RuntimeError(f"You have uncommitted changes on '{branch}', so Edwin won't update over them.\n"
                           "Commit them (git add -A; git commit -m \"...\") or stash them, then update again.\n"
                           + "\n".join("  " + ln for ln in dirty.splitlines()[:12]))
    if _git("rev-parse", "--verify", "-q", f"origin/{branch}").returncode != 0:
        return f"'{branch}' isn't on GitHub yet — nothing to update (push it with: git push -u origin {branch})."
    out = _git("merge", "--ff-only", f"origin/{branch}")
    if out.returncode != 0:
        raise RuntimeError(f"Your '{branch}' and GitHub's have both changed. Combine them yourself:\n"
                           f"  git pull origin {branch}     (then fix any conflicts and commit)")
    return out.stdout.strip() or f"updated {branch} from git"


def reinstall(node: bool = False) -> None:
    py = sys.executable
    step("libs")
    say("Updating libraries …")
    subprocess.run([py, "-m", "pip", "install", "-q", "-e", str(ROOT)], check=False)
    if node:
        # a node PC only needs Edwin's own package plus websockets and Bluetooth: no voice engines, browser engine
        # or HUD shortcuts (its shortcut opens the main Edwin's window and must stay that way)
        subprocess.run([py, "-m", "pip", "install", "-q", "websockets", "bleak", "pystray>=0.19", "Pillow>=10.0"],
                       check=False)
        return
    req = ROOT / "requirements.txt"
    if req.exists():
        subprocess.run([py, "-m", "pip", "install", "-q", "-r", str(req)], check=False)
    from .config import get_settings
    plugins = get_settings().data_path / "plugins"
    step("plugins")
    for p in plugins.glob("*.py") if plugins.exists() else []:
        reqs = plugin_requirements(p)
        if reqs:
            subprocess.run([py, "-m", "pip", "install", "-q", *reqs], check=False)
    step("engine")
    try:
        import playwright  # noqa: F401
        subprocess.run([py, "-m", "playwright", "install", "chromium"], check=False, capture_output=True)
    except ImportError:
        pass
    step("icons")
    # refresh shortcut icons (runs the NEW code, so icon changes arrive with updates)
    subprocess.run([py, "-c", "from edwin.shortcuts import refresh; print(refresh())"], check=False, cwd=str(ROOT))


def restart_service() -> str:
    """Restart whichever way Edwin is being run as a service."""
    if sys.platform.startswith("linux") and shutil.which("systemctl"):
        for cmd in (["sudo", "-n", "systemctl", "restart", "edwin"], ["systemctl", "--user", "restart", "edwin"]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode == 0:
                return "restarted the edwin service"
    if sys.platform == "darwin":
        plist = Path.home() / "Library/LaunchAgents/com.edwin.assistant.plist"
        if plist.exists():
            subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/com.edwin.assistant"], check=False)
            return "restarted the Edwin login agent"
    if os.name == "nt":
        for task in ("Edwin Server", "Edwin"):
            if subprocess.run(["schtasks", "/Query", "/TN", task], capture_output=True).returncode == 0:
                subprocess.run(["schtasks", "/End", "/TN", task], capture_output=True)
                subprocess.run(["schtasks", "/Run", "/TN", task], capture_output=True)
                return f"restarted the '{task}' task"
    # Running under the tray watchdog (or any supervisor): ask Edwin to exit; the watchdog starts the new code.
    try:
        from .config import get_settings
        st = get_settings()
        req = urllib.request.Request(f"http://127.0.0.1:{st.port}/api/shutdown", data=b"{}", method="POST",
                                     headers={"Authorization": f"Bearer {st.auth_token}", "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5)
        return "Edwin is restarting with the new version"
    except Exception:
        pass
    return "restart Edwin to finish (right-click the tray icon → Restart Edwin, or close and reopen him)"


class UpdateLock:
    """One update at a time on this PC (a node's service and its window can both decide to update)."""
    def __init__(self, stale: float = 900):
        self.path = Path.home() / ".edwin" / "update.lock"
        self.stale = stale
        self.held = False

    def __enter__(self) -> "UpdateLock":
        import time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if time.time() - self.path.stat().st_mtime > self.stale:
                self.path.unlink()
        except OSError:
            pass
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            self.held = True
        except FileExistsError:
            self.held = False
        return self

    def __exit__(self, *exc) -> None:
        if self.held:
            try:
                self.path.unlink()
            except OSError:
                pass


def update_node() -> str:
    """Update a node PC to the newest release (light: no voice/browser engines). Raises if another update runs."""
    with UpdateLock() as lock:
        if not lock.held:
            raise RuntimeError("This PC is already updating Edwin. Try again in a minute.")
        return update(latest=True, restart=False, node=True)


def update(source: str | None = None, restart: bool = True, latest: bool = False, node: bool = False) -> str:
    """latest=True: git pull (or the newest GitHub release) even if a .zip link is saved in update_source.
    node=True: a node PC's light update (see reinstall)."""
    from .config import get_settings
    source = source or (None if latest else get_settings().update_source) or None
    old = __version__
    say(f"@@PID {os.getpid()}")
    try:
        step("backup")
        b = backup()
        say(f"@@BACKUP {b}")
        say(f"Backed up the current version to {b}")
        step("fetch")
        try:
            what = fetch(source)
        except Exception:
            say("Update failed — nothing was changed.")
            raise
        reinstall(node=node)
        new = _read_version()
        msg = f"Edwin {old} → {new} ({what})."
        say(f"@@DONE {new}")
    except Exception as ex:
        say(f"@@FAIL {(str(ex).splitlines()[0].rstrip(':') + '.') if str(ex) else type(ex).__name__}")
        raise
    if restart:
        step("restart")
        msg += " " + restart_service()
    return msg


def rollback() -> str:
    zips = sorted(backups_dir().glob("edwin-*.zip"))
    if not zips:
        raise RuntimeError("No backups found.")
    say(f"@@PID {os.getpid()}")
    try:
        step("fetch")
        _apply_zip_from_backup(zips[-1])
        reinstall()
        say(f"@@DONE {_read_version()}")
    except Exception as ex:
        say(f"@@FAIL {ex}")
        raise
    step("restart")
    return f"Restored {zips[-1].name}. " + restart_service()


def _apply_zip_from_backup(path: Path) -> None:
    data = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if "edwin/__init__.py" not in z.namelist():
            raise RuntimeError("Backup is damaged.")
    _apply_zip(data)


def _read_version() -> str:
    txt = (ROOT / "edwin" / "__init__.py").read_text(encoding="utf-8")
    import re
    m = re.search(r'__version__\s*=\s*"([^"]+)"', txt)
    return m.group(1) if m else "?"


def _vkey(v: str) -> tuple:
    import re
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def check() -> dict:
    """Is a newer version waiting? Compares this copy with the latest in its GitHub repository (nothing is changed).
    Returns {"available", "current", "latest", "changes": [short descriptions]} or {"error": ...}."""
    import re
    cur = _read_version()
    if not ((ROOT / ".git").exists() and shutil.which("git")):
        return _check_release(cur)
    fe = _git("fetch", "-q", "origin")
    if fe.returncode != 0:
        # git couldn't sign in / connect (private repo, certificates, proxy…): ask GitHub Releases instead
        rel = _check_release(cur)
        if not rel.get("error"):
            return {**rel, "via": "release (git couldn't reach GitHub: " + _short(fe.stderr) + ")"}
        return {"available": False, "current": cur, "error": f"Couldn't reach GitHub with git ({_short(fe.stderr)}) "
                f"or through releases ({rel['error']})"}
    branch = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
    remote = f"origin/{branch}"
    behind = _git("rev-list", "--count", f"HEAD..{remote}").stdout.strip()
    txt = _git("show", f"{remote}:edwin/__init__.py").stdout
    m = re.search(r'__version__\s*=\s*"([^"]+)"', txt)
    latest = m.group(1) if m else cur
    log_ = _git("log", "--format=%s", "-n", "12", f"HEAD..{remote}").stdout.strip().splitlines()
    changes = [ln.split(": ", 1)[-1] if re.match(r"^\d+\.\d+", ln) else ln for ln in log_]
    n = int(behind or 0)
    return {"available": n > 0 and _vkey(latest) >= _vkey(cur), "current": cur, "latest": latest,
            "commits": n, "changes": changes}


# ── installed copies (Setup.exe, .deb, .run, a downloaded zip): update from GitHub Releases ──
def _gh(path: str, raw: bool = False, repo: str = REPO, auth: bool = True):
    """GitHub REST call. The code repository is private, so calls to it use the token from Settings → Integrations →
    GitHub (read access is enough). Calls to the public releases repository send no token at all."""
    import json as _json
    tok = ""
    if auth:
        try:
            from .config import load_settings
            tok = (load_settings().github_token or "").strip()
        except Exception:
            tok = ""
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}{path}", headers={
        "Accept": "application/octet-stream" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "the-edwin-protocol-updater",
        **({"Authorization": f"Bearer {tok}"} if tok else {})})
    try:
        with netssl.urlopen(req, timeout=120 if raw else 20) as r:
            data = r.read()
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 403, 404) and repo == REPO:
            raise PermissionError(
                "Can't see Edwin's releases on GitHub" + (" — the GitHub token was refused" if tok else "") + ". "
                f"Updates come from github.com/{PUBLIC_REPO} (no sign-in needed) once it has a release; until then "
                "the code repository is private, so add a GitHub token with read access to the-edwin-protocol in "
                "Settings → Integrations → GitHub, then check again.") from None
        raise RuntimeError(f"GitHub said {ex.code}") from None
    return data if raw else _json.loads(data)


def _release_info(rel: dict, **extra) -> dict:
    tag = rel.get("tag_name") or ""
    return {"tag": tag, "version": tag.lstrip("vV"), "notes": rel.get("body") or "", "name": rel.get("name") or tag,
            **extra}


def _latest_release() -> dict:
    """The newest release: from the public releases repository (no sign-in) when it has the update package,
    otherwise from the private code repository with the GitHub token."""
    try:
        rel = _gh("/releases/latest", repo=PUBLIC_REPO, auth=False)
        asset = next((a for a in rel.get("assets") or [] if a.get("name") == UPDATE_ASSET), None)
        if asset and asset.get("browser_download_url"):
            return _release_info(rel, zip_url=asset["browser_download_url"], where="public")
    except Exception:
        pass                                     # not set up yet / offline: try the private repository
    return _release_info(_gh("/releases/latest"), where="private")


def _check_release(cur: str) -> dict:
    try:
        rel = _latest_release()
    except (PermissionError, RuntimeError) as ex:
        return {"available": False, "current": cur, "error": str(ex)}
    except Exception as ex:
        return {"available": False, "current": cur, "error": f"Couldn't reach GitHub: {ex}"}
    changes = [ln.strip()[2:] for ln in rel["notes"].splitlines() if ln.strip().startswith(("* ", "- "))][:12]
    return {"available": _vkey(rel["version"]) > _vkey(cur), "current": cur, "latest": rel["version"],
            "commits": 0, "changes": changes or [rel["name"]], "source": "release"}


def _fetch_release() -> str:
    cur = _read_version()
    rel = _latest_release()
    if _vkey(rel["version"]) <= _vkey(cur):
        return f"already on the latest release (v{cur})"
    say(f"Downloading v{rel['version']} from GitHub …")
    if rel.get("zip_url"):
        with netssl.urlopen(rel["zip_url"], timeout=180) as r:
            _apply_zip(r.read())
    else:
        _apply_zip(_gh(f"/zipball/{rel['tag']}", raw=True))
    return f"updated to v{rel['version']} (GitHub release)"


# ── plugins ─────────────────────────────────────────────────────────
def plugin_requirements(path: Path) -> list[str]:
    import ast
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "REQUIREMENTS" for t in node.targets):
            try:
                v = ast.literal_eval(node.value)
                return [str(x) for x in v]
            except Exception:
                return []
    return []


def detached() -> dict:
    """Popen kwargs so an update keeps running after Edwin restarts."""
    if os.name == "nt":
        return {"creationflags": 0x00000008 | 0x00000200}  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    return {"start_new_session": True}


def status(log_path: Path) -> dict:
    """Parse the update log into steps for the HUD."""
    import time
    if not log_path.exists():
        return {"running": False, "steps": [], "started": 0}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    seen, done_v, fail, pid = [], None, None, 0
    for line in txt.splitlines():
        if line.startswith("@@STEP "):
            seen.append(line[7:].strip())
        elif line.startswith("@@DONE "):
            done_v = line[7:].strip()
        elif line.startswith("@@FAIL "):
            fail = line[7:].strip()
        elif line.startswith("@@PID "):
            pid = int(line[6:].strip() or 0)
    if seen and not fail and not done_v and seen[-1] != "restart" and pid and not _alive(pid) \
            and time.time() - log_path.stat().st_mtime > 5:
        # the updater exited without saying how it went (it crashed, or was closed): never leave the screen stuck
        fail = "The update stopped unexpectedly. Your current version is still installed."
    cur = seen[-1] if seen else ""
    steps = []
    for key, label in STEPS:
        if fail and key == cur:
            state = "failed"
        elif key == cur and not (done_v and key != "restart"):
            state = "active"
        elif key in seen:
            state = "done"
        else:
            state = "pending" if not done_v else ("skipped" if key != "restart" else "pending")
        steps.append({"key": key, "label": label, "state": state})
    age = time.time() - log_path.stat().st_mtime
    running = bool(seen) and not fail and cur != "restart" and age < 900
    can_cancel = running and cur in ("backup", "fetch", "libs", "plugins", "engine", "icons")
    tail = "\n".join(l for l in txt.splitlines() if not l.startswith("@@"))[-1500:]
    return {"running": running, "steps": steps, "current": cur, "done": bool(done_v), "new_version": done_v,
            "failed": bool(fail), "error": fail, "restarting": cur == "restart", "log": tail, "can_cancel": can_cancel,
            "started": log_path.stat().st_ctime, "age": age}


def _alive(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except Exception:
        return True                      # can't tell: don't call it stopped


def cancel(log_path: Path) -> str:
    """Stop a running update. If it got past the backup, put the backed-up version back, so Edwin is exactly as
    before. (Once it's restarting, the new version is already in place and it's too late to cancel.)"""
    st = status(log_path)
    if not st["running"]:
        return "No update is running."
    if st["current"] == "restart":
        return "Too late to cancel: the new version is installed and Edwin is restarting."
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    pid = next((int(ln[6:]) for ln in txt.splitlines() if ln.startswith("@@PID ") and ln[6:].strip().isdigit()), 0)
    backup_zip = next((ln[9:].strip() for ln in reversed(txt.splitlines()) if ln.startswith("@@BACKUP ")), "")
    if pid:
        try:
            import psutil
            proc = psutil.Process(pid)
            for p in [*proc.children(recursive=True), proc]:     # pip and friends first, then the updater
                try:
                    p.kill()
                except psutil.Error:
                    pass
            psutil.wait_procs([proc], timeout=10)
        except Exception:
            pass
    changed = st["current"] not in ("backup",)
    if changed and backup_zip and Path(backup_zip).exists():
        try:
            _apply_zip_from_backup(Path(backup_zip))
            note = f"Cancelled — put back the version you had ({Path(backup_zip).name})."
        except Exception as ex:
            note = f"Cancelled, but restoring the backup failed ({ex}). Use Settings → Plugins & updates → Roll back."
    else:
        note = "Cancelled — nothing was changed."
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"{note}\n@@FAIL {note}\n")
    return note


def start_background(args: list[str], log_path: Path, hub=None) -> None:
    """Run `edwin update …` detached (it outlives Edwin's restart) and tell open HUDs to show the update screen."""
    from . import __version__
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}   # → ✔ … in messages can't crash it
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("@@STEP backup\n")   # so the screen shows progress at once
        f.flush()
        subprocess.Popen(args, stdout=f, stderr=subprocess.STDOUT, cwd=str(ROOT), env=env, **detached())
    if hub is not None:
        try:
            hub.broadcast_nowait({"type": "update", "phase": "started", "from": __version__})
        except Exception:
            pass
