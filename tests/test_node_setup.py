"""Node mode from the Windows Setup.exe: `edwin setup --mode node --server …` asks nothing (token from
EDWIN_NODE_TOKEN), keeps the saved token on a re-run, keeps node.json's VPN profiles, and `edwin node` with no
arguments starts from the saved connection (that's what the sign-in task runs)."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
home = Path(tempfile.mkdtemp())
env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": str(ROOT)}


def edwin(*args, token=None):
    e = dict(env)
    e.pop("EDWIN_NODE_TOKEN", None)
    if token:
        e["EDWIN_NODE_TOKEN"] = token
    return subprocess.run([sys.executable, "-m", "edwin", *args], env=e, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)


run_file, node_file = home / ".edwin/node-run.json", home / ".edwin/node.json"

# first install: everything passed, token through the environment
r = edwin("setup", "--mode", "node", "--server", "desktop.tail1234.ts.net/", "--name", "Sam's Laptop", "--ble",
          token="tok-123")
assert r.returncode == 0, r.stderr + r.stdout
cfg = json.loads(run_file.read_text())
assert cfg == {"server": "https://desktop.tail1234.ts.net", "token": "tok-123", "name": "sam-s-laptop", "ble": True}, cfg
assert json.loads(node_file.read_text())["name"] == "sam-s-laptop"

# the person edits their VPN profiles; a re-run (update) without a token keeps the token and the profiles
nj = json.loads(node_file.read_text())
nj["vpn"] = [{"name": "home", "type": "wireguard", "config": "C:/VPN/mine.conf"}]
node_file.write_text(json.dumps(nj))
r = edwin("setup", "--mode", "node", "--server", "http://192.168.1.20:8750", "--name", "laptop", "--no-ble")
assert r.returncode == 0, r.stderr + r.stdout
cfg = json.loads(run_file.read_text())
assert cfg == {"server": "http://192.168.1.20:8750", "token": "tok-123", "name": "laptop", "ble": False}, cfg
assert json.loads(node_file.read_text())["vpn"][0]["config"] == "C:/VPN/mine.conf"

# a bare LAN address gets http://
r = edwin("setup", "--mode", "node", "--server", "192.168.1.20:8750")
assert json.loads(run_file.read_text())["server"] == "http://192.168.1.20:8750"

# no token anywhere → a clear failure, nothing half-written
run_file.unlink()
r = edwin("setup", "--mode", "node", "--server", "https://x.ts.net")
assert r.returncode != 0 and not run_file.exists()

# `edwin node` with no arguments uses the saved connection
run_file.write_text(json.dumps({"server": "https://x.ts.net", "token": "t", "name": "laptop", "ble": True}))
probe = f"""
import sys, asyncio
sys.argv = ["edwin", "node"]
import edwin.node as n
async def fake(server, token, name, ble, interval, config):
    print("RUN", server, token, name, ble)
n.run_node = fake
from edwin.cli import main
main()
"""
r = subprocess.run([sys.executable, "-c", probe], env=env, capture_output=True, text=True, timeout=60)
assert "RUN https://x.ts.net t laptop True" in r.stdout, r.stdout + r.stderr

# not set up yet → a helpful message instead of a crash
run_file.unlink()
r = edwin("node")
assert r.returncode != 0 and "edwin setup --mode node" in (r.stderr + r.stdout)

# the sign-in task helper is safe to call off Windows
r = edwin("node-task", "status")
assert r.returncode == 0 and "Windows only" in r.stdout, r.stdout + r.stderr

# the Setup.exe offers node mode and never puts the token on a command line
nsi = (ROOT / "packaging/windows/edwin.nsi").read_text()
assert "Page custom ModePage" in nsi and "Page custom NodePage" in nsi and "EDWIN_NODE_TOKEN" in nsi
assert "-Token" not in nsi and "$NodeToken`" not in nsi
print("node setup OK")

# the main Edwin shows what the node's Setup asks for (Settings → Computers & VPN → Add a computer)
probe = """
import os, tempfile, json
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "ANTHROPIC_API_KEY": "sk-test", "EDWIN_STT_PROVIDER": "browser",
                   "EDWIN_SPEAKER_ID": "false", "EDWIN_TTS_PROVIDER": "browser", "EDWIN_PRESENCE_LAN_SCAN": "false"})
from fastapi.testclient import TestClient
from edwin.config import load_settings
from edwin.server import app
s = load_settings()
with TestClient(app) as c:
    assert c.get("/api/node_link").status_code in (401, 403)
    d = c.get("/api/node_link", headers={"Authorization": f"Bearer {s.auth_token}"}).json()
    print(json.dumps(d))
