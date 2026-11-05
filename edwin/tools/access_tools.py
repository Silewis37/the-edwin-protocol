"""Owner-only: set what family, partners and staff may use, their phone numbers, PIN and rules."""
from __future__ import annotations

from ..access import AREAS, PRESETS, VERIFY
from .base import Tool, ToolResult, schema


def tools(edwin) -> list[Tool]:
    async def access_set(a, ctx):
        name = a["person"]
        if not edwin.people.get(name):
            edwin.people.upsert(name, "member")
        ch: dict = {}
        if a.get("preset"):
            ch["preset"] = a["preset"]
        prof = edwin.access.profile(edwin.people.get(name)["id"]) or {}
        allow = set(prof.get("allow") or (PRESETS.get(a.get("preset") or "", {}).get("allow") or []))
        if a.get("grant") or a.get("revoke"):
            allow |= set(a.get("grant") or [])
            allow -= set(a.get("revoke") or [])
            ch["allow"] = sorted(allow)
            ch["apply_preset"] = False if not a.get("preset") else True
        for k in ("rules", "verify", "phones", "pin", "phone_access", "reminder_calls", "google"):
            if a.get(k) is not None:
                ch[k] = a[k]
        if a.get("append_rule"):
            ch["rules"] = ((prof.get("rules") or "") + "\n" + a["append_rule"]).strip()
        try:
            p = edwin.access.set_profile(name, ch)
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        can = ", ".join(AREAS[x]["label"] for x in p.get("allow", []))
        return (f"{name}: {can or 'conversation only'}. Calls: {', '.join(p.get('phones') or []) or 'no number'}"
                f", check = {VERIFY.get(p.get('verify'), '')}{', PIN set' if p.get('has_pin') else ''}."
                + (f" Rules: {p['rules']}" if p.get("rules") else ""))

    async def access_show(a, ctx):
        rows = edwin.access.summary()
        if a.get("person"):
            rows = [r for r in rows if r["name"].lower() == a["person"].lower()]
        out = []
        for r in rows:
            if r["role"] == "owner":
                out.append(f"- {r['name']}: owner (everything)")
            elif not r.get("allow") and not r.get("preset"):
                out.append(f"- {r['name']}: {r['role']} (no access profile)")
            else:
                out.append(f"- {r['name']}: {', '.join(AREAS[x]['label'] for x in r.get('allow', []))}"
                           f"{' · calls from ' + ', '.join(r['phones']) if r.get('phones') else ''}"
                           f"{' · PIN' if r.get('has_pin') else ''}{' · rules: ' + r['rules'] if r.get('rules') else ''}")
        return "\n".join(out) or "No one matches."

    areas = ", ".join(AREAS)
    return [
        Tool("access_set", "Owner only: set what someone may use and how they call Edwin. preset = "
             f"{'/'.join(PRESETS)}; grant/revoke areas ({areas}); rules (replace) or append_rule; phones; pin; "
             f"verify ({'/'.join(VERIFY)}); phone_access; reminder_calls; google (account nicknames they may use). "
             "Never read a PIN back aloud.",
             schema({"person": {"type": "string"}, "preset": {"type": "string", "enum": list(PRESETS)},
                     "grant": {"type": "array", "items": {"type": "string", "enum": list(AREAS)}},
                     "revoke": {"type": "array", "items": {"type": "string", "enum": list(AREAS)}},
                     "rules": {"type": "string"}, "append_rule": {"type": "string"},
                     "phones": {"type": "array", "items": {"type": "string"}}, "pin": {"type": "string"},
                     "verify": {"type": "string", "enum": list(VERIFY)}, "phone_access": {"type": "boolean"},
                     "reminder_calls": {"type": "boolean"}, "google": {"type": "array", "items": {"type": "string"}}},
                    ["person"]), access_set, min_role="owner", group="core", confirm="always",
             confirm_text=lambda a: "Change access for " + a["person"] + ": " + ", ".join(
                 f"{k}={'••••' if k == 'pin' else v}" for k, v in a.items() if k != "person")),
        Tool("access_show", "Owner only: who can use what (areas, phone numbers, PIN set, rules).",
             schema({"person": {"type": "string"}}), access_show, min_role="owner", group="core"),
    ]
