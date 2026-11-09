"""HUD widgets (catalog, data, setup hints, read-only custom widgets, voice) and modes / agents (built-ins, switching,
colours, instructions in context, tools limited to the mode's areas, deep model)."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none",
                   "EDWIN_HOME_LAT": "35.7", "EDWIN_HOME_LON": "-78.6"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.hud import sanitize  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402
from edwin.widgets import CATALOG, _lines  # noqa: E402


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    e.people.upsert("Ana", "member")
    owner, ana = e.people.owner(), e.people.as_person(e.people.get("Ana"))
    W = e.widgets

    # ── catalog: every integration has a widget, with setup hints ──
    cat = {c["type"]: c for c in W.catalog()}
    assert {"weather", "markets", "sports", "news", "calendar", "email", "tasks", "home", "phone", "quickbooks",
            "github", "security", "localai", "custom"} <= set(cat)
    assert cat["security"]["available"] and not cat["quickbooks"]["available"]
    d = await W.data("quickbooks")
    assert d["setup"] == "quickbooks" and "Set up" in d["error"]
    assert (await W.data("nope"))["error"]

    # ── data ──
    e.db.kv_set("lists", {"shopping": ["eggs", "coffee", "milk"]})
    d = await W.data("lists")
    assert d["lines"][0]["t"] == "Shopping" and d["lines"][0]["v"] == "3 items"
    d = await W.data("security")
    assert d["big"].count("/") == 1 and d["lockdown"] is False and d["lines"]
    d = await W.data("localai")
    assert d["lines"][0]["v"] == "Off"

    async def forecast():
        return {"weather_code": [3, 63], "temperature_2m_max": [71.2, 64], "temperature_2m_min": [58.1, 50],
                "precipitation_probability_max": [10, 80], "precipitation_sum": [0, 1], "snowfall_sum": [0, 0],
                "wind_speed_10m_max": [5, 9], "imperial": True}
    e.routines.forecast = forecast
    d = await W.data("weather")
    assert d["big"] == "71°" and d["lines"][-1]["st"] == "warn"
    # tool widgets run the tool as the owner and turn its text into lines; results are cached
    calls = []

    async def fake_quote(a, ctx):
        calls.append(a)
        return "**AAPL**: $231.40 (+1.2%)\n| MSFT | $410.10 |\n\n---\nsources"
    e.tools.tools["stock_quote"].handler = fake_quote
    e.settings.integrations = {**(e.settings.integrations or {}), "markets": True}
    d = await W.data("markets", {"symbols": "aapl, msft"})
    assert calls[-1] == {"symbols": ["aapl", "msft"]} and d["lines"][0] == {"t": "AAPL", "v": "$231.40 (+1.2%)"}, d
    await W.data("markets", {"symbols": "aapl, msft"})
    assert len(calls) == 1                                       # cached
    await W.data("markets", {"symbols": "aapl, msft"}, fresh=True)
    assert len(calls) == 2
    # custom widgets only run tools that read
    d = await W.data("custom", {"tool": "gmail_send", "args": "{}"})
    assert "read-only" in d["error"]
    d = await W.data("custom", {"tool": "list_show", "args": "{\"name\": \"shopping\"}"})
    assert not d.get("error"), d
    assert _lines("a\n\n|---|---|\n- bb: 2")[1] == {"t": "bb", "v": "2"}

    # ── looks keep widget choices; voice adds/removes ──
    c = sanitize({"widgets": [{"id": "w-weather", "type": "weather", "args": {"x": 1}}, {"id": "w-weather", "type": "weather"},
                              {"id": "bad id", "type": "weather"}, {"id": "w-x", "type": "rocket"}],
                  "order": {"deck": ["w-weather", "tile-map", "<b>"]}, "hidden": ["w-security"], "showModes": False})
    assert c["widgets"] == [{"id": "w-weather", "type": "weather", "args": {"x": "1"}}]
    assert c["order"]["deck"] == ["w-weather", "tile-map"] and c["hidden"] == ["w-security"] and c["showModes"] is False
    T = e.tools.tools["hud_customize"]
    out = await T.handler({"add_widgets": ["stocks", "security", "stocks"]}, ToolContext(edwin=e, session_id="m", person=owner))
    ws = e.hud.get("")[0]["widgets"]
    assert [w["id"] for w in ws] == ["w-markets", "w-security", "w-markets-2"], ws
    await T.handler({"remove_widgets": ["stocks"]}, ToolContext(edwin=e, session_id="m", person=owner))
    assert [w["id"] for w in e.hud.get("")[0]["widgets"]] == ["w-security"]
    r = await T.handler({"add_widgets": ["jetpack"]}, ToolContext(edwin=e, session_id="m", person=owner))
    assert r.is_error

    # ── modes ──
    M = e.modes
    names = [m["name"] for m in M.all()]
    assert {"Coding", "Business", "Research", "Home", "Tutor"} <= set(names)
    assert M.get("coding mode")["color"] == "#5CF2B0"
    M.seed()
    assert len(M.all()) == len(names)                             # not added twice
    out = await e.tools.tools["mode_set"].handler({"name": "Business"}, ToolContext(edwin=e, session_id="s1", person=owner))
    assert "Business mode on" in out and M.active_name(owner) == "Business" and M.active_name(ana) == ""
    ctx_text = e.dynamic_context(owner, "s2")                      # sticks across conversations
    assert "Active mode: Business" in ctx_text and "chief of staff" in ctx_text
    specs = e.tools.specs_for(owner)
    names_b = {t["name"] for t in M.filter_tools(M.current(owner, "s2"), specs)}
    assert "home_control" not in names_b and "mode_set" in names_b and "weather" in names_b
    assert len(M.filter_tools(M.get("Research"), specs)) == len(specs)     # no areas = every tool
    r = await e.tools.tools["mode_set"].handler({"name": "Pirate"}, ToolContext(edwin=e, session_id="s1", person=owner))
    assert r.is_error
    # a deep-model mode uses the deep model for Claude turns
    M.set_active(owner, "Coding")
    seen = {}

    def route(text, deep=False, images=None, focus=None):
        seen["deep"] = deep
        return "local"

    async def local_turn(*a, **k):
        return "ok"
    e.settings.anthropic_api_key = "sk-test"
    e.local.route, e.agent._local_turn = route, local_turn
    e.local.configured = lambda: False
    await e.agent.respond("c1", "fix this bug", owner)
    assert seen["deep"] is True
    # the HUD API
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as cl:
        d = (await cl.get("/api/modes")).json()
        assert d["active"] == "Coding" and any(a["id"] == "business" for a in d["areas"])
        r = (await cl.post("/api/modes", json={"active": "", "person": "Sam"})).json()
        assert r["ok"] and M.active_name(owner) == ""
        mods = d["modes"] + [{"name": "Gaming", "color": "#ff00aa", "model": "fast", "areas": ["computers", "bogus"],
                              "instructions": "Hype me up."}]
        r = (await cl.post("/api/modes", json={"modes": mods})).json()
        g = M.get("Gaming")
        assert r["ok"] and g["color"] == "#FF00AA" and g["areas"] == ["computers"] and g["model"] == "fast"
        assert (await cl.post("/api/modes", json={"active": "Gaming", "person": "Ana"})).json()["active"] == "Gaming"
        assert M.active_name(ana) == "Gaming" and M.active_name(owner) == ""
        cat = (await cl.get("/api/widgets")).json()["catalog"]
        assert len(cat) == len(CATALOG)
        d = (await cl.post("/api/widgets/data", json={"type": "lists"})).json()
        assert d["lines"][0]["t"] == "Shopping"
    print("widgets + modes OK")
    await e.http.aclose()


asyncio.run(main())