"""
r = subprocess.run([sys.executable, "-c", probe], env=env, capture_output=True, text=True, timeout=120)
d = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
assert d and d["token"] and d["server"].startswith("http") and d["problem"], r.stdout + r.stderr
js = (ROOT / "edwin/web/js/settings.js").read_text()
assert "/api/node_link" in js and "addComputerBox" in js
print("node link OK")

# with Tailscale on, the link uses this PC's https Tailscale name (microphone works on the node), after
# "Share over Tailscale" runs `tailscale serve --bg <port>` (your devices only — never Funnel)
bin_dir = Path(tempfile.mkdtemp())
fake = bin_dir / "tailscale"
fake.write_text(f"""#!{sys.executable}
import json, sys, pathlib
flag = pathlib.Path({str(bin_dir)!r}) / "served"
log = pathlib.Path({str(bin_dir)!r}) / "calls"
a = sys.argv[1:]
log.open("a").write(" ".join(a) + "\\n")
if a[:1] == ["status"]:
    print(json.dumps({{"BackendState": "Running", "Self": {{"DNSName": "desktop.tail1234.ts.net."}}}}))
elif a[:2] == ["serve", "status"]:
    port = flag.read_text() if flag.exists() else ""
    print(json.dumps({{"Web": {{"desktop.tail1234.ts.net:443": {{"Handlers": {{"/": {{"Proxy": "http://127.0.0.1:" + port}}}}}}}}}} if port else {{}}))
elif a[:2] == ["serve", "--bg"]:
    flag.write_text(a[2])
""")
fake.chmod(0o755)
probe2 = probe.replace("""    d = c.get("/api/node_link", headers={"Authorization": f"Bearer {s.auth_token}"}).json()
    print(json.dumps(d))""", """    H = {"Authorization": f"Bearer {s.auth_token}"}
    before = c.get("/api/node_link", headers=H).json()
    shared = c.post("/api/node_link/share", headers=H).json()
    after = c.get("/api/node_link", headers=H).json()
    print(json.dumps([before, shared, after]))""")
r = subprocess.run([sys.executable, "-c", probe2], env={**env, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
                   capture_output=True, text=True, timeout=120)
assert r.returncode == 0, r.stdout + r.stderr
before, shared, after = json.loads(r.stdout.strip().splitlines()[-1])
assert before["can_share"] and not before["https"] and "Share over Tailscale" in before["problem"], before
assert shared["ok"] and shared["serving"], shared
assert after["server"] == "https://desktop.tail1234.ts.net" and after["https"] and not after["problem"], after
calls = (bin_dir / "calls").read_text()
assert "serve --bg" in calls and "funnel" not in calls, calls
print("tailscale link OK")

# a node's shortcut opens the main Edwin in its own app window (like the desktop app), signed in
run_file.write_text(json.dumps({"server": "https://desktop.tail1234.ts.net", "token": "tok9", "name": "laptop", "ble": False}))
probe3 = """
import sys, subprocess, io, json
import edwin.cli as cli, edwin.netssl as netssl, edwin.updater as up
MAIN = sys.argv[1]
calls, msgs, updated = [], [], []
cli._find_app_browser = lambda: "/fake/msedge.exe"
subprocess.Popen = lambda args, **kw: calls.append(args)
class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
netssl.urlopen = lambda url, timeout=0: R(json.dumps({"version": MAIN}).encode())
cli._message = lambda text, title="", ask=False: msgs.append(text) or True
up.update_node = lambda: updated.append(1) or "ok"
sys.argv = ["edwin", "window"]
cli.main()
print(json.dumps({"calls": calls, "msgs": msgs, "updated": len(updated)}))
"""
from edwin import __version__ as V
def window(main):
    r = subprocess.run([sys.executable, "-c", probe3, main], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])
w = window(V)                       # same version: the window opens, signed in
assert "--app=https://desktop.tail1234.ts.net/?token=tok9" in " ".join(w["calls"][0]) and not w["msgs"], w
w = window("99.0.0")                # main is newer: this PC must update first (then the window reopens)
assert w["updated"] == 1 and "update this pc" in w["msgs"][0].lower() and w["calls"][0][-1] == "window", w
w = window("0.1.0")                 # this PC is newer: the main Edwin must update, nothing opens
assert not w["updated"] and not w["calls"] and "update the main edwin" in w["msgs"][0].lower(), w

# the main Edwin turns away a node on another version (and remembers it for Settings), accepts a matching one
probe4 = """
import os, tempfile, json
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "ANTHROPIC_API_KEY": "sk-test", "EDWIN_STT_PROVIDER": "browser",
                   "EDWIN_SPEAKER_ID": "false", "EDWIN_TTS_PROVIDER": "browser", "EDWIN_PRESENCE_LAN_SCAN": "false"})
