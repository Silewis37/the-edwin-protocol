"""HUD looks: saved in settings.hud_layouts as {"default": {...}, "<person name>": {...}}.

The HUD (web/js/hud_custom.js) applies them; this module validates them and lets Edwin change the look by voice.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

THEMES = {
    "arc": ("#8FE3FF", "#E8FBFF"), "hotrod": ("#FF6B4A", "#FFD9A0"), "friday": ("#B79CFF", "#F1EAFF"),
    "emerald": ("#5CF2B0", "#E6FFF4"), "amber": ("#FFB547", "#FFF1D6"), "ocean": ("#4DA8FF", "#DDEEFF"),
    "ghost": ("#DCE6EE", "#FFFFFF"),
}
THEME_WORDS = {"blue": "arc", "ice": "arc", "default": "arc", "jarvis": "arc", "red": "hotrod", "iron man": "hotrod",
               "orange": "hotrod", "purple": "friday", "violet": "friday", "green": "emerald", "gold": "amber",
               "yellow": "amber", "white": "ghost", "silver": "ghost", "grey": "ghost", "gray": "ghost"}
CHOICES = {
    "font": {"saira", "rajdhani", "orbitron", "exo", "oxanium", "system"},
    "density": {"comfortable", "compact"}, "background": {"grid", "glow", "scan", "plain"},
    "reactor": {"rings", "minimal", "orb", "hex", "radar", "atom", "gauge", "pulse", "star"}, "reactorSize": {"s", "m", "l", "hidden"},
    "layout": {"classic", "mirror", "focus"}, "clock": {"auto", "12", "24"},
}
PANELS = {"panel-systems", "panel-presence", "panel-contacts", "panel-power", "panel-tracking", "panel-upcoming",
          "tile-brief", "tile-monitor", "tile-timeline", "tile-memory", "tile-map", "tile-auto", "tile-missions",
          "tile-intake"}
PANEL_WORDS = {"systems": "panel-systems", "presence": "panel-presence", "contacts": "panel-contacts",
               "power": "panel-power", "spend": "panel-power", "tracking": "panel-tracking", "metrics": "panel-tracking",
               "coming up": "panel-upcoming", "upcoming": "panel-upcoming", "brief": "tile-brief",
               "morning brief": "tile-brief", "monitor": "tile-monitor", "system monitor": "tile-monitor",
               "today": "tile-timeline", "timeline": "tile-timeline", "memory": "tile-memory", "activity": "tile-memory",
               "map": "tile-map", "locations": "tile-map", "automations": "tile-auto", "missions": "tile-missions",
               "missions board": "tile-missions", "intake": "tile-intake", "forward to edwin": "tile-intake",
               "forward": "tile-intake"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
WID = re.compile(r"^w-[a-z]+(-\d{1,3})?$")


def _panel_ok(p) -> bool:
    return isinstance(p, str) and (p in PANELS or bool(WID.match(p)))


def sanitize(cfg: dict) -> dict:
    """Keep only known keys with sensible values (the HUD fills in the rest with its defaults)."""
    out: dict = {}
    if not isinstance(cfg, dict):
        return out
    for k, allowed in CHOICES.items():
        if str(cfg.get(k, "")) in allowed:
            out[k] = str(cfg[k])
    for k in ("accent", "core"):
        if isinstance(cfg.get(k), str) and HEX.match(cfg[k]):
            out[k] = cfg[k].upper()
    if isinstance(cfg.get("theme"), str) and (cfg["theme"] in THEMES or cfg["theme"] == "custom"):
        out["theme"] = cfg["theme"]
    for k, lo, hi in (("zoom", 0.8, 1.4), ("glow", 0.0, 1.5)):
        try:
            out[k] = round(min(hi, max(lo, float(cfg[k]))), 2)
        except (KeyError, TypeError, ValueError):
            pass
    for k in ("showQuick", "showModes", "showAgents", "fit"):
        if isinstance(cfg.get(k), bool):
            out[k] = cfg[k]
    if isinstance(cfg.get("widgets"), list):
        from .widgets import CATALOG
        ws, seen = [], set()
        for w in cfg["widgets"][:24]:
            if not isinstance(w, dict) or w.get("type") not in CATALOG or not WID.match(str(w.get("id", ""))) \
                    or w["id"] in seen:
                continue
            seen.add(w["id"])
            args = {str(k)[:20]: str(v)[:300] for k, v in (w.get("args") or {}).items()
                    if isinstance(v, (str, int, float))} if isinstance(w.get("args"), dict) else {}
            ws.append({"id": w["id"], "type": w["type"], "args": args})
        out["widgets"] = ws
    if isinstance(cfg.get("quick"), list):
        out["quick"] = [{"label": str(q["label"])[:30], "say": str(q["say"])[:300]} for q in cfg["quick"][:12]
                        if isinstance(q, dict) and str(q.get("label", "")).strip() and str(q.get("say", "")).strip()]
    if isinstance(cfg.get("hidden"), list):
        out["hidden"] = [p for p in cfg["hidden"] if _panel_ok(p)]
    if isinstance(cfg.get("order"), dict):
        out["order"] = {w: [p for p in (cfg["order"].get(w) or []) if _panel_ok(p)][:40]
                        for w in ("rail", "deck", "left", "right")}
    if isinstance(cfg.get("zones"), dict):
        out["zones"] = {p: z for p, z in cfg["zones"].items() if _panel_ok(p) and z in ("rail", "deck", "left", "right")}
    if isinstance(cfg.get("sizes"), dict):
        out["sizes"] = {p: z for p, z in cfg["sizes"].items() if _panel_ok(p) and z in ("s", "m", "l", "xl")}
    return out


class HudLooks:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    def all(self) -> dict:
        return dict(self.edwin.settings.hud_layouts or {})

    def get(self, person: str = "") -> tuple[dict, bool]:
        """(the look for this person, whether it's their own)."""
        L = self.all()
        own = next((v for k, v in L.items() if person and k.lower() == person.lower()), None)
        return (own if own is not None else L.get("default", {})), own is not None

    def save(self, cfg: dict, person: str = "") -> dict:
        L = self.all()
        key = next((k for k in L if person and k.lower() == person.lower()), person) if person else "default"
        L[key] = sanitize(cfg)
        self.edwin.apply_settings({"hud_layouts": L})
        self.edwin.hub.broadcast_nowait({"type": "hud"})
        return L[key]

    def reset(self, person: str = "") -> None:
        L = {k: v for k, v in self.all().items() if k.lower() != (person or "default").lower()}
        self.edwin.apply_settings({"hud_layouts": L})
        self.edwin.hub.broadcast_nowait({"type": "hud"})

    def change(self, person: str, a: dict) -> str:
        """A voice change ("make it red", "hide the map", "bigger text") on top of the current look."""
        cur, own = self.get(person)
        cfg = dict(cur)
        said = []
        theme = str(a.get("theme") or "").strip().lower()
        if theme:
            theme = THEME_WORDS.get(theme, theme)
            if theme not in THEMES:
                raise ValueError(f"Themes: {', '.join(THEMES)} (or give a colour like #FF3366).")
            cfg["theme"], (cfg["accent"], cfg["core"]) = theme, THEMES[theme]
            said.append(f"the {theme} theme")
        if a.get("accent"):
            if not HEX.match(str(a["accent"])):
                raise ValueError("Give the colour as a hex code like #FF3366.")
            cfg["accent"], cfg["theme"] = str(a["accent"]).upper(), "custom"
            said.append(f"accent {cfg['accent']}")
        for k, label in (("font", "font"), ("background", "background"), ("reactor", "reactor style"),
                         ("reactorSize", "reactor size"), ("layout", "layout"), ("density", "density"),
                         ("clock", "clock")):
            if a.get(k) is not None:
                if str(a[k]) not in CHOICES[k]:
                    raise ValueError(f"{label} must be one of: {', '.join(sorted(CHOICES[k]))}.")
                cfg[k] = str(a[k])
                said.append(f"{label} {a[k]}")
        if a.get("zoom") is not None:
            cfg["zoom"] = float(a["zoom"])
            said.append(f"size {round(float(a['zoom']) * 100)}%")
        if a.get("glow") is not None:
            cfg["glow"] = float(a["glow"])
            said.append(f"glow {round(float(a['glow']) * 100)}%")
        if a.get("show_quick") is not None:
            cfg["showQuick"] = bool(a["show_quick"])
        hidden = set(cfg.get("hidden") or [])
        for word in a.get("hide") or []:
            pid = PANEL_WORDS.get(str(word).lower().strip(), str(word))
            if pid in PANELS:
                hidden.add(pid)
                said.append(f"hid {word}")
        for word in a.get("show") or []:
            pid = PANEL_WORDS.get(str(word).lower().strip(), str(word))
            if pid in hidden:
                hidden.discard(pid)
                said.append(f"showing {word}")
        cfg["hidden"] = sorted(hidden)
        if a.get("add_widgets") or a.get("remove_widgets"):
            from .widgets import CATALOG
            alias = {v["label"].lower(): k for k, v in CATALOG.items()}
            alias.update({"stocks": "markets", "stock": "markets", "agenda": "calendar", "inbox": "email",
                          "mail": "email", "todo": "tasks", "todoist": "tasks", "calls": "phone", "texts": "phone",
                          "headlines": "news", "ollama": "localai", "local ai": "localai", "quakes": "world"})
            ws = list(cfg.get("widgets") or [])
            for w in a.get("add_widgets") or []:
                t = alias.get(str(w).lower().strip(), str(w).lower().strip())
                if t not in CATALOG:
                    raise ValueError(f"Widgets: {', '.join(CATALOG)}.")
                n, wid = 1, f"w-{t}"
                while any(x["id"] == wid for x in ws):
                    n += 1
                    wid = f"w-{t}-{n}"
                ws.append({"id": wid, "type": t, "args": {}})
                said.append(f"added the {CATALOG[t]['label']} widget")
            for w in a.get("remove_widgets") or []:
                t = alias.get(str(w).lower().strip(), str(w).lower().strip())
                before = len(ws)
                ws = [x for x in ws if x["type"] != t and x["id"] != t]
                if len(ws) < before:
                    said.append(f"removed {w}")
            cfg["widgets"] = ws
        mine = bool(person) and (own or bool(a.get("just_me")))
        self.save(cfg, person if mine else "")
        return (", ".join(said) or "no changes") + (f" (for {person} only)" if mine else " (for everyone)")
