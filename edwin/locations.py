"""Worldwide phone tracking (like Life360, but private): OwnTracks / Shortcuts / MacroDroid send GPS fixes to Edwin.

Stores a location history (kept for `location_history_days`), resolves place names (OpenStreetMap), watches named
places (Work, Gym, Mom's…) for arrive/leave alerts, and summarises where someone has been.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.locations")

SCHEMA = """
CREATE TABLE IF NOT EXISTS location_history(
  id INTEGER PRIMARY KEY, device TEXT NOT NULL, ts REAL NOT NULL, lat REAL, lon REAL, acc REAL,
  batt REAL, vel REAL, place TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS loc_dev_ts ON location_history(device, ts);
"""


def haversine_m(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def parse_place(line: str) -> dict | None:
    """'Work = 35.91, -79.05, 150'  or  'Gym = 123 Main St, Raleigh NC, 100'  (radius in metres, default 150)."""
    if "=" not in line:
        return None
    name, rest = (x.strip() for x in line.split("=", 1))
    if not name or not rest:
        return None
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*(?:,\s*(\d+(?:\.\d+)?)\s*(m|ft)?)?\s*", rest)
    if m:
        r = float(m.group(3) or 150) * (0.3048 if m.group(4) == "ft" else 1)
        return {"name": name, "lat": float(m.group(1)), "lon": float(m.group(2)), "radius": r}
    m = re.fullmatch(r"(.+?)(?:,\s*(\d+(?:\.\d+)?)\s*(m|ft)?)?\s*", rest)
    r = float(m.group(2) or 150) * (0.3048 if m.group(3) == "ft" else 1) if m else 150
    return {"name": name, "address": (m.group(1) if m else rest).strip(), "radius": r}


# How often OwnTracks reports. Edwin sends the chosen level to the app in his reply to its next update
# (needs "Remote configuration" allowed in OwnTracks); the phone card also shows how to set it by hand.
LEVELS = {
    "saver": {"label": "Battery saver", "desc": "About every 500 m or few minutes while moving (1–3% battery a day)",
              "config": {"monitoring": 1, "locatorDisplacement": 500, "locatorInterval": 900}},
    "balanced": {"label": "Balanced", "desc": "About every 100 m or 2 minutes while moving (roughly 5–10% a day)",
                 "config": {"monitoring": 2, "locatorDisplacement": 100, "locatorInterval": 120,
                            "moveModeLocatorInterval": 60}},
    "live": {"label": "Live", "desc": "About every 25 m or 30 seconds — like Life360 driving mode (heavy on battery)",
             "config": {"monitoring": 2, "locatorDisplacement": 25, "locatorInterval": 30,
                        "moveModeLocatorInterval": 15}},
}


class Locations:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        edwin.db.conn.executescript(SCHEMA)
        self._geo_lock = asyncio.Lock()
        self._last_geo = 0.0
        self._pruned = 0.0

    @property
    def s(self):
        return self.edwin.settings

    # ── named places ──
    async def places(self) -> list[dict]:
        out = []
        cache = self.edwin.db.kv_get("place_geocache", {}) or {}
        for line in self.s.places or []:
            p = parse_place(str(line))
            if not p:
                continue
            if "address" in p:
                hit = cache.get(p["address"].lower())
                if not hit:
                    try:
                        hit = list(await self.edwin.geocode(p["address"]))[:2]
                        cache[p["address"].lower()] = hit
                        self.edwin.db.kv_set("place_geocache", cache)
                    except Exception:
                        continue
                p["lat"], p["lon"] = hit[0], hit[1]
            out.append(p)
        if self.s.home_lat or self.s.home_lon:
            out.append({"name": "Home", "lat": self.s.home_lat, "lon": self.s.home_lon, "radius": 150})
        return out

    async def place_at(self, lat: float, lon: float, acc: float | None = None) -> str:
        best = None
        for p in await self.places():
            d = haversine_m(lat, lon, p["lat"], p["lon"])
            if d <= p["radius"] + min(acc or 0, 100) and (best is None or d < best[0]):
                best = (d, p["name"])
        return best[1] if best else ""

    # ── reverse geocoding (OpenStreetMap Nominatim; ≤1 request/s, cached ~100 m) ──
    async def address(self, lat: float, lon: float) -> dict:
        key = f"{lat:.3f},{lon:.3f}"
        cache = self.edwin.db.kv_get("revgeo", {}) or {}
        if key in cache:
            return cache[key]
        async with self._geo_lock:
            wait = 1.1 - (time.time() - self._last_geo)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_geo = time.time()
            try:
                r = await self.edwin.http.get("https://nominatim.openstreetmap.org/reverse", timeout=10,
                                              params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 16,
                                                      "addressdetails": 1},
                                              headers={"User-Agent": "Edwin personal assistant (self-hosted)"})
                a = r.json().get("address", {})
            except Exception:
                return {}
        city = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or a.get("county") or ""
        region = a.get("state") or a.get("region") or ""
        country = a.get("country_code", "").upper()
        street = " ".join(x for x in (a.get("house_number"), a.get("road")) if x)
        out = {"street": street, "area": a.get("suburb") or a.get("neighbourhood") or "", "city": city,
               "region": region, "country": country,
               "label": ", ".join(x for x in (city, region if country in ("US", "CA", "AU") else a.get("country", ""))
                                  if x)}
        if len(cache) > 3000:
            cache = dict(list(cache.items())[-2000:])
        cache[key] = out
        self.edwin.db.kv_set("revgeo", cache)
        return out

    # ── recording ──
    async def record(self, device: dict, lat: float, lon: float, *, acc=None, batt=None, vel=None, ts=None,
                     charging=None) -> None:
        """Called for every GPS fix. Updates the device's live location and history; fires place alerts."""
        st = device["state"]
        ts = float(ts or time.time())
        newest = ts >= st.get("loc_ts", 0) - 1
        self.edwin.db.insert("INSERT INTO location_history(device,ts,lat,lon,acc,batt,vel) VALUES(?,?,?,?,?,?,?)",
                             (device["name"], ts, lat, lon, acc, batt, vel))
        if not newest:
            return                      # a delayed point from the phone's queue: history only
        prev_place = st.get("place", "")
        moved = haversine_m(lat, lon, st.get("geo_lat", 0), st.get("geo_lon", 0)) if st.get("geo_lat") else 1e9
        st.update({"lat": lat, "lon": lon, "loc_ts": ts, "loc_acc": acc})
        if batt is not None:
            st["batt"] = batt
        if vel is not None:
            st["vel"] = vel
        if charging is not None:
            st["charging"] = charging
        st["place"] = await self.place_at(lat, lon, acc)
        first = not st.get("place_init")
        st["place_init"] = True
        if moved > 250 or not st.get("city"):
            a = await self.address(lat, lon)
            if a:
                st.update({"city": a.get("label", ""), "street": a.get("street", ""), "geo_lat": lat, "geo_lon": lon})
        if st["place"] != prev_place and not first:
            await self._place_change(device, prev_place, st["place"])
        if time.time() - self._pruned > 3600:
            self._pruned = time.time()
            days = int(self.s.location_history_days or 30)
            self.edwin.db.execute("DELETE FROM location_history WHERE ts < ?", (time.time() - days * 86400,))

    async def _place_change(self, device: dict, old: str, new: str) -> None:
        if not old and not new or {old, new} <= {"Home", ""}:
            return                       # home arrivals/departures are already handled by presence zones
        who = device.get("owner") or device["name"]
        if new:
            msg, title = f"{who} arrived at {new}.", f"{who} arrived at {new}"
        else:
            msg, title = f"{who} left {old}.", f"{who} left {old}"
        self.edwin.db.log("place", {"device": device["name"], "who": who, "from": old, "to": new, "title": title})
        if self.s.place_alerts:
            await self.edwin.notify("Places", msg, speak=False)
        routines = getattr(self.edwin, "routines", None)
        if routines is not None:
            if old:
                await routines.on_place(who, old, "leave")
            if new:
                await routines.on_place(who, new, "arrive")

    # ── reading ──
    def history(self, device: str, start: float, end: float) -> list[dict]:
        return self.edwin.db.query("SELECT ts, lat, lon, acc, batt, vel FROM location_history WHERE device=? AND ts>=? "
                                   "AND ts<? ORDER BY ts", (device, start, end))

    def stays(self, points: list[dict], radius: float = 250, min_minutes: float = 10) -> list[dict]:
        """Group a day's points into places someone stayed (≥ min_minutes within radius)."""
        out, cur = [], []
        for p in points:
            if cur and haversine_m(p["lat"], p["lon"], cur[0]["lat"], cur[0]["lon"]) > radius:
                if (cur[-1]["ts"] - cur[0]["ts"]) / 60 >= min_minutes:
                    out.append(cur)
                cur = []
            cur.append(p)
        if cur and (cur[-1]["ts"] - cur[0]["ts"]) / 60 >= min_minutes:
            out.append(cur)
        return [{"lat": sum(x["lat"] for x in g) / len(g), "lon": sum(x["lon"] for x in g) / len(g),
                 "start": g[0]["ts"], "end": g[-1]["ts"]} for g in out]

    def distance_m(self, points: list[dict]) -> float:
        return sum(haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(points, points[1:])
                   if (b.get("acc") or 0) < 200)

    async def describe_day(self, device: str, day: datetime) -> str:
        tz = self.edwin.tz
        start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        pts = self.history(device, start.timestamp(), (start + timedelta(days=1)).timestamp())
        if not pts:
            return f"No locations recorded for {device} on {start:%A %d %B}."
        lines = []
        for s in self.stays(pts):
            name = await self.place_at(s["lat"], s["lon"]) or (await self.address(s["lat"], s["lon"])).get("street") \
                or (await self.address(s["lat"], s["lon"])).get("label", f"{s['lat']:.4f}, {s['lon']:.4f}")
            a = datetime.fromtimestamp(s["start"], tz).strftime("%I:%M %p").lstrip("0")
            b = datetime.fromtimestamp(s["end"], tz).strftime("%I:%M %p").lstrip("0")
            lines.append(f"- {a}–{b}: {name}")
        km = self.distance_m(pts) / 1000
        dist = f"{km * 0.621:.1f} miles" if self.s.units == "imperial" else f"{km:.1f} km"
        return (f"{device} on {start:%A %d %B}: {len(pts)} location fixes, about {dist} travelled.\n" +
                ("\n".join(lines) if lines else "No stops of 10 minutes or more."))

    # ── update frequency & on-demand fixes (OwnTracks commands in the webhook reply) ──
    def _levels(self) -> dict:
        return self.edwin.db.kv_get("track_levels", {}) or {}

    def level(self, device: str) -> str:
        """The chosen level ('' = not managed by Edwin: whatever the app is set to). Temporary levels expire."""
        v = self._levels().get(device)
        if isinstance(v, str):
            return v
        if not v:
            return ""
        if v.get("until") and time.time() > v["until"]:
            self.set_level(device, v.get("prev") or "")
            return v.get("prev") or ""
        return v.get("level", "")

    def level_until(self, device: str) -> float:
        v = self._levels().get(device)
        return float(v.get("until") or 0) if isinstance(v, dict) else 0.0

    def set_level(self, device: str, level: str, minutes: float | None = None) -> None:
        if level and level not in LEVELS:
            raise ValueError(f"level must be one of {', '.join(LEVELS)}")
        lv = self._levels()
        cur = lv.get(device)
        prev = (cur.get("prev") if isinstance(cur, dict) and cur.get("until") else
                cur.get("level") if isinstance(cur, dict) else cur) or ""
        if not level:
            lv.pop(device, None)
        elif minutes:
            lv[device] = {"level": level, "prev": prev or "saver", "until": time.time() + minutes * 60}
        else:
            lv[device] = {"level": level}
        self.edwin.db.kv_set("track_levels", lv)
        sent = self.edwin.db.kv_get("track_levels_sent", {}) or {}
        sent.pop(device, None)                 # send it at the next check-in
        self.edwin.db.kv_set("track_levels_sent", sent)

    def request_fix(self, device: str) -> None:
        req = self.edwin.db.kv_get("loc_requests", {}) or {}
        req[device] = time.time()
        self.edwin.db.kv_set("loc_requests", req)

    def commands_for(self, device: str) -> list[dict]:
        """OwnTracks cmd messages to return in the webhook reply."""
        out = []
        db = self.edwin.db
        lvl = self.level(device)
        sent = db.kv_get("track_levels_sent", {}) or {}
        # resend after 12 h in case the app ignored it (remote configuration off) and the user later turned it on
        if lvl and (sent.get(device, {}).get("level") != lvl or time.time() - sent.get(device, {}).get("ts", 0) > 43200):
            out.append({"_type": "cmd", "action": "setConfiguration",
                        "configuration": {"_type": "configuration", **LEVELS[lvl]["config"]}})
            sent[device] = {"level": lvl, "ts": time.time()}
            db.kv_set("track_levels_sent", sent)
        req = db.kv_get("loc_requests", {}) or {}
        if device in req:
            if time.time() - req[device] < 3600:
                out.append({"_type": "cmd", "action": "reportLocation"})
            req.pop(device)
            db.kv_set("loc_requests", req)
        return out

