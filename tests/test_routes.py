"""Route planning: stops, best order, leave-by time, Google Maps link, 'here' / home / saved places."""
import asyncio
import os
import sys
import tempfile
import urllib.parse
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none",
                   "EDWIN_HOME_LAT": "35.78", "EDWIN_HOME_LON": "-78.64"})

import edwin.tools.routes_tools as R  # noqa: E402
from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402
from edwin.tools.routes_tools import clock, google_link, parse_time  # noqa: E402

PLACES = {"lowe's": (35.80, -78.60), "bank of america": (35.70, -78.70), "costco": (35.85, -78.55),
          "1 main st, raleigh": (35.77, -78.64)}


class Resp:
    def __init__(self, j):
        self._j, self.status_code = j, 200

    def json(self):
        return self._j


calls = []


async def get(url, params=None, **kw):
    calls.append((url, params or {}))
    if "nominatim" in url:
        q = params["q"].lower()
        hit = PLACES.get(q)
        return Resp([{"lat": str(hit[0]), "lon": str(hit[1]), "name": params["q"], "display_name": params["q"]}]
                    if hit else [])
    n = url.rsplit("/", 1)[1].count(";") + 1
    if "/trip/" in url:   # stops given as origin, A, B, C, dest → best order C, A, B
        idx = {1: 2, 2: 3, 3: 1}
        return Resp({"code": "Ok", "waypoints": [{"waypoint_index": 0}] + [{"waypoint_index": idx[i]} for i in (1, 2, 3)]
                     + [{"waypoint_index": n - 1}]})
    return Resp({"code": "Ok", "routes": [{"distance": 16093.44 * (n - 1), "duration": 1200 * (n - 1),
                                           "legs": [{"distance": 16093.44, "duration": 1200}] * (n - 1)}]})


async def main():
    R.NOMINATIM_PAUSE = 0                               # no Nominatim pause in tests
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    e.apply_settings({"units": "imperial", "places": ["Work = 35.90, -78.80"]})
    e.http.get = get
    tool = e.tools.tools["route_plan"]
    ctx = ToolContext(e, "s1", owner)

    # ── link format ──
    u = google_link(None, "Costco", ["Lowe's", "35.1,-78.2"], "car")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
    assert u.startswith("https://www.google.com/maps/dir/?api=1") and "origin" not in q, u
    assert q["destination"] == ["Costco"] and q["waypoints"] == ["Lowe's|35.1,-78.2"] and q["travelmode"] == ["driving"]
    assert "travelmode=walking" in google_link("A", "B", [], "walk")

    # ── times (and no %-I, which crashes on Windows) ──
    now = datetime(2026, 11, 13, 14, 0)
    assert parse_time("5:30 pm", now) == datetime(2026, 11, 13, 17, 30)
    assert parse_time("9am", now) == datetime(2026, 11, 14, 9, 0)
    assert parse_time("17:05", now).hour == 17 and parse_time("nonsense", now) is None
    assert clock(datetime(2026, 1, 1, 0, 5)) == "12:05 AM" and clock(datetime(2026, 1, 1, 13, 0)) == "1:00 PM"

    # ── no phone location → starts from home; errands reordered; leave-by time ──
    out = await tool.handler({"stops": ["Lowe's", "Bank of America", "Costco"], "destination": "Work", "optimize": True,
                         "arrive_by": "11:59 pm", "buffer_minutes": 0}, ctx)
    assert "Home → Costco → Lowe's → Bank of America → Work" in out, out
    assert "reordered" in out and "Total: 40.0 mi, about 1 h 20 min" in out and "leave by 10:39 PM" in out, out
    link = out.split("Google Maps: ")[1].split()[0]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    assert q["origin"] == ["35.780000,-78.640000"] and q["destination"] == ["35.900000,-78.800000"], q
    assert q["waypoints"] == ["Costco|Lowe's|Bank of America"], q
    assert "sms_send" in out and e.db.kv_get("last_route:s1")["link"] == link
    # nearby businesses are searched around the trip
    nom = [p for u, p in calls if "nominatim" in u and p["q"] == "Costco"]
    assert nom and "viewbox" in nom[0], nom

    # ── 'here' = the speaker's phone; the link then starts wherever it's opened ──
    d = e.presence.upsert("Sam phone", owner="Sam")
    e.db.execute("UPDATE devices SET state=? WHERE id=?",
                 ('{"lat": 35.79, "lon": -78.65, "loc_ts": %d}' % int(datetime.now().timestamp()), d["id"]))
    out = await tool.handler({"destination": "1 Main St, Raleigh"}, ctx)
    assert "your location → 1 Main St, Raleigh" in out and "starts from wherever" in out, out
    q = urllib.parse.parse_qs(urllib.parse.urlparse(out.split("Google Maps: ")[1].split()[0]).query)
    assert "origin" not in q and q["destination"] == ["1 Main St, Raleigh"], q

    # ── errors are plain ──
    assert "couldn't find" in (await tool.handler({"destination": "Atlantis Mall"}, ctx)).lower()
    assert "Where to?" in await tool.handler({}, ctx)
    assert "too many stops" in await tool.handler({"stops": [f"s{i}" for i in range(12)]}, ctx)
    out = await tool.handler({"destination": "Costco", "origin": "home", "mode": "transit"}, ctx)
    assert "travelmode=transit" in out and "schedules" in out, out
    print("routes OK")


asyncio.run(main())
