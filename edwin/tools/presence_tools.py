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
        Tool("bluetooth_discover", "Scan for nearby Bluetooth devices (to find the user's phone).",
             schema({"seconds": {"type": "number"}}), discover, min_role="owner", group="core"),
        Tool("bluetooth_calibrate", "Calibrate Bluetooth distance: the user holds their phone 3 ft (1 m) from the "
             "computer for ~10 seconds.", schema({"device": {"type": "string"}, "seconds": {"type": "number"}}, ["device"]),
             calibrate, min_role="owner", group="core"),
    ]
