"""Presence tools: where are my phones, set distance zones, discover/calibrate Bluetooth."""
from __future__ import annotations

import json

from ..presence import fmt_dist
from .base import Tool, ToolContext, ToolResult, schema

UNIT_M = {"m": 1, "meter": 1, "meters": 1, "ft": 0.3048, "feet": 0.3048, "foot": 0.3048, "yd": 0.9144,
          "yards": 0.9144, "km": 1000, "mi": 1609.34, "mile": 1609.34, "miles": 1609.34}


def tools(edwin) -> list[Tool]:
    P = lambda: edwin.presence  # noqa: E731

    async def status(a, ctx):
        rows = P().summary()
        if not rows:
            return "No devices registered. Add phones in Settings → Presence (or ask me to add one)."
        return "\n".join(f"- {r['name']} ({r['owner'] or 'owner'}): {r['summary']}" for r in rows)

    async def device_set(a, ctx):
        d = P().upsert(a["name"], owner=a.get("owner"), kind=a.get("kind"), lan_host=a.get("lan_host"),
                       ble_id=a.get("ble_id"), ble_name=a.get("ble_name"))
        base = edwin.public_url()
        return (f"Device '{d['name']}' saved. Its private location webhook: {base}/api/presence/{d['webhook_key']} "
                "(set it up from Settings → Presence, which shows step-by-step phone instructions).")

    async def zone_set(a, ctx):
        d = P().get(a["device"])
        if not d:
            return ToolResult("Unknown device.", is_error=True)
        meters = float(a["distance"]) * UNIT_M.get(a.get("unit", "ft").lower(), 1)
        zones = [z for z in d["zones"] if z["name"].lower() != a["zone"].lower()]
        if not a.get("remove"):
            zones.append({"name": a["zone"].lower(), "max_m": round(meters, 2), "source": a.get("source", "any"),
                          "on_enter": a.get("on_enter", "none"), "on_exit": a.get("on_exit", "none"),
                          "cooldown_min": a.get("cooldown_min", 30)})
        P().upsert(d["name"], zones=sorted(zones, key=lambda z: z["max_m"]))
        if a.get("remove"):
            return f"Removed zone {a['zone']}."
        return (f"Zone '{a['zone']}' for {d['name']}: within {fmt_dist(meters, edwin.settings.units)} "
                f"(source {a.get('source', 'any')}), on enter → {a.get('on_enter', 'none')}, on exit → {a.get('on_exit', 'none')}.")

    async def discover(a, ctx):
        found = await P().ble.scan(float(a.get("seconds", 8)))
        if not P().ble.available:
            return ToolResult(P().ble.error, is_error=True)
        if not found:
            return "No Bluetooth devices heard."
        return "\n".join(f"- {f['name'] or '(no name)'} · {f['address']} · RSSI {f['rssi']}"
                         + (f" · iBeacon {f['ibeacon']}" if f.get("ibeacon") else "") for f in found[:30])

    async def calibrate(a, ctx):
        r = await P().calibrate(a["device"], float(a.get("seconds", 10)))
        return json.dumps(r)

    def pick(name):
        devs = [d for d in P().devices() if d["state"].get("lat") is not None]
        if not devs:
            return None, ("No phone has sent a GPS location yet. Set up OwnTracks (Settings → Presence → "
                          "Track anywhere) so I can see where it is.")
        if name:
            n = name.lower()
            for d in devs:
                if n in (d["name"].lower(), (d["owner"] or "").lower()) or n in d["name"].lower():
                    return d, None
            return None, f"No tracked phone called '{name}'. Tracked: {', '.join(d['name'] for d in devs)}."
        return max(devs, key=lambda d: d["state"].get("loc_ts", 0)), None

    async def locate(a, ctx):
        from datetime import datetime
        from ..locations import haversine_m
        d, err = pick(a.get("device", ""))
        if err:
            return err
        st, s = d["state"], edwin.settings
        L = edwin.locations
        if not st.get("city"):
            addr = await L.address(st["lat"], st["lon"])
            st.update({"city": addr.get("label", ""), "street": addr.get("street", "")})
        age_min = (datetime.now().timestamp() - st.get("loc_ts", 0)) / 60
        age = ("just now" if age_min < 2 else f"{int(age_min)} min ago" if age_min < 90
               else f"{age_min / 60:.1f} h ago" if age_min < 2880 else f"{age_min / 1440:.0f} days ago")
        where = st.get("place") or ", ".join(x for x in (st.get("street"), st.get("city")) if x) \
            or f"{st['lat']:.5f}, {st['lon']:.5f}"
        parts = [f"{d['name']}{' (' + d['owner'] + ')' if d['owner'] else ''} is at {where}"
                 + (f" in {st['city']}" if st.get("place") and st.get("city") else "") + f" (updated {age}"
                 + (f", ±{fmt_dist(st['loc_acc'], s.units)}" if st.get("loc_acc") else "") + ")."]
        hl = (s.home_lat, s.home_lon) if (s.home_lat or s.home_lon) else None
        if hl and st.get("place") != "Home":
            parts.append(f"{fmt_dist(haversine_m(st['lat'], st['lon'], *hl), s.units)} from home.")
        if st.get("vel") and st["vel"] > 3:
            v = st["vel"] * (0.621 if s.units == "imperial" else 1)
            parts.append(f"Moving at about {v:.0f} {'mph' if s.units == 'imperial' else 'km/h'}.")
        if st.get("batt") is not None:
            parts.append(f"Battery {st['batt']:.0f}%{' (charging)' if st.get('charging') else ''}.")
        if age_min > 10:
            L.request_fix(d["name"])
            parts.append("That's not very fresh, so I've asked the phone for a new fix — it arrives the next time it "
                         "checks in.")
        parts.append(f"Map: https://www.openstreetmap.org/?mlat={st['lat']:.5f}&mlon={st['lon']:.5f}#map=16/"
                     f"{st['lat']:.5f}/{st['lon']:.5f}")
        return " ".join(parts)

    async def history(a, ctx):
        from datetime import datetime, timedelta
        d, err = pick(a.get("device", ""))
        if err:
            return err
        day = edwin.now()
        w = str(a.get("day", "today")).strip().lower()
        if w == "yesterday":
            day -= timedelta(days=1)
        elif w not in ("", "today"):
            try:
                day = datetime.fromisoformat(w).replace(tzinfo=edwin.tz)
            except ValueError:
                return ToolResult("day must be today, yesterday or YYYY-MM-DD", is_error=True)
        return await edwin.locations.describe_day(d["name"], day)

    async def places_set(a, ctx):
        from ..locations import parse_place
        name = a["name"].strip()
        lst = [x for x in (edwin.settings.places or []) if not str(x).split("=")[0].strip().lower() == name.lower()]
        if not a.get("remove"):
            if a.get("here"):
                d, err = pick(a.get("device", ""))
                if err:
                    return err
                where = f"{d['state']['lat']:.6f}, {d['state']['lon']:.6f}"
            else:
                where = a.get("where", "").strip()
            line = f"{name} = {where}, {int(a.get('radius_m') or 150)}"
            if not where or not parse_place(line):
                return ToolResult("Give an address, 'lat, lon', or here=true.", is_error=True)
            lst.append(line)
        from ..config import update_settings
        update_settings({"places": lst})
        edwin.settings.places = lst
        if a.get("remove"):
            return f"Removed place {name}."
        pl = [p for p in await edwin.locations.places() if p["name"] == name]
        if not pl:
            return ToolResult(f"Saved, but I couldn't find '{a.get('where')}' on the map. Try a fuller address.",
                              is_error=True)
        return f"Saved place {name} ({pl[0]['lat']:.5f}, {pl[0]['lon']:.5f}, radius {int(pl[0]['radius'])} m). " \
               "I'll note arrivals and departures."

    async def tracking(a, ctx):
        from ..locations import LEVELS
        d, err = pick(a.get("device", ""))
        if err:
            return err
        lvl = a["level"]
        if lvl == "default":
            lvl = ""
        try:
            edwin.locations.set_level(d["name"], lvl, a.get("minutes"))
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        if lvl == "live":
            edwin.locations.request_fix(d["name"])
        what = LEVELS[lvl]["label"] if lvl else "the app's own setting"
        for_ = f" for {int(a['minutes'])} minutes" if a.get("minutes") else ""
        return (f"{d['name']} set to {what}{for_}. The phone picks it up the next time it checks in (OwnTracks needs "
                "'Remote configuration' allowed; otherwise change the mode in the app).")

    actions = ("greet | protocol:<name> | notify | say:<text> | lock | none")
    return [
        Tool("presence_status", "Where the registered phones/devices are: zone (desk/room/home/nearby/away) and distance.",
             schema({}), status, group="core"),
        Tool("device_register", "Register or update a phone/device for presence (Wi-Fi host/IP/MAC, Bluetooth "
             "address/name/iBeacon UUID).",
             schema({"name": {"type": "string"}, "owner": {"type": "string"},
                     "kind": {"type": "string", "enum": ["iphone", "android", "watch", "tag", "other"]},
                     "lan_host": {"type": "string"}, "ble_id": {"type": "string"}, "ble_name": {"type": "string"}},
                    ["name"]), device_set, min_role="owner", group="core"),
        Tool("presence_zone_set", f"Create/change/remove a distance zone for a device, e.g. 'desk' within 6 ft via "
             f"Bluetooth → greet; 'home' within 500 ft → protocol:welcome home. Actions: {actions}.",
             schema({"device": {"type": "string"}, "zone": {"type": "string"}, "distance": {"type": "number"},
                     "unit": {"type": "string", "description": "ft, m, yd, mi, km"},
                     "source": {"type": "string", "enum": ["any", "ble", "lan", "gps"]},
                     "on_enter": {"type": "string"}, "on_exit": {"type": "string"},
                     "cooldown_min": {"type": "number"}, "remove": {"type": "boolean"}},
                    ["device", "zone"]), zone_set, min_role="owner", group="core"),
        Tool("locate_phone", "Where a tracked phone is right now, anywhere in the world (named place, street, city, "
             "distance from home, speed, battery, map link). Default: the most recently updated phone.",
             schema({"device": {"type": "string", "description": "device or owner name"}}), locate,
             min_role="owner", group="core"),
        Tool("location_history", "Where a tracked phone went on a day: stops with times and distance travelled.",
             schema({"device": {"type": "string"}, "day": {"type": "string",
                                                           "description": "today, yesterday or YYYY-MM-DD"}}),
             history, min_role="owner", group="core"),
        Tool("place_set", "Save (or remove) a named place like Work, Gym or Mom's for arrive/leave alerts and "
             "history. Use where= an address or 'lat, lon', or here=true for the phone's current spot.",
             schema({"name": {"type": "string"}, "where": {"type": "string"}, "here": {"type": "boolean"},
                     "device": {"type": "string"}, "radius_m": {"type": "number"}, "remove": {"type": "boolean"}},
                    ["name"]), places_set, min_role="owner", group="core"),
        Tool("location_tracking", "Change how often a tracked phone reports its location: saver (battery-friendly), "
             "balanced, live (every ~30 s, heavy on battery) or default (the app's own setting). minutes = only for a "
             "while (e.g. live for 60 minutes during a trip), then back.",
             schema({"device": {"type": "string"}, "level": {"type": "string", "enum": ["saver", "balanced", "live", "default"]},
                     "minutes": {"type": "number"}}, ["level"]), tracking, min_role="owner", group="core"),
        Tool("bluetooth_discover", "Scan for nearby Bluetooth devices (to find the user's phone).",
             schema({"seconds": {"type": "number"}}), discover, min_role="owner", group="core"),
        Tool("bluetooth_calibrate", "Calibrate Bluetooth distance: the user holds their phone 3 ft (1 m) from the "
             "computer for ~10 seconds.", schema({"device": {"type": "string"}, "seconds": {"type": "number"}}, ["device"]),
             calibrate, min_role="owner", group="core"),
    ]
