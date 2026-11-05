"""Funnel watcher: turns Funnel back on, starts a stopped Tailscale, explains what it can't fix, alerts once."""
import asyncio
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

BIN = Path(tempfile.mkdtemp())
STATE = BIN / "state.json"
FAKE = BIN / "tailscale"
FAKE.write_text(f'''#!/usr/bin/env python3
import json, sys
st = json.load(open({str(STATE)!r}))
a = [x for x in sys.argv[1:] if x != "--json"]
json.dump(st | {{"calls": st.get("calls", []) + [a]}}, open({str(STATE)!r}, "w"))
host = "samueldesktop.tailf93383.ts.net"
if st.get("down"):
    print("failed to connect to local Tailscale service; is Tailscale running?"); sys.exit(1)
if a == ["status"]:
    print(json.dumps({{"BackendState": st["backend"], "Self": {{"DNSName": st.get("me", host) + "."}}}}))
elif a == ["up"]:
    if st.get("up_works"): st["backend"] = "Running"
    json.dump(st | {{"calls": st.get("calls", []) + [a]}}, open({str(STATE)!r}, "w"))
elif a == ["funnel", "status"]:
    print(json.dumps({{"TCP": {{"443": {{"HTTPS": True}}}}, "Web": {{host + ":443": {{"Handlers": {{"/": {{"Proxy": "http://127.0.0.1:8750"}}}}}}}},
                      "AllowFunnel": {{host + ":443": True}}}}) if st["funnel"] else "{{}}")
elif a[:2] == ["funnel", "--bg"]:
    if st.get("funnel_blocked"):
        print("Funnel is not enabled on your tailnet.\\nTo enable, visit: https://login.tailscale.com/f/funnel?node=x"); sys.exit(1)
    st["funnel"] = True
    json.dump(st | {{"calls": st.get("calls", []) + [a]}}, open({str(STATE)!r}, "w"))
    print("Available on the internet: https://" + host)
''')
FAKE.chmod(FAKE.stat().st_mode | stat.S_IEXEC)
SVC = BIN / "systemctl"          # fake service manager: "start tailscaled" brings the service up (if allowed)
SVC.write_text(f'''#!/usr/bin/env python3
import json, sys
st = json.load(open({str(STATE)!r}))
if st.get("svc_denied"): print("Access denied"); sys.exit(4)
st["down"] = False; st["svc_started"] = True
json.dump(st, open({str(STATE)!r}, "w"))
''')
SVC.chmod(SVC.stat().st_mode | stat.S_IEXEC)
(BIN / "sudo").write_text("#!/bin/sh\nexit 1\n"); (BIN / "sudo").chmod(0o755)
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"

from edwin.app import Edwin  # noqa: E402


def setstate(**kw):
    STATE.write_text(json.dumps(kw))


def calls():
    return json.loads(STATE.read_text()).get("calls", [])


async def main():
    e = Edwin()
    notes = []

    async def notify(title, body, **k):
        notes.append((title, body, k.get("priority")))
    e.notify = notify
    t = e.tunnel

    # no Public URL / not a ts.net name → not ours
    e.settings.public_base_url = ""
    assert (await t.check())["state"] == "unused"
    e.settings.public_base_url = "https://edwin.example.com"
    assert (await t.check())["state"] == "unused" and not notes

    e.settings.public_base_url = "https://samueldesktop.tailf93383.ts.net"
    # healthy: nothing to do
    setstate(backend="Running", funnel=True)
    assert (await t.check())["state"] == "ok" and ["funnel", "--bg", "8750"] not in calls()
    # after a reboot Funnel is off → switched back on, logged, no alert
    setstate(backend="Running", funnel=False)
    s = await t.check()
    assert s["state"] == "fixed" and ["funnel", "--bg", "8750"] in calls() and not notes, (s, notes)
    assert any("Remote access restored" in (r["data"] or "") for r in e.db.query("SELECT data FROM activity WHERE kind='alert'"))
    # Tailscale disconnected → `tailscale up`, then Funnel
    setstate(backend="Stopped", funnel=False, up_works=True)
    assert (await t.check())["state"] == "fixed" and ["up"] in calls()
    # "No State" (service starting / not connected): try `tailscale up`; if it connects, Funnel goes on
    setstate(backend="NoState", funnel=False, up_works=True)
    assert (await t.check())["state"] == "fixed" and ["up"] in calls()
    setstate(backend="NoState", funnel=False)
    s = await t.check()
    assert s["state"] == "stopped" and "No State" in s["detail"] and len(notes) == 1, (s, notes)
    notes.clear()
    # Tailscale service not running → Edwin starts it, then turns Funnel on
    import edwin.tunnel as tun
    async def fast(_s): pass
    real_sleep = tun.asyncio.sleep
    tun.asyncio.sleep = fast
    setstate(backend="Running", funnel=False, down=True)
    s = await t.check()
    assert s["state"] == "fixed" and json.loads(STATE.read_text()).get("svc_started"), s
    # can't start it (needs admin/root) → alert says so
    setstate(backend="Running", funnel=False, down=True, svc_denied=True)
    s = await t.check()
    assert s["state"] == "stopped" and "couldn't start it" in s["detail"] and len(notes) == 1, (s, notes)
    notes.clear()
    tun.asyncio.sleep = real_sleep
    # signed out → can't fix: alert once (not every check), with what to do
    setstate(backend="NeedsLogin", funnel=False)
    for _ in range(3):
        s = await t.check()
    assert s["state"] == "needs_login" and len(notes) == 1 and "log in" in notes[0][1] and notes[0][2] == "high", notes
    # Funnel not allowed on the account
    setstate(backend="Running", funnel=False, funnel_blocked=True)
    s = await t.check()
    assert s["state"] == "no_funnel" and "enable" in s["detail"] and len(notes) == 2
    # Public URL doesn't match this computer
    setstate(backend="Running", funnel=True, me="laptop.tailf93383.ts.net")
    s = await t.check()
    assert s["state"] == "error" and "laptop.tailf93383.ts.net" in s["detail"]
    # recovers → shows online on the dashboard
    setstate(backend="Running", funnel=True)
    assert (await t.check())["state"] in ("ok", "fixed")
    sysl = {x["id"]: x for x in e.dashboard.systems()}
    assert sysl["remote"]["level"] == "ok" and sysl["remote"]["detail"].startswith("Online"), sysl["remote"]
    # Tailscale not installed
    t.cli = ""
    os.environ["PATH"] = "/usr/bin:/bin"
    assert (await t.check())["state"] == "not_installed"
    # switched off in settings
    e.settings.auto_funnel = False
    assert (await t.check())["state"] == "unused"
    print("tunnel: all checks passed")

asyncio.run(main())
