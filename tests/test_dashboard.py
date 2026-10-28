"""Command-center data: systems, monitor, timeline, memory stats and feed build without network or model calls."""
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin.app import Edwin  # noqa: E402


async def main():
    e = Edwin()
    async def offline(*a, **k): raise OSError("offline")
    e.http.get = offline
    now = time.time()
    e.db.insert("INSERT INTO jobs(kind,title,spec,next_run,interval_s,enabled,created_by,created) VALUES(?,?,?,?,?,?,?,?)",
                ("reminder", "Call the supplier", json.dumps({"message": "Call the supplier"}), now + 1800, 0, 1, "x", now))
    e.db.log("notification", {"title": "Deploy failed", "body": "503"})
    e.db.log("phone_call", {"name": "Luigi's", "outcome": "booked", "summary": "8 pm"})
    e.db.log("presence", {"device": "Pixel", "from": "away", "to": "home"})
    d = await e.dashboard.build()
    names = [s["name"] for s in d["systems"]]
    assert {"AI core", "Voice", "Memory", "Local AI", "Phone line", "Integrations", "Computers"} <= set(names), names
    assert d["status"] == "ATTENTION" and "AI core" in d["attention"]          # no API key in the test
    assert 0 <= d["monitor"]["cpu"] <= 100 and 0 <= d["monitor"]["disk"] <= 100
    tl = d["timeline"]
    if e.now().hour < 23:
        assert tl and tl[0]["title"] == "Call the supplier" and tl[0]["when"].startswith("in "), tl
    titles = [f["title"] for f in d["feed"]]
    assert "Deploy failed" in titles and any("Luigi" in t for t in titles) and "Pixel: home" in titles, titles
    assert next(f for f in d["feed"] if f["title"] == "Deploy failed")["level"] == "warn"
    assert d["network"]["online"] is False and "error" in d["weather"]
    print("dashboard: all checks passed")

asyncio.run(main())
