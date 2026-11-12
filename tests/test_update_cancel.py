"""Updates can be cancelled (and the old version put back), a crashed updater never leaves the 'Edwin is updating'
screen stuck, characters like → can't crash an update on Windows, and GitHub's README-only 'Source code (zip)' is
refused before an update starts."""
import asyncio
import io
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin import updater  # noqa: E402

# 1) → in a message on a Windows-style (cp1252) log can't crash the updater
buf = io.BytesIO()
old_stdout = sys.stdout
w = io.TextIOWrapper(buf, encoding="cp1252", errors="strict")
sys.stdout = w
updater.say("Settings → Integrations ✔")
w.flush()
got = buf.getvalue()
sys.stdout = old_stdout
w.detach()
assert b"Settings ? Integrations" in got, got

# 2) cancel during the download step: the process is stopped and the backed-up version is put back
root = Path(tempfile.mkdtemp())
updater.ROOT = root
(root / "edwin").mkdir()
(root / "edwin/__init__.py").write_text('__version__ = "1.20.9"\n')
bak = Path(tempfile.mkdtemp()) / "edwin-1.20.9-backup.zip"
with zipfile.ZipFile(bak, "w") as z:
    z.writestr("edwin/__init__.py", '__version__ = "1.20.9"\n')
    z.writestr("edwin/old.py", "x = 1\n")
(root / "edwin/__init__.py").write_text('__version__ = "9.9.9-half-copied"\n')   # the update was mid-way
proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
log = Path(tempfile.mkdtemp()) / "update.log"
log.write_text(f"@@STEP backup\n@@PID {proc.pid}\n@@BACKUP {bak}\nBacked up\n@@STEP fetch\n", encoding="utf-8")
st = updater.status(log)
assert st["running"] and st["can_cancel"], st
note = updater.cancel(log)
assert "put back" in note, note
assert proc.wait(timeout=10) is not None                                        # stopped
assert '"1.20.9"' in (root / "edwin/__init__.py").read_text() and (root / "edwin/old.py").exists()
st = updater.status(log)
assert not st["running"] and st["failed"] and "Cancelled" in st["error"], st
assert updater.cancel(log) == "No update is running."

# 3) the updater died without saying how it went: the screen shows a failure instead of spinning forever
dead = subprocess.Popen([sys.executable, "-c", "pass"])
dead.wait()
log2 = Path(tempfile.mkdtemp()) / "update.log"
log2.write_text(f"@@STEP backup\n@@PID {dead.pid}\n@@STEP fetch\nUpdate failed — nothing was changed.\n",
                encoding="utf-8")
old_t = time.time() - 30
os.utime(log2, (old_t, old_t))
st = updater.status(log2)
assert not st["running"] and st["failed"] and "stopped unexpectedly" in st["error"], st
# too late to cancel once it's restarting
log3 = Path(tempfile.mkdtemp()) / "update.log"
log3.write_text(f"@@STEP backup\n@@PID {os.getpid()}\n@@STEP restart\n", encoding="utf-8")
assert not updater.status(log3)["can_cancel"]


# 4) GitHub's README-only "Source code (zip)" is refused before anything starts
async def main():
    from edwin.app import Edwin
    from edwin import server
    e = Edwin()
    server.edwin = e
    started = []
    updater.start_background = lambda *a, **k: started.append(a)
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w") as z:
        z.writestr("the-edwin-protocol-releases-1.20.11/README.md", "# Releases")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        r = (await c.post("/api/update", files={"file": ("src.zip", zb.getvalue(), "application/zip")})).json()
        assert not r["ok"] and "Source code" in r["error"] and "The-EDWIN-Protocol-Update.zip" in r["error"], r
        r = (await c.post("/api/update", files={"file": ("x.zip", b"not a zip", "application/zip")})).json()
        assert not r["ok"] and "isn't a working .zip" in r["error"]
        good = io.BytesIO()
        with zipfile.ZipFile(good, "w") as z:
            z.writestr("the-edwin-protocol-1.21.0/edwin/__init__.py", '__version__ = "1.21.0"\n')
        r = (await c.post("/api/update", files={"file": ("u.zip", good.getvalue(), "application/zip")})).json()
        assert r["ok"] and started, r
        r = (await c.post("/api/update/cancel")).json()
        assert r["ok"]
    await e.http.aclose()

asyncio.run(main())
print("update cancel OK")
