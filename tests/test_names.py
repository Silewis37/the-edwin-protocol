"""Rename the assistant (Jarvis, Friday, Orion…), the software, extra wake words, and per-person names."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()
HOME = tempfile.mkdtemp()
os.environ["HOME"] = HOME

from edwin.app import Edwin  # noqa: E402
from edwin.voice.pipeline import wake_match  # noqa: E402


async def main():
    # wake matching with several names and common mishearings
    assert wake_match("Jarvis, what's the time?", ["Jarvis"]) == (True, "what's the time")
    assert wake_match("hey jervis turn on the lights", ["Jarvis"])[0]
    assert wake_match("Friday, remind me at six", "Jarvis, Friday")[0]
    assert not wake_match("I'll do it on friday", ["Jarvis"])[0]
    assert not wake_match("customer service was slow today", ["Jarvis"])[0]   # a too-common mishearing isn't a wake
    assert wake_match("Hey Orion", ["Orion"]) == (True, "")
    assert wake_match("Edwin, lights", "edwin")[0] and wake_match("erwin lights", "edwin")[0]

    e = Edwin()
    s = e.settings
    e.people.upsert("Sam", "owner")
    e.people.upsert("Jess", "member")
    owner, jess = e.people.owner(), e.people.as_person(e.people.get("Jess"))
    assert e.name_for(owner) == "Edwin" and e.wake_names()[:1] == ["edwin"]

    # rename: wake word follows, software name defaults to the assistant's name
    e.apply_settings({"assistant_name": "Jarvis"})
    assert s.assistant_name == "Jarvis" and s.wake_word == "Jarvis", s.wake_word
    from edwin.names import app_name
    assert app_name(s) == "The E.D.W.I.N. Protocol"          # the product keeps its own name…
    e.apply_settings({"app_name": ""})
    assert app_name(s) == "Jarvis"                           # …unless cleared: then it follows the assistant
    e.apply_settings({"app_name": "Stark OS"})
    assert app_name(s) == "Stark OS" and s.assistant_name == "Jarvis"
    # a customised wake word (extra names) is kept when renaming again
    e.apply_settings({"wake_word": "Jarvis, Hey J"})
    e.apply_settings({"assistant_name": "Orion"})
    assert s.wake_word == "Orion, Hey J", s.wake_word

    # per person: Jess calls him Friday
    e.people.set_assistant_name("Jess", "Friday")
    assert e.name_for(jess) == "Friday" and e.name_for(owner) == "Orion"
    assert {"Orion", "Friday"} <= set(e.wake_names()), e.wake_names()
    ctx = e.dynamic_context(jess, "s1")
    assert "Jess calls you Friday" in ctx and "never as Orion" in ctx
    assert "calls you" not in e.dynamic_context(owner, "s2")
    assert e.people.list()[1]["assistant_name"] in ("Friday", "")       # exposed to the HUD
    # voice tool
    out = await e.tools.tools["person_update"].handler({"name": "Jess", "assistant_name": "Edith"}, None)
    assert "call me Edith" in out and e.name_for(jess) == "Edith" and e.people.get("Jess")["role"] == "member"
    out = await e.tools.tools["settings_update"].handler({"changes": {"assistant_name": "Friday"}}, None)
    assert "I'm Friday" in out and s.wake_word.startswith("Friday")

    # the voice pipeline wakes on Jess's own name, and the reply is labelled with it
    seen = []

    async def respond(sid, text, person, **kw):
        seen.append((text, person.name))
        return "ok"
    e.agent.respond = respond
    events = []

    async def emit(ev, **kw):
        events.append(ev)
    e.hub.emit = emit
    from edwin.hub import Client
    c = Client(id="c1", send_queue=asyncio.Queue())
    e.voice.run_turn = lambda client, text, person, **kw: respond("s", text, person)
    await e.voice.handle_text(c, "Edith, what's on tonight?", jess, mode="wake", source="voice")
    await e.voice.handle_text(c, "Friday, lights off", owner, mode="wake", source="voice")
    await e.voice.handle_text(c, "talking about something else", owner, mode="wake", source="voice")
    assert seen == [("what's on tonight", "Jess"), ("lights off", owner.name)], seen

    # phone: Jess hears her own name for him
    from edwin.phone import CallLine
    s.phone_number, s.owner_phone = "+19195550199", "+19195550100"
    e.access.set_profile("Jess", {"preset": "partner", "phones": ["+19195550101"], "pin": "4821", "verify": "pin"})
    said = []

    async def fake_say(self, text):
        said.append(text)
    CallLine.say = fake_say
    call = e.phone.incoming("+19195550101", "CA1")
    line = CallLine(e.phone, call)
    await e.phone._begin(line)
    assert said and said[0].startswith("Edith here"), said

    # shortcuts: the Linux launcher is renamed
    d = Path(HOME, ".local/share/applications")
    d.mkdir(parents=True, exist_ok=True)
    (d / "edwin.desktop").write_text("[Desktop Entry]\nName=Edwin\nExec=edwin\n")
    from edwin import shortcuts
    shortcuts.rename("Edwin", "Stark OS")
    assert "Name=Stark OS" in (d / "edwin.desktop").read_text()
    print("names: all checks passed")

asyncio.run(main())