from fastapi.testclient import TestClient
from edwin import __version__ as V
from edwin.config import load_settings
from edwin.server import app
import edwin.server as srv
s = load_settings()
out = {}
with TestClient(app) as c:
    H = {"Authorization": f"Bearer {s.auth_token}"}
    for name, ver in (("old-laptop", "1.0.0"), ("ancient", None), ("laptop", V)):
        with c.websocket_connect(f"/ws?token={s.auth_token}&kind=node&name={name}") as ws:
            hello = {"type": "node_hello", "name": name, "system": "Windows", "vpn": []}
            if ver: hello["version"] = ver
            ws.send_json(hello)
            out[name] = ws.receive_json()
            if name == "laptop":
                out["listed"] = c.get("/api/nodes", headers=H).json()["computers"]
print(json.dumps(out))
"""
r = subprocess.run([sys.executable, "-c", probe4], env=env, capture_output=True, text=True, timeout=120)
assert r.returncode == 0, r.stdout + r.stderr
o = json.loads(r.stdout.strip().splitlines()[-1])
assert o["old-laptop"] == {"type": "node_version", "ok": False, "main": V, "node": "1.0.0"}, o
assert o["ancient"]["type"] == "node_version" and o["laptop"]["type"] == "node_devices", o
listed = {c["name"]: c for c in o["listed"]}
assert listed["laptop"]["where"] == "remote" and listed["laptop"]["version"] == V
assert listed["old-laptop"]["where"] == "outdated" and listed["old-laptop"]["fix"] == "node"
print("node versions OK")
assert "-m edwin window" in nsi
print("node window OK")

# the node itself: behind → updates and restarts on the new code; ahead → waits for the main Edwin
import asyncio
sys.path.insert(0, str(ROOT))
import edwin.node as nd, edwin.updater as up
log = []
class Relaunched(Exception):
    pass
def fake_relaunch():                      # the real one ends the process
    log.append("relaunch"); raise Relaunched
nd._relaunch = fake_relaunch
def mismatch(main):
    try:
        return asyncio.run(nd._version_mismatch(main))
    except Relaunched:
        return None
disk = {"v": nd.__version__}
up._read_version = lambda: disk["v"]
def fake_update():
    log.append("update"); disk["v"] = "99.0.0"; return "ok"
up.update_node = fake_update
mismatch("99.0.0")
assert log == ["update", "relaunch"], log
log.clear(); disk["v"] = nd.__version__
assert mismatch("0.0.1") == 300 and log == [], log
log.clear(); disk["v"] = "99.0.0"          # updated by its window already: just restart on it
mismatch("99.0.0")
assert log == ["relaunch"], log
print("node self-update OK")

# the sign-in task must run on a laptop on battery and never time out (Windows' defaults kept it off)
from edwin import node_task
x = node_task._task_xml(True)
for must in ("<DisallowStartIfOnBatteries>false", "<StopIfGoingOnBatteries>false", "<ExecutionTimeLimit>PT0S",
             "<RunLevel>HighestAvailable", "<Arguments>-m edwin node-tray</Arguments>", "<RestartOnFailure>"):
    assert must in x, must
assert "<RunLevel>LeastPrivilege" in node_task._task_xml(False)
print("node task OK")

# pythonw (the node's shortcut / sign-in task) has no console: sys.stdout and sys.stderr are None.
# Everything the node and its window import must load like that.
r = subprocess.run([sys.executable, "-c", "import sys; sys.stdout = sys.stderr = None\n"
                    "import edwin.setup_wizard, edwin.cli, edwin.node, edwin.node_task, edwin.updater, edwin.node_tray\n"
                    "open(sys.argv[1], 'w').write('ok')", str(home / "pyw.txt")], env=env, capture_output=True, text=True)
assert r.returncode == 0 and (home / "pyw.txt").read_text() == "ok", r.stderr
print("no-console OK")

# the node's tray: status file → icon colour and tooltip
from edwin import node_tray
st = {"state": "connected", "server": "https://samueldesktop.tail1.ts.net", "name": "laptop", "version": "1.2.3"}
assert node_tray.describe(st, True) == ("ok", "Edwin node v1.2.3 — Linked to samueldesktop as 'laptop'")
assert node_tray.describe({**st, "state": "offline", "error": "timeout"}, True)[0] == "down"
assert node_tray.describe({**st, "state": "updating", "main_version": "9.9.9"}, True)[0] == "starting"
assert node_tray.describe(st, False)[0] == "down"           # the node process isn't running
# an updated node asks its supervisor to restart instead of spawning a second copy
r = subprocess.run([sys.executable, "-c", "import edwin.node as n; n._relaunch()"],
                   env={**env, "EDWIN_NODE_SUPERVISED": "1"}, capture_output=True, text=True, timeout=60)
assert r.returncode == node_tray.RESTART_CODE, r.returncode
print("node tray OK")
