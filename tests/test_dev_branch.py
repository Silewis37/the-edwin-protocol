"""A copy on the 'development' branch is programmed by hand: Edwin's updater must never overwrite it.
(main keeps the old behaviour: Edwin manages its code and replaces local edits.)"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from edwin import updater  # noqa: E402


def g(cwd, *a):
    r = subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


tmp = Path(tempfile.mkdtemp())
origin, clone = tmp / "origin.git", tmp / "clone"
work = tmp / "work"
subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
(work / "a.py").write_text("v1\n")
g(work, "add", "-A"); g(work, "commit", "-qm", "one"); g(work, "push", "-q", "origin", "main")
g(work, "checkout", "-qb", "development"); g(work, "push", "-q", "-u", "origin", "development")
subprocess.run(["git", "clone", "-q", "-b", "development", str(origin), str(clone)], check=True)

updater.ROOT = clone

# 1) GitHub moved ahead, no local edits → fast-forward
(work / "a.py").write_text("v2\n")
g(work, "commit", "-qam", "two"); g(work, "push", "-q")
g(clone, "fetch", "-q", "origin")
print(updater._update_dev("development"))
assert (clone / "a.py").read_text() == "v2\n"

# 2) your uncommitted edits stop the update (nothing is touched)
(clone / "a.py").write_text("my manual work\n")
(work / "a.py").write_text("v3\n")
g(work, "commit", "-qam", "three"); g(work, "push", "-q")
g(clone, "fetch", "-q", "origin")
try:
    updater._update_dev("development")
    raise AssertionError("updated over uncommitted work")
except RuntimeError as ex:
    assert "uncommitted changes" in str(ex) and "a.py" in str(ex)
assert (clone / "a.py").read_text() == "my manual work\n"

# 3) committed local work + GitHub changed too → explained, not overwritten
g(clone, "commit", "-qam", "mine")
try:
    updater._update_dev("development")
    raise AssertionError("diverged branch overwritten")
except RuntimeError as ex:
    assert "both changed" in str(ex) and "git pull origin development" in str(ex)
assert (clone / "a.py").read_text() == "my manual work\n"

# 4) the full update path picks the safe route on a non-main branch
(clone / "b.py").write_text("x\n")                     # untracked files never block it
g(clone, "reset", "-q", "--hard", "origin/development")
(clone / "a.py").write_text("again\n")
try:
    updater.fetch(None)
    raise AssertionError("fetch overwrote work on development")
except RuntimeError as ex:
    assert "uncommitted" in str(ex)
assert (clone / "a.py").read_text() == "again\n"
print("dev branch updates OK")
