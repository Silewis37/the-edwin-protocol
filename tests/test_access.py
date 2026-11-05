"""Access profiles: what family/partner/staff may use, rules in context, Google limits, and phone identification
by caller ID, personal PIN (from any number), and voice (with PIN fallback)."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

import numpy as np  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.phone import CallLine  # noqa: E402


async def main():
    e = Edwin()
    s = e.settings
    s.owner_name = "Sam"
    e.people.upsert("Sam", "owner")
    for n in ("Jess", "Mike", "Tom", "Mom"):
        e.people.upsert(n, "member")
    A = e.access
    A.set_profile("Jess", {"preset": "partner", "phones": ["(919) 555-0101"], "pin": "4821"})
    A.set_profile("Mike", {"preset": "business_partner", "phones": "+1 919 555 0102", "pin": "7777",
                           "google": ["AP"], "rules": "Only discuss the shop. Never mention my kids."})
    A.set_profile("Tom", {"preset": "employee", "pin": "246810", "verify": "voice_or_pin"})
    # PINs are hashed and unique
    assert "pin_hash" not in A.public_profile(e.people.get("Jess")["id"]) and A.public_profile(e.people.get("Jess")["id"])["has_pin"]
    try:
        A.set_profile("Mom", {"pin": "4821"})
        raise AssertionError("duplicate PIN accepted")
    except ValueError:
        pass
    try:
        A.set_profile("Mom", {"pin": "12"})
        raise AssertionError("short PIN accepted")
    except ValueError:
        pass

    P = lambda n: e.people.as_person(e.people.get(n))  # noqa: E731
    # permission per tool (whether or not the integration is configured on this test machine)
    names = lambda n: {k for k, t in e.tools.tools.items() if e.tools.allowed(t, P(n))}  # noqa: E731
    owner = {k for k, t in e.tools.tools.items() if e.tools.allowed(t, e.people.owner())}
    jess, mike, tom, mom = names("Jess"), names("Mike"), names("Tom"), names("Mom")
    # owner keeps everything; profiles never get settings/people/plugins
    assert {"settings_update", "access_set", "person_update"} <= owner
    for who in (jess, mike, tom):
        assert not ({"settings_update", "access_set", "person_update", "plugin_create", "update_self", "shell_run"} & who)
    assert {"locate_phone", "calendar_list", "home_control", "call_me"} <= jess and not ({"gmail_send", "quickbooks_report"} & jess)
    assert {"gmail_send", "quickbooks_report", "quickbooks_create_invoice", "calendar_create"} <= mike
    assert not ({"locate_phone", "presence_status", "home_control"} & mike)
    assert {"calendar_list", "reminder_set", "weather"} <= tom and not ({"gmail_search", "quickbooks_report", "locate_phone"} & tom)
    # no profile → old role behaviour (members get member tools)
    assert "gmail_send" in mom
    # the tool runner refuses too (not just hidden)
    t = e.tools.tools["quickbooks_report"]
    assert e.tools.allowed(t, P("Mike")) and not e.tools.allowed(t, P("Tom"))

    # context: rules + limits, nothing about your whereabouts for Mike
    ctx = e.dynamic_context(P("Mike"), "s1")
    assert "Only discuss the shop" in ctx and "Not available to Mike" in ctx and "Where you are" in ctx
    assert "Devices / presence" not in ctx and "Known people" not in ctx
    assert "Access for" not in e.dynamic_context(e.people.owner(), "s2")

    # Google: Mike only the AP account
    args = {}
    assert e.agent._google_scope(args, P("Mike")) == "" and args["account"] == "AP"
    assert "may only use" in e.agent._google_scope({"account": "personal"}, P("Mike"))
    assert e.agent._google_scope({"account": "personal"}, e.people.owner()) == ""

    # ── phone identification ──
    s.phone_number, s.owner_phone, s.phone_pin = "+19195550199", "+19195550100", "1234"
    said = []

    async def fake_say(self, text):
        said.append((self.call.name or self.call.kind, text))
    CallLine.say = fake_say
    replies = []

    async def respond(sid, text, person, **kw):
        replies.append((person.name, person.role, text))
        return "ok"
    e.agent.respond = respond
    ph = e.phone

    # Jess from her number: partner preset = caller ID is enough → straight in, as Jess (not the owner)
    c = ph.incoming("+19195550101", "CA1")
    assert c.kind == "person" and c.verified and c.name == "Jess"
    line = CallLine(ph, c)
    await line.respond("What's on my calendar tomorrow?")
    assert replies[-1][:2] == ("Jess", "member")

    # Mike from his number: business partner = PIN required; wrong then right
    c = ph.incoming("+19195550102", "CA2")
    assert c.kind == "person" and not c.verified and c.verify == "pin"
    line = CallLine(ph, c)
    await line.respond("one two three four")              # the owner's PIN is not Mike's
    assert not c.verified and "not right" in said[-1][1]
    await line.respond("My PIN is 7777")
    assert c.verified and "Thank you, Mike" in said[-1][1]
    await line.respond("How did the shop do this month?")
    assert replies[-1][0] == "Mike"

    # Tom from an unknown number: guest until he gives his PIN → becomes Tom
    c = ph.incoming("+17045550000", "CA3")
    assert c.kind == "guest"
    line = CallLine(ph, c)
    await line.respond("Hi it's Tom, 2 4 6 8 1 0")
    assert c.kind == "person" and c.name == "Tom" and c.verified
    # the owner from a borrowed phone with the owner PIN
    c = ph.incoming("+17045550001", "CA4")
    line = CallLine(ph, c)
    await line.respond("1234")
    assert c.kind == "owner" and c.verified
    # a stranger saying random digits stays a guest (message-taker)
    async def brief(self, text): said.append(("guest", "brief"))
    CallLine._respond_brief = brief
    c = ph.incoming("+17045550002", "CA5")
    line = CallLine(ph, c)
    await line.respond("my number is 555 0000")
    assert c.kind == "guest" and said[-1] == ("guest", "brief")

    # voice: Tom registers his number with voice_or_pin; good voice → in; poor voice → asked for PIN
    A.set_profile("Tom", {"phones": ["+19195550103"]})
    scores = [0.62]
    e.people.voice_score = lambda pid, audio: scores.pop(0)
    c = ph.incoming("+19195550103", "CA6")
    assert c.kind == "person" and c.verify == "voice_or_pin" and not c.verified
    line = CallLine(ph, c)
    await line.voice_check(np.zeros(16000, np.float32))
    assert c.verified and "Thank you, Tom" in said[-1][1]
    scores[:] = [0.2]
    c = ph.incoming("+19195550103", "CA7")
    line = CallLine(ph, c)
    await line.voice_check(np.zeros(16000, np.float32))
    assert not c.verified and c.verify == "pin" and "PIN" in said[-1][1]
    await line.respond("246810")
    assert c.verified
    # voice only: two misses → hang up
    A.set_profile("Tom", {"verify": "voice"})
    scores[:] = [0.1, 0.15]
    fin = []

    async def finish(call, **kw):
        fin.append(kw.get("outcome"))
        call.ended = True
    ph.finish = finish
    c = ph.incoming("+19195550103", "CA8")
    line = CallLine(ph, c)
    await line.voice_check(np.zeros(16000, np.float32))
    await line.voice_check(np.zeros(16000, np.float32))
    assert not c.verified and fin == ["not verified"]

    # phone access switched off → their number is treated like a stranger
    A.set_profile("Jess", {"phone_access": False})
    assert ph.incoming("+19195550101", "CA9").kind == "guest"
    # owner still owner, with PIN by default
    c = ph.incoming("+19195550100", "CA10")
    assert c.kind == "owner" and c.verify == "pin" and not c.verified
    s.owner_phone_verify = "caller_id"
    assert ph.incoming("+19195550100", "CA11").verified
    print("access: all checks passed")

asyncio.run(main())
