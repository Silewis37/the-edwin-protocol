"""Feature tests that exercise tools, presence, VPN nodes and REST endpoints (no network needed)."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
DATA = tempfile.mkdtemp()
os.environ.update({"EDWIN_DATA_DIR": DATA, "EDWIN_STT_PROVIDER": "browser", "EDWIN_SPEAKER_ID": "false",
                   "EDWIN_TTS_PROVIDER": "browser", "EDWIN_PRESENCE_LAN_SCAN": "false", "EDWIN_HOME_LAT": "35.7",
                   "EDWIN_HOME_LON": "-78.6", "EDWIN_CITY": "Garner"})
# a node.json with a fake "custom" VPN so the VPN path can be exercised on any OS
state = Path(DATA) / "vpn_state"
Path(DATA, "node.json").write_text(json.dumps({"name": "testbox", "vpn": [
    {"name": "home", "type": "custom", "up": f"echo on > '{state}'", "down": f"echo off > '{state}'",
     "status": f"cat '{state}' 2>/dev/null || echo off", "connected_if": "^on"}]}))


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def test_everything():
    from fastapi.testclient import TestClient
    from edwin.config import load_settings
    s = load_settings()
    from edwin import server
    H = {"Authorization": f"Bearer {s.auth_token}"}
    with TestClient(server.app) as c:
        e = server.edwin
        from edwin.tools.base import ToolContext, call_handler
        owner = e.people.owner()
        ctx = ToolContext(edwin=e, session_id="t", person=owner)

        def tool(_tool_name, **args):
            t = e.tools.get(_tool_name)
            assert t, f"missing tool {_tool_name}"
            return c.portal.call(call_handler, t, args, ctx).content

        # schema sanity for every active tool
        for t in e.tools.active():
            sp = t.spec()
            assert sp["input_schema"]["type"] == "object" and len(sp["name"]) <= 64, sp["name"]
            json.dumps(sp)
        print("tools:", len(e.tools.active()))

        assert "Added" in tool("list_add", list="Shopping", items=["eggs", "coffee"])
        assert "eggs" in tool("list_show", list="shopping")
        assert "Remembered" in tool("memory_save", content="Prefers Fahrenheit")
        assert "Fahrenheit" in tool("memory_search", query="fahrenheit")
        assert "Logged" in tool("track_log", name="weight", value=182, unit="lb")
        assert "weight" in tool("track_query", name="weight", show_chart=False)
        assert "Reminder #" in tool("reminder_set", message="call office", at="in 10 minutes")
        assert "Location reminder" in tool("reminder_set", message="trash", when_arrive="home")
        assert "place#" in tool("schedule_list")
        assert "PROTOCOL 'MORNING'" in tool("protocol_run", name="morning protocol")
        assert "saved" in tool("protocol_save", name="house party", steps=["lights 40%", "play music"])
        assert "Tutor mode on" in tool("mode_set", name="tutor")
        assert e.modes.current(e.people.owner(), "t")["name"] == "Tutor"
        assert "Artifact saved" in tool("artifact_create", title="Calc", html="<b>hi</b>")
        assert (e.settings.workspace_path / "artifacts" / "calc.html").exists()
        assert "switched off" in tool("integration_toggle", name="sports", enabled=False)
        assert e.tools.get("sports_scores") is None
        tool("integration_toggle", name="sports", enabled=True)
        assert e.tools.get("sports_scores") is not None
        # private addresses blocked for http_request
        assert "blocked" in tool("http_request", url="https://localhost/x") or "private" in tool("http_request", url="https://127.0.0.1/x")

        # dynamic context includes persona + memory
        dc = e.dynamic_context(owner, "t")
        assert "Tutor" in dc and "Fahrenheit" in dc

        # VPN through the local node (custom profile)
        r = c.portal.call(e.nodes.command, "testbox", "vpn.connect", {"profile": "home"})
        assert r["connected"] is True, r
        r = c.portal.call(e.nodes.command, "", "vpn.disconnect", {"profile": "home"})
        assert r["connected"] is False, r
        assert c.post("/api/nodes/testbox/vpn", json={"action": "list"}, headers=H).json()["profiles"][0]["name"] == "home"

        # presence: device + GPS webhook drives zones; place reminder fires on arriving home
        d = e.presence.upsert("Phone", kind="iphone", owner="")
        key = d["webhook_key"]
        assert c.post(f"/api/presence/{key}", json={"lat": 35.9, "lon": -78.6, "event": "update"}).json()["zone"] in ("away", "unknown")
        before = len(e.db.kv_get("place_reminders", []))
        z = c.post(f"/api/presence/{key}", json={"lat": 35.7, "lon": -78.6, "event": "arrive"}).json()
        assert z["zone"] == "home", z
        assert len(e.db.kv_get("place_reminders", [])) == before - 1
        assert c.get("/api/presence/nonexistent").status_code == 404

        # REST: settings, integrations, guides, extras, usage
        assert c.post("/api/settings", json={"honorific": "boss"}, headers=H).json()["settings"]["honorific"] == "boss"
        assert c.get("/api/guides/quickbooks", headers=H).json()["markdown"].startswith("## QuickBooks")
        assert c.get("/api/guides/..%2Fconfig", headers=H).status_code == 404
        assert c.get("/api/extras", headers=H).json()["lists"]["shopping"] == ["eggs", "coffee"]
        assert c.get("/api/state").status_code == 401  # no token, not loopback
        api = c.get("/api/apis?q=joke&tier=free", headers=H).json()["apis"]
        assert api and all(a["tier"] == "free" for a in api)
        # files: path traversal is blocked
        assert c.get("/api/files/..%2F..%2Fetc%2Fpasswd", headers=H).status_code in (400, 404, 500)
        print("FEATURES OK")


if __name__ == "__main__":
    test_everything()
