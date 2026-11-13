"""Saved addresses: each person's own named addresses, used by routes ('route to Mom's'), plus contacts' addresses."""
import asyncio
import os
import sys
import tempfile
import urllib.parse
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none",
                   "EDWIN_HOME_LAT": "35.78", "EDWIN_HOME_LON": "-78.64"})

import edwin.tools.routes_tools as R  # noqa: E402
from edwin.addresses import norm  # noqa: E402
from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import Person, ToolContext  # noqa: E402

PLACES = {"12 oak st, cary nc": (35.79, -78.78), "9 elm st, apex nc": (35.73, -78.85)}


class Resp:
    def __init__(self, j):
        self._j, self.status_code = j, 200

    def json(self):
        return self._j


async def get(url, params=None, **kw):
    if "nominatim" in url:
        hit = PLACES.get(params["q"].lower())
        return Resp([{"lat": str(hit[0]), "lon": str(hit[1]), "name": params["q"], "display_name": params["q"]}]
                    if hit else [])
    if "open-meteo" in url:
        return Resp({"results": []})
    n = url.rsplit("/", 1)[1].count(";") + 1
    return Resp({"code": "Ok", "routes": [{"distance": 8046.72 * (n - 1), "duration": 900 * (n - 1),
                                           "legs": [{"distance": 8046.72, "duration": 900}] * (n - 1)}]})


async def main():
    R.NOMINATIM_PAUSE = 0
    assert norm("my Mom's house") == "mom" and norm("The Shop") == "shop" and norm("Grandma’s") == "grandma"
    e = Edwin()
    e.people.upsert("Sam", "owner")
    e.people.upsert("Ana", "member")
    owner, ana = e.people.owner(), e.people.as_person(e.people.get("Ana"))
    e.http.get = get
    T = e.tools.tools
    sam = ToolContext(e, "s1", owner)

    # ── save by voice; it's checked on the map ──
    out = await T["address_save"].handler({"name": "Mom", "address": "12 Oak St, Cary NC", "note": "gate 1234"}, sam)
    assert "Saved Mom: 12 Oak St, Cary NC." in out and "couldn't find" not in out, out
    out = await T["address_save"].handler({"name": "The Shop", "address": "400 Nowhere Rd"}, sam)
    assert "couldn't find it on the map" in out, out
    rows = e.addresses.list(owner.id)
    assert [r["name"] for r in rows] == ["Mom", "The Shop"] and rows[0]["lat"] == 35.79 and "lat" not in rows[1]
    assert "gate 1234" in await T["address_list"].handler({}, sam)

    # ── routes understand it: "Mom's", "my mom's house" ──
    out = await T["route_plan"].handler({"destination": "my Mom's house", "origin": "home"}, sam)
    assert "Home → Mom" in out, out
    q = urllib.parse.parse_qs(urllib.parse.urlparse(out.split("Google Maps: ")[1].split()[0]).query)
    assert q["destination"] == ["12 Oak St, Cary NC"], q
    # a saved address that isn't on the map gives a clear message
    assert "Saved addresses" in await T["route_plan"].handler({"destination": "the shop", "origin": "home"}, sam)

    # ── a contact's address works too ──
    e.contacts.save(owner.id, {"name": "John Smith", "address": "9 Elm St, Apex NC"})
    out = await T["route_plan"].handler({"destination": "John's house", "origin": "home"}, sam)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(out.split("Google Maps: ")[1].split()[0]).query)
    assert "Home → John Smith" in out and q["destination"] == ["9 Elm St, Apex NC"], out

    # ── each person has their own book; guests have none ──
    ctx_ana = ToolContext(e, "s2", ana)
    assert "no saved addresses" in await T["address_list"].handler({}, ctx_ana)
    await T["address_save"].handler({"name": "Mom", "address": "9 Elm St, Apex NC"}, ctx_ana)
    assert e.addresses.find(ana.id, "mom")["address"] == "9 Elm St, Apex NC"
    assert e.addresses.find(owner.id, "mom")["address"] == "12 Oak St, Cary NC"
    guest = ToolContext(e, "s3", Person(None, "Guest", "guest"))
    assert "don't recognise" in await T["address_save"].handler({"name": "x", "address": "y"}, guest)

    # ── 'here' saves the phone's spot ──
    d = e.presence.upsert("Sam phone", owner="Sam")
    e.db.execute("UPDATE devices SET state=? WHERE id=?",
                 ('{"lat": 35.81, "lon": -78.61, "loc_ts": %d, "city": "Raleigh"}' % int(datetime.now().timestamp()),
                  d["id"]))

    async def address(lat, lon):
        return {"street": "5 Pine Ave", "label": "Raleigh"}
    e.locations.address = address
    out = await T["address_save"].handler({"name": "Grandma's", "here": True}, sam)
    assert "5 Pine Ave, Raleigh" in out and e.addresses.find(owner.id, "grandma")["lat"] == 35.81, out

    # ── rename / remove ──
    assert "Removed" in await T["address_save"].handler({"name": "mom", "remove": True}, sam)
    assert e.addresses.find(owner.id, "Mom") is None
    print("addresses OK")


asyncio.run(main())
