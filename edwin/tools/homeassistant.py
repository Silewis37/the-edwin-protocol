"""Home Assistant: lights, climate, locks, scenes, sensors."""
from __future__ import annotations

import json

from .base import Tool, ToolResult, schema

SENSITIVE_DOMAINS = {"lock", "alarm_control_panel", "cover", "garage", "siren"}


def tools(edwin) -> list[Tool]:
    def h():
        return {"Authorization": f"Bearer {edwin.settings.homeassistant_token}", "Content-Type": "application/json"}

    def url(p: str) -> str:
        return edwin.settings.homeassistant_url.rstrip("/") + p

    async def states(a, ctx):
        r = await edwin.http.get(url("/api/states"), headers=h(), timeout=20)
        r.raise_for_status()
        rows = r.json()
        dom = a.get("domain")
        q = (a.get("query") or "").lower()
        out = []
        for s in rows:
            eid = s["entity_id"]
            if dom and not eid.startswith(dom + "."):
                continue
            name = s["attributes"].get("friendly_name", eid)
            if q and q not in eid.lower() and q not in name.lower():
                continue
            unit = s["attributes"].get("unit_of_measurement", "")
            out.append(f"{eid} ({name}): {s['state']}{(' ' + unit) if unit else ''}")
        return "\n".join(out[:150]) or "No matching entities."

    async def call(a, ctx):
        domain, service = a["domain"], a["service"]
        data = dict(a.get("data") or {})
        if a.get("entity_id"):
            data["entity_id"] = a["entity_id"]
        r = await edwin.http.post(url(f"/api/services/{domain}/{service}"), headers=h(), json=data, timeout=20)
        if r.status_code >= 400:
            return ToolResult(f"Home Assistant {r.status_code}: {r.text[:300]}", is_error=True)
        return f"Done: {domain}.{service} {data.get('entity_id', '')}"

    return [
        Tool("home_states", "List Home Assistant devices/sensors and their states (filter by domain like 'light', "
             "'sensor', 'climate', 'lock', or a name).",
             schema({"domain": {"type": "string"}, "query": {"type": "string"}}), states, group="homeassistant"),
        Tool("home_control", "Call a Home Assistant service, e.g. light.turn_on {entity_id, brightness_pct, color_name}, "
             "climate.set_temperature {temperature}, scene.turn_on, lock.lock, cover.open_cover, media_player.volume_set.",
             schema({"domain": {"type": "string"}, "service": {"type": "string"}, "entity_id": {"type": "string"},
                     "data": {"type": "object"}}, ["domain", "service"]), call, group="homeassistant",
             confirm=lambda a: "always" if a.get("domain") in SENSITIVE_DOMAINS else "never",
             confirm_text=lambda a: json.dumps(a, indent=1)),
    ]
