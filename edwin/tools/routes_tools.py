"""Route planning: one or more stops, optionally put in the fastest order, with distance, travel time, a 'leave by'
time and a Google Maps link that opens turn-by-turn navigation on any phone. Free (OpenStreetMap + OSRM), no API key.

Sending the route is left to the normal messaging tools (sms_send, email_send, telegram_send, notify), so their
approval rules still apply."""
from __future__ import annotations

import asyncio
import re
import time
import urllib.parse
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from .base import Tool, schema

if TYPE_CHECKING:
    from ..app import Edwin

HERE = {"here", "me", "my location", "current location", "where i am", "my phone", "my current location"}
MODES = {"car": ("driving", "https://router.project-osrm.org", "driving"),
         "bike": ("bicycling", "https://routing.openstreetmap.de/routed-bike", "driving"),
         "walk": ("walking", "https://routing.openstreetmap.de/routed-foot", "driving"),
         "transit": ("transit", "", "")}
NOMINATIM_PAUSE = 1.0
MAX_STOPS = 10           # Google Maps links open at most 9 stops in between on phones


def google_link(origin: str | None, destination: str, waypoints: list[str], mode: str = "car") -> str:
    """A Google Maps directions link. No origin = start from wherever the phone opening it is."""
    q = {"api": "1", "destination": destination, "travelmode": MODES.get(mode, MODES["car"])[0]}
    if origin:
        q["origin"] = origin
    if waypoints:
        q["waypoints"] = "|".join(waypoints)
    return "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote, safe=",")


