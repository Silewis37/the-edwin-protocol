"""Copies installed from Setup.exe / .deb / .run / a zip aren't git clones: they check GitHub Releases (with the GitHub
token, since the repository is private) and update from the latest release's code."""
import io
import json
import os
import sys
import tempfile
import urllib.error
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp()})

from edwin import updater  # noqa: E402

root = Path(tempfile.mkdtemp())
(root / "edwin").mkdir()
(root / "edwin/__init__.py").write_text('__version__ = "1.20.4"\n')
(root / "edwin/old_module.py").write_text("x = 1\n")
(root / "data").mkdir()
(root / "data/settings.json").write_text("{}")
updater.ROOT = root

zbuf = io.BytesIO()
with zipfile.ZipFile(zbuf, "w") as z:
    top = "Silewis37-the-edwin-protocol-abc1234/"
    z.writestr(top + "edwin/__init__.py", '__version__ = "1.21.0"\n')
    z.writestr(top + "edwin/new_module.py", "y = 2\n")
    z.writestr(top + "README.md", "hi")
ZIP = zbuf.getvalue()
calls = []
mode = {"auth": True, "public": False}


class R:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(req, timeout=0, **kw):
    if isinstance(req, str):
        req = urllib.request.Request(req)
    calls.append(req)
    url = req.full_url
    if "the-edwin-protocol-releases" in url or "objects.githubusercontent" in url:
        assert not req.get_header("Authorization"), "the token must never go to the public repository"
        if not mode["public"]:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if url.endswith("/releases/latest"):
            return R(json.dumps({"tag_name": "v1.22.0", "name": "1.22.0", "body": "* Public releases\n", "assets": [
                {"name": "The-EDWIN-Protocol-Setup.exe", "browser_download_url": "https://objects.githubusercontent.com/s"},
                {"name": "The-EDWIN-Protocol-Update.zip",
                 "browser_download_url": "https://objects.githubusercontent.com/u.zip"}]}).encode())
        if url.endswith("/u.zip"):
            return R(ZIP2)
        raise AssertionError(url)
    if not mode["auth"]:
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    if req.full_url.endswith("/releases/latest"):
        return R(json.dumps({"tag_name": "v1.21.0", "name": "The E.D.W.I.N. Protocol 1.21.0",
                             "body": "Download below.\n\n## What's Changed\n* Agents on Discord by @Silewis37 in #4\n"
                                     "* HUD fits each monitor by @Silewis37 in #5\n"}).encode())
    if req.full_url.endswith("/zipball/v1.21.0"):
        return R(ZIP)
    raise AssertionError(req.full_url)


z2 = io.BytesIO()
with zipfile.ZipFile(z2, "w") as z:
    z.writestr("the-edwin-protocol-1.22.0/edwin/__init__.py", '__version__ = "1.22.0"\n')
    z.writestr("the-edwin-protocol-1.22.0/edwin/public_module.py", "z = 3\n")
ZIP2 = z2.getvalue()
import urllib.request  # noqa: E402
updater.urllib.request.urlopen = fake_urlopen
os.environ["EDWIN_GITHUB_TOKEN"] = ""
from edwin import config  # noqa: E402
orig = config.load_settings


def fake_settings():
    s = orig()
    s.github_token = "github_pat_x"
    return s
config.load_settings = fake_settings

info = updater.check()
assert info["available"] and info["latest"] == "1.21.0" and info["current"] == "1.20.4", info
assert info["changes"][0].startswith("Agents on Discord"), info
assert calls[-1].get_header("Authorization") == "Bearer github_pat_x"
print(updater.fetch(None))
assert (root / "edwin/__init__.py").read_text().strip().endswith('"1.21.0"')
assert (root / "edwin/new_module.py").exists() and not (root / "edwin/old_module.py").exists()
assert (root / "data/settings.json").read_text() == "{}"                 # data is never touched
assert "already on the latest" in updater.fetch(None)
assert not updater.check()["available"]

# private repo without a working token: a clear instruction, not a crash
mode["auth"] = False
info = updater.check()
assert not info["available"] and "Settings → Integrations → GitHub" in info["error"], info

# a git copy on main whose git can't reach GitHub (private repo sign-in, certificates, proxy…) falls back to releases
import subprocess  # noqa: E402
mode["auth"] = True
g = Path(tempfile.mkdtemp())
(g / "edwin").mkdir()
(g / "edwin/__init__.py").write_text('__version__ = "1.20.4"\n')
for a in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
          ["remote", "add", "origin", str(g / "nowhere.git")]):
    subprocess.run(["git", "-C", str(g), *a], check=True, capture_output=True)
updater.ROOT = g
info = updater.check()
assert info["available"] and info["latest"] == "1.21.0" and "git couldn't reach GitHub" in info["via"], info
out = updater.fetch(None)
assert "release download was used" in out and '"1.21.0"' in (g / "edwin/__init__.py").read_text(), out
assert (g / ".git").exists()                                                 # the git folder is kept
mode["auth"] = False
updater.ROOT = g
(g / "edwin/__init__.py").write_text('__version__ = "1.20.4"\n')
info = updater.check()
assert not info["available"] and "with git" in info["error"] and "releases" in info["error"], info

# the public releases repository: no token needed, update package downloaded from there
mode.update(auth=False, public=True)
r3 = Path(tempfile.mkdtemp())
(r3 / "edwin").mkdir()
(r3 / "edwin/__init__.py").write_text('__version__ = "1.21.0"\n')
(r3 / "tests").mkdir()
(r3 / "tests/keep_me.py").write_text("")
updater.ROOT = r3
info = updater.check()
assert info["available"] and info["latest"] == "1.22.0" and info["changes"] == ["Public releases"], info
print(updater.fetch(None))
assert (r3 / "edwin/public_module.py").exists() and '"1.22.0"' in (r3 / "edwin/__init__.py").read_text()
assert (r3 / "tests/keep_me.py").exists()                     # only the edwin folder is replaced
print("release updates OK")
