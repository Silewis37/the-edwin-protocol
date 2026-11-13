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