def parse_time(text: str, now: datetime | None = None) -> datetime | None:
    """'5:30 pm', '17:30', '2026-11-14 09:00' → the next such time."""
    now = now or datetime.now()
    t = (text or "").strip().lower().replace(".", "")
    if not t:
        return None
    try:
        return datetime.fromisoformat(t.replace(" ", "T") if re.match(r"\d{4}-\d\d-\d\d \d", t) else t)
    except ValueError:
        pass
    m = re.match(r"^(\d{1,2})(?::(\d\d))?\s*(am|pm)?$", t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    d = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    return d if d > now else d + timedelta(days=1)


def clock(d: datetime) -> str:
    """5:30 PM (strftime's %-I doesn't exist on Windows)."""
    return f"{d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def fmt_dur(sec: float) -> str:
    m = int(round(sec / 60))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min" if m % 60 else f"{m // 60} h"


def phone_of(edwin: "Edwin", person) -> dict | None:
    """The person's own tracked phone (for the owner, else the most recently updated one), if it has a fix."""
    try:
        devs = [d for d in edwin.presence.devices() if d["state"].get("lat") is not None]
    except Exception:
        return None
    name = (getattr(person, "name", "") or "").lower()
    mine = [d for d in devs if (d.get("owner") or "").lower() == name]
    if not mine and getattr(person, "role", "") == "owner":
        mine = devs
    return max(mine, key=lambda d: d["state"].get("loc_ts", 0)) if mine else None


async def lookup(edwin: "Edwin", q: str, near: tuple[float, float] | None) -> tuple[float, float, str] | None:
    """An address or business → (lat, lon, name). OpenStreetMap first (biased towards `near`), then the
    city-level geocoder."""
    hit = await nominatim(edwin, q, near)
    if not hit:
        try:
            hit = await edwin.geocode(q)
        except Exception:
            hit = None
    return hit


async def nominatim(edwin: "Edwin", q: str, near: tuple[float, float] | None) -> tuple[float, float, str] | None:
    cache = edwin.db.kv_get("route_geocache", {}) or {}
    key = f"{q.lower().strip()}|{round(near[0], 1) if near else ''},{round(near[1], 1) if near else ''}"
    if key in cache:
        return tuple(cache[key])  # type: ignore[return-value]
    params = {"q": q, "format": "jsonv2", "limit": 1}
    if near:   # prefer matches around the trip ("Starbucks" = a nearby one), without excluding farther ones
        params.update({"viewbox": f"{near[1] - 0.6},{near[0] + 0.6},{near[1] + 0.6},{near[0] - 0.6}",
                       "bounded": 0})
    r = await edwin.http.get("https://nominatim.openstreetmap.org/search", params=params, timeout=15)
    j = r.json() if r.status_code == 200 else []
    await asyncio.sleep(NOMINATIM_PAUSE)   # Nominatim's fair-use limit: one request a second
    if not j:
        return None
    out = (float(j[0]["lat"]), float(j[0]["lon"]), j[0].get("name") or j[0]["display_name"].split(",")[0])
    cache[key] = list(out)
    if len(cache) > 500:
        cache = dict(list(cache.items())[-400:])
    edwin.db.kv_set("route_geocache", cache)
    return out


def tools(edwin: "Edwin") -> list[Tool]:
    def dist(m: float) -> str:
        return f"{m / 1609.344:.1f} mi" if edwin.settings.units == "imperial" else f"{m / 1000:.1f} km"

    async def resolve(text: str, ctx, near) -> dict:
        """A stop → {label, lat, lon, link (what goes in the Google link; None = 'your location')}."""
        t = (text or "").strip()
        low = t.lower()
        if not t or low in HERE:
            d = phone_of(edwin, ctx.person)
            if d:
                st = d["state"]
                return {"label": "your location", "lat": st["lat"], "lon": st["lon"], "link": None, "here": True}
            raise ValueError("I don't know where you are right now (no tracked phone has a location). Tell me the "
                             "starting address, or set up OwnTracks in Settings → Presence.")
        pid = edwin.contacts.owner_of(ctx.person)
        saved = edwin.addresses.find(pid, t)
        if saved:
            if saved.get("lat") is not None:
                return {"label": saved["name"], "lat": saved["lat"], "lon": saved["lon"], "link": saved["address"]}
            hit = await lookup(edwin, saved["address"], near)
            if not hit:
                raise ValueError(f"I couldn't find your saved address for {saved['name']} ({saved['address']}) on "
                                 "the map. Check it in Settings → Contacts → Saved addresses.")
            return {"label": saved["name"], "lat": hit[0], "lon": hit[1], "link": saved["address"]}
        if low in ("home", "my house", "the house"):
            lat, lon, _ = await edwin.home_coords()
            return {"label": "Home", "lat": lat, "lon": lon, "link": f"{lat:.6f},{lon:.6f}"}
        for p in await edwin.locations.places():
            if p["name"].lower() == low:
                return {"label": p["name"], "lat": p["lat"], "lon": p["lon"],
                        "link": p.get("address") or f"{p['lat']:.6f},{p['lon']:.6f}"}
        m = re.match(r"^\s*(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)\s*$", t)
        if m:
            return {"label": t, "lat": float(m.group(1)), "lon": float(m.group(2)), "link": t}
        ca = edwin.addresses.contact_address(pid, t)
        if ca:
            hit = await lookup(edwin, ca[1], near)
            if hit:
                return {"label": ca[0], "lat": hit[0], "lon": hit[1], "link": ca[1]}
        hit = await lookup(edwin, t, near)
        if not hit:
            raise ValueError(f"I couldn't find “{t}”. Try a full address or add the town.")
        return {"label": t if len(t) <= 40 else hit[2], "lat": hit[0], "lon": hit[1], "link": t}

    async def osrm(service: str, mode: str, pts: list[dict], **params) -> dict:
        _, base, prof = MODES[mode]
        coords = ";".join(f"{p['lon']:.6f},{p['lat']:.6f}" for p in pts)
        r = await edwin.http.get(f"{base}/{service}/v1/{prof}/{coords}", params={"overview": "false", **params},
                                 timeout=20)
        d = r.json()
        if d.get("code") != "Ok":
            raise ValueError(f"The routing service couldn't find a route ({d.get('message') or d.get('code')}).")
        return d

    async def route_plan(a, ctx):
        mode = a.get("mode") or "car"
        if mode not in MODES:
            mode = "car"
        stops_in = [str(x) for x in (a.get("stops") or []) if str(x).strip()]
        dest_in = str(a.get("destination") or "").strip()
        if not dest_in and stops_in:
            dest_in = stops_in.pop()
        if not dest_in:
            return "Where to? Give me a destination."
        if len(stops_in) > MAX_STOPS - 1:
            return f"That's too many stops for one Google Maps route (at most {MAX_STOPS - 1} in between). Split it in two."
        origin_in = str(a.get("origin") or "").strip()
        if not origin_in:
            ph = phone_of(edwin, ctx.person)
            origin_in = "here" if ph and time.time() - ph["state"].get("loc_ts", 0) < 3600 else "home"
        try:
            origin = await resolve(origin_in, ctx, None)
            near = (origin["lat"], origin["lon"])
            mids = [await resolve(s, ctx, near) for s in stops_in]
            dest = await resolve(dest_in, ctx, near)
        except ValueError as ex:
            return str(ex)

        notes = []
        if mids and a.get("optimize") and mode != "transit":
            try:
                t = await osrm("trip", mode, [origin, *mids, dest], source="first", destination="last",
                               roundtrip="false")
                order = sorted(range(len(mids)), key=lambda i: t["waypoints"][i + 1]["waypoint_index"])
                if order != list(range(len(mids))):
                    mids = [mids[i] for i in order]
                    notes.append("I reordered the stops to make the trip shortest.")
            except Exception:
                notes.append("(Couldn't work out the best order, so the stops are in the order you gave.)")

        pts = [origin, *mids, dest]
        names = " → ".join(p["label"] for p in pts)
        link = google_link(origin["link"], dest["link"] or f"{dest['lat']:.6f},{dest['lon']:.6f}",
                           [m["link"] or f"{m['lat']:.6f},{m['lon']:.6f}" for m in mids], mode)
        out = [f"Route ({mode}): {names}"]
        total = None
        if mode == "transit":
            out.append("Transit times aren't available here; the Google Maps link shows the schedules.")
        else:
            try:
                r = (await osrm("route", mode, pts))["routes"][0]
                total = r["duration"] + 60 * float(a.get("minutes_per_stop") or 0) * len(mids)
                if len(pts) > 2:
                    for i, leg in enumerate(r["legs"]):
                        out.append(f"  {i + 1}. {pts[i]['label']} → {pts[i + 1]['label']}: "
                                   f"{dist(leg['distance'])}, {fmt_dur(leg['duration'])}")
                out.append(f"Total: {dist(r['distance'])}, about {fmt_dur(r['duration'])} of travel"
                           + (f" (+{fmt_dur(total - r['duration'])} at stops)" if total > r["duration"] else "")
                           + " in typical traffic (live traffic isn't included; Google Maps shows it).")
            except Exception as ex:
                out.append(f"(Couldn't get the travel time: {ex})")
        when = parse_time(str(a.get("arrive_by") or ""))
        if when and total is not None:
            leave = when - timedelta(seconds=total) - timedelta(minutes=float(a.get("buffer_minutes", 10) or 0))
            out.append(f"To arrive by {clock(when)}, leave by {clock(leave)}"
                       + (" (that's already passed — you'd be late)" if leave < datetime.now() else "") + ".")
        dep = parse_time(str(a.get("depart_at") or ""))
        if dep and total is not None:
            out.append(f"Leaving at {clock(dep)}, you'd arrive around {clock(dep + timedelta(seconds=total))}.")
        out += notes
        out.append(f"Google Maps: {link}")
        if origin.get("here"):
            out.append("(The link starts from wherever the phone that opens it is.)")
        edwin.db.kv_set(f"last_route:{ctx.session_id}", {"text": names, "link": link, "at": time.time()})
        out.append("To send it, put the link in sms_send / email_send / telegram_send / notify (or show it with "
                   "hud_display). Speak only the summary, never the URL.")
        return "\n".join(out)

    return [
        Tool("route_plan",
             "Plan a route and make a Google Maps link that opens turn-by-turn directions. One destination or "
             "several stops (errands, deliveries, a road trip), by car, bike, walking or transit. Gives distance, "
             "travel time per leg and in total, the best order of stops (optimize=true), when to leave to arrive by a "
             "time, and the link. Places: an address, a business ('Home Depot' finds one near the route), 'home', a "
             "saved address or place (Mom's, Work, Gym), a contact's address ('John's house'), or 'here' for the person's phone "
             "location (save new ones with address_save). origin defaults to where they are "
             "(else home). To send the route, pass the link to sms_send, email_send, telegram_send or notify.",
             schema({"destination": {"type": "string"},
                     "stops": {"type": "array", "items": {"type": "string"},
                               "description": "places to go through on the way, in order (destination last if no "
                                              "destination is given)"},
                     "origin": {"type": "string"},
                     "mode": {"type": "string", "enum": list(MODES)},
                     "optimize": {"type": "boolean", "description": "reorder the stops for the shortest trip"},
                     "arrive_by": {"type": "string", "description": "e.g. '5:30 pm' or '2026-11-14 09:00'"},
                     "depart_at": {"type": "string"},
                     "buffer_minutes": {"type": "number", "description": "spare time when using arrive_by (default 10)"},
                     "minutes_per_stop": {"type": "number", "description": "time spent at each stop in between"}}),
             route_plan, group="maps", min_role="guest"),
    ]
