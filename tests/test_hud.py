"""HUD looks: validation, saving for everyone / one person, reset, and changing the look by voice."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.hud import sanitize  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    e.people.upsert("Ana", "member")
    owner, ana = e.people.owner(), e.people.as_person(e.people.get("Ana"))
    # junk is dropped, values clamped
    c = sanitize({"accent": "#ff3366", "core": "red", "zoom": 9, "glow": -1, "font": "comic", "reactor": "orb",
                  "hidden": ["tile-map", "<script>"], "order": {"rail": ["panel-power", "x"], "evil": ["y"]},
                  "quick": [{"label": "Lights", "say": "Turn on the lights"}, {"label": "", "say": "x"}, "bad"],
                  "layout": "mirror", "extra": "nope"})
    assert c == {"accent": "#FF3366", "zoom": 1.4, "glow": 0.0, "reactor": "orb", "hidden": ["tile-map"],
                 "order": {"rail": ["panel-power"], "deck": [], "left": [], "right": []}, "quick": [{"label": "Lights", "say": "Turn on the lights"}],
                 "layout": "mirror"}, c

    from edwin import server
    server.edwin = e
    events = []
    orig = e.hub.broadcast_nowait
    e.hub.broadcast_nowait = lambda m: (events.append(m), orig(m))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as cl:
        assert (await cl.get("/api/hud")).json() == {"config": {}, "person_config": False, "default": {}}
        r = (await cl.post("/api/hud", json={"scope": "default", "config": {"theme": "friday", "accent": "#B79CFF"}})).json()
        assert r["ok"] and r["config"]["theme"] == "friday" and any(m.get("type") == "hud" for m in events), (r, events)
        r = (await cl.post("/api/hud", json={"scope": "person", "person": "Ana", "config": {"font": "orbitron", "zoom": 1.2}})).json()
        assert r["ok"]
        ana_look = (await cl.get("/api/hud?person=ana")).json()
        assert ana_look["person_config"] and ana_look["config"]["font"] == "orbitron" and ana_look["default"]["theme"] == "friday"
        sam_look = (await cl.get("/api/hud?person=Sam")).json()
        assert not sam_look["person_config"] and sam_look["config"]["theme"] == "friday"
        assert not (await cl.post("/api/hud", json={"scope": "person", "config": {}})).json()["ok"]
        assert not (await cl.post("/api/hud", json={"scope": "default", "config": {"quick": [{"label": "x" * 10, "say": "y" * 30000}]}})).json()["ok"]
        await cl.post("/api/hud", json={"scope": "person", "person": "Ana", "reset": True})
        assert not (await cl.get("/api/hud?person=Ana")).json()["person_config"]
        st = (await cl.get("/api/state")).json()
        assert st["settings"]["hud_layouts"]["default"]["theme"] == "friday"

    c = sanitize({"zones": {"w-weather": "left", "tile-map": "right", "panel-power": "moon", "x y": "left"},
                  "sizes": {"tile-map": "xl", "w-weather": "s", "tile-brief": "huge"}, "order": {"left": ["w-weather"]}})
    assert c["zones"] == {"w-weather": "left", "tile-map": "right"} and c["sizes"] == {"tile-map": "xl", "w-weather": "s"}
    assert c["order"]["left"] == ["w-weather"]

    # by voice
    T = e.tools.tools["hud_customize"]
    out = await T.handler({"theme": "red", "hide": ["map", "power"], "zoom": 1.1, "reactor": "minimal"},
                          ToolContext(edwin=e, session_id="m", person=owner))
    assert "hotrod" in out and "for everyone" in out
    d = e.hud.get("")[0]
    assert d["accent"] == "#FF6B4A" and set(d["hidden"]) == {"tile-map", "panel-power"} and d["reactor"] == "minimal"
    out = await T.handler({"show": ["map"]}, ToolContext(edwin=e, session_id="m", person=owner))
    assert e.hud.get("")[0]["hidden"] == ["panel-power"]
    # a member only ever changes their own look
    out = await T.handler({"theme": "emerald"}, ToolContext(edwin=e, session_id="m", person=ana))
    assert "for Ana only" in out and e.hud.get("Ana")[0]["theme"] == "emerald" and e.hud.get("")[0]["theme"] == "hotrod"
    r = await T.handler({"font": "papyrus"}, ToolContext(edwin=e, session_id="m", person=owner))
    assert r.is_error
    await T.handler({"reset": True}, ToolContext(edwin=e, session_id="m", person=owner))
    assert e.hud.get("")[0] == {}
    assert "hud_customize" in {k for k, t in e.tools.tools.items() if e.tools.allowed(t, ana)}
    print("hud OK")
    await e.http.aclose()


asyncio.run(main())
