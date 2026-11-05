"""Worldwide tracking: OwnTracks/Shortcuts webhook → live position, history, named places, alerts, tools, map API."""
import asyncio
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.locations import parse_place, haversine_m  # noqa: E402

HOME = (35.7796, -78.6382)          # Raleigh
WORK = (35.9132, -79.0558)          # Chapel Hill
PARIS = (48.8584, 2.2945)


class Resp:
    def __init__(self, d): self.d = d
    def json(self): return self.d


async def main():
    # parsing
    assert parse_place("Work = 35.91, -79.05, 200") == {"name": "Work", "lat": 35.91, "lon": -79.05, "radius": 200}
    assert parse_place("Gym = 12 Main St, Raleigh NC, 100")["address"] == "12 Main St, Raleigh NC"
    assert parse_place("Gym = 12 Main St, Raleigh NC")["radius"] == 150
    assert abs(parse_place("Mom = 1, 2, 500 ft")["radius"] - 152.4) < 0.1
    assert parse_place("nonsense") is None
    assert 3_000 < haversine_m(*HOME, 35.80, -78.60) < 5_000

    e = Edwin()
    e.settings.home_lat, e.settings.home_lon = HOME
    e.settings.places = [f"Work = {WORK[0]}, {WORK[1]}, 200"]
    geocalls = []

    async def fake_get(url, **k):
        geocalls.append(url)
        lat = k["params"]["lat"]
        if lat > 40:
            return Resp({"address": {"road": "Avenue Anatole France", "city": "Paris", "country": "France", "country_code": "fr"}})
        return Resp({"address": {"house_number": "100", "road": "Franklin St", "town": "Chapel Hill", "state": "North Carolina",
                                 "country_code": "us"}})
    e.http.get = fake_get
    notes = []

    async def notify(title, body, **k):
        notes.append((title, body))
    e.notify = notify
    e.locations._last_geo = 0

    d = e.presence.upsert("Simeon's iPhone", owner="Simeon", kind="iphone")
    key = d["webhook_key"]

    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as cl:
        url = f"/api/presence/{key}"
        # OwnTracks status messages are acknowledged with []
        r = await cl.post(url, json={"_type": "lwt", "tst": int(time.time())})
        assert r.status_code == 200 and r.json() == []
        # first fix: at home (no alert for the first fix)
        today = datetime.now(e.tz).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        t0 = max(time.time() - 3 * 3600, today + 60)          # keep the whole test trip on one calendar day
        if time.time() - t0 < 6700:                            # just after midnight: use yesterday's daytime
            t0 = today - 12 * 3600
        r = await cl.post(url, json={"_type": "location", "lat": HOME[0], "lon": HOME[1], "acc": 12, "batt": 80,
                                     "bs": 1, "vel": 0, "tst": int(t0), "tid": "SL"})
        assert r.json() == []
        st = e.presence.get(key)["state"]
        assert st["place"] == "Home" and st["batt"] == 80 and st["charging"] is False, st
        # stay at home 30 min, then drive to work, stay 40 min
        for i in range(1, 4):
            await cl.post(url, json={"_type": "location", "lat": HOME[0] + 0.0001 * i, "lon": HOME[1], "acc": 10,
                                     "tst": int(t0 + i * 600)})
        await cl.post(url, json={"_type": "location", "lat": 35.85, "lon": -78.85, "acc": 20, "vel": 95,
                                 "tst": int(t0 + 2700)})
        for i in range(5):
            await cl.post(url, json={"_type": "location", "lat": WORK[0], "lon": WORK[1] + 0.0002 * i, "acc": 15,
                                     "batt": 70, "bs": 2, "tst": int(t0 + 3600 + i * 600)})
        st = e.presence.get(key)["state"]
        assert st["place"] == "Work" and st["charging"] is True and "Chapel Hill" in st["city"], st
        assert ("Places", "Simeon arrived at Work.") in notes, notes
        # a delayed point from the phone's queue doesn't move the live position
        await cl.post(url, json={"_type": "location", "lat": 35.0, "lon": -80.0, "tst": int(t0 + 100)})
        assert e.presence.get(key)["state"]["place"] == "Work"
        # region transition for a non-Home region is not treated as home/away
        r = await cl.post(url, json={"_type": "transition", "event": "leave", "desc": "Office", "lat": WORK[0],
                                     "lon": WORK[1], "tst": int(t0 + 6600)})
        assert r.json() == [] and e.presence.get(key)["state"]["zone"] != "home"
        # Shortcuts-style JSON still works and returns details
        r = await cl.post(url, json={"lat": PARIS[0], "lon": PARIS[1], "accuracy": 30, "event": "update"})
        j = r.json()
        assert j["ok"] and "Paris" in j["city"], j
        assert ("Places", "Simeon left Work.") in notes
        # map API (auth via local trusted host isn't available on ASGI test client → use token)
        tok = e.settings.auth_token
        r = await cl.get(f"/api/locations?device={d["name"]}&hours=48&token={tok}")
        m = r.json()
        assert m["devices"][0]["city"].startswith("Paris") and len(m["track"]) >= 10
        assert {p["name"] for p in m["places"]} == {"Work", "Home"}
        # a tunnel (Funnel / Cloudflare) connects from 127.0.0.1 too: it must still need the token
        assert (await cl.get("/api/locations")).status_code == 401                       # Host: t (not loopback)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 5000)),
                                 base_url="http://127.0.0.1:8750") as lc:
        assert (await lc.get("/api/locations")).status_code == 200                       # at the computer
        for hdr in ({"X-Forwarded-For": "8.8.8.8"}, {"Tailscale-Funnel-Request": "?1"}, {"CF-Connecting-IP": "1.1.1.1"}):
            assert (await lc.get("/api/locations", headers=hdr)).status_code == 401, hdr
        assert (await lc.get("/api/locations", headers={"Host": "edwin.tail1234.ts.net"})).status_code == 401
        assert (await lc.get(f"/api/presence/{key}", headers={"X-Forwarded-For": "8.8.8.8"})).status_code == 200

    # update frequency: nothing sent until a level is chosen; then setConfiguration once; fresh-fix requests
    L, dev = e.locations, d["name"]
    assert L.commands_for(dev) == []
    L.set_level(dev, "live", minutes=60)
    cmds = L.commands_for(dev)
    assert cmds[0]["action"] == "setConfiguration" and cmds[0]["configuration"]["monitoring"] == 2 \
        and cmds[0]["configuration"]["locatorInterval"] == 30, cmds
    assert L.commands_for(dev) == []                       # not repeated every check-in
    L.request_fix(dev)
    assert L.commands_for(dev) == [{"_type": "cmd", "action": "reportLocation"}] and L.commands_for(dev) == []
    # temporary level expires back to the previous one (saver)
    lv = e.db.kv_get("track_levels"); lv[dev]["until"] = time.time() - 1; e.db.kv_set("track_levels", lv)
    assert L.level(dev) == "saver" and L.commands_for(dev)[0]["configuration"]["monitoring"] == 1
    L.set_level(dev, "")
    assert L.level(dev) == "" and L.commands_for(dev) == []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as cl:
        L.set_level(dev, "balanced")
        r = await cl.post(f"/api/presence/{key}", json={"_type": "location", "lat": PARIS[0], "lon": PARIS[1], "tst": int(time.time())})
        assert r.json()[0]["configuration"]["locatorDisplacement"] == 100, r.json()
        L.set_level(dev, "")

    # geocoding is cached per ~100 m cell
    n = len(geocalls)
    await e.locations.address(*PARIS)
    assert len(geocalls) == n

    # tools
    async def run(name, args):
        out = await e.tools.get(name).handler(args, None)
        return out if isinstance(out, str) else out.content if hasattr(out, "content") else str(out)
    loc = await run("locate_phone", {})
    assert "Paris" in loc and "from home" in loc and "openstreetmap.org" in loc, loc
    day = datetime.fromtimestamp(t0, e.tz)
    hist = await e.locations.describe_day(d["name"], day)
    assert "Home" in hist and "Work" in hist and "travelled" in hist, hist
    assert "No locations" in await run("location_history", {"day": "2001-01-01"})
    out = await run("place_set", {"name": "Gym", "where": "35.80, -78.70", "radius_m": 120})
    assert "Saved place Gym" in out and any(x.startswith("Gym =") for x in e.settings.places), out
    out = await run("place_set", {"name": "Hotel", "here": True})
    assert "Saved place Hotel" in out
    assert await e.locations.place_at(*PARIS) == "Hotel"
    await run("place_set", {"name": "Gym", "remove": True})
    assert not any(x.startswith("Gym =") for x in e.settings.places)

    # tracking off → no history, presence still works
    e.settings.location_tracking = False
    before = e.db.query("SELECT COUNT(*) n FROM location_history")[0]["n"]
    await e.presence.gps_update(key, *HOME, 10)
    assert e.db.query("SELECT COUNT(*) n FROM location_history")[0]["n"] == before

    # dashboard feed shows place events once (no duplicate notification entry)
    e.db.log("notification", {"title": "Places", "body": "Simeon arrived at Work."})
    feed = e.dashboard.feed()
    assert sum("arrived at Work" in f["title"] for f in feed) == 1 and any(f["tag"] == "place" for f in feed), feed
    print("locations: all checks passed")

asyncio.run(main())
