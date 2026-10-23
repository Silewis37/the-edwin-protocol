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
import urllib.request
import zipfile
from pathlib import Path

from . import __version__

ROOT = Path(__file__).resolve().parent.parent
KEEP = {"data", ".venv", ".env", ".git", "Edwin.exe"}          # never overwritten or deleted
CODE_ITEMS = ["edwin", "scripts", "tests", "deploy", "requirements.txt", "pyproject.toml", "README.md", "INSTALL.md",
              "INTEGRATIONS.md", "JARVIS_RESEARCH.md", "PLUGINS.md", "examples", "Install-Edwin.bat", "Install-Edwin.command", "install.sh",
              "Start-Edwin.bat", "Dockerfile", "docker-compose.yml", "node.json.example", ".env.example"]


def say(msg: str) -> None:
    print(msg, flush=True)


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


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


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
        with urllib.request.urlopen(source, timeout=120) as r:
            _apply_zip(r.read())
        return f"installed from {source}"
    if (ROOT / ".git").exists() and shutil.which("git"):
        fe = _git("fetch", "origin")
        if fe.returncode != 0:
            raise RuntimeError("Couldn't reach GitHub:\n" + fe.stderr.strip())
        branch = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
        # code is managed by Edwin's updater, so local edits to tracked files are replaced (data/ is untracked)
        out = _git("reset", "--hard", f"origin/{branch}")
        if out.returncode != 0:
            raise RuntimeError("git update failed:\n" + out.stderr.strip())
        return out.stdout.strip() or "updated from git"
    raise RuntimeError("No update source. Use one of:\n"
                       "  edwin update --zip path/to/New-Edwin.zip\n"
                       "  edwin update --url https://…/edwin.zip   (or set update_source in settings)\n"
                       "  put Edwin in a git repository and run edwin update")


def reinstall() -> None:
    py = sys.executable
    say("Updating libraries …")
    subprocess.run([py, "-m", "pip", "install", "-q", "-e", str(ROOT)], check=False)
    req = ROOT / "requirements.txt"
    if req.exists():
        subprocess.run([py, "-m", "pip", "install", "-q", "-r", str(req)], check=False)
    from .config import get_settings
    plugins = get_settings().data_path / "plugins"
    for p in plugins.glob("*.py") if plugins.exists() else []:
        reqs = plugin_requirements(p)
        if reqs:
            subprocess.run([py, "-m", "pip", "install", "-q", *reqs], check=False)
    try:
        import playwright  # noqa: F401
        subprocess.run([py, "-m", "playwright", "install", "chromium"], check=False, capture_output=True)
    except ImportError:
        pass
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


def update(source: str | None = None, restart: bool = True) -> str:
    from .config import get_settings
    source = source or get_settings().update_source or None
    old = __version__
    b = backup()
    say(f"Backed up the current version to {b}")
    try:
        what = fetch(source)
    except Exception:
        say("Update failed — nothing was changed.")
        raise
    reinstall()
    new = _read_version()
    msg = f"Edwin {old} → {new} ({what})."
    if restart:
        msg += " " + restart_service()
    return msg


def rollback() -> str:
    zips = sorted(backups_dir().glob("edwin-*.zip"))
    if not zips:
        raise RuntimeError("No backups found.")
    _apply_zip_from_backup(zips[-1])
    reinstall()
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
