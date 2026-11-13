"""Saved addresses — always the address book of the person Edwin is talking to (none for unknown voices)."""
from __future__ import annotations

from .base import Tool, ToolResult, schema

NO_BOOK = ("I don't recognise who's speaking, so I can't open a saved-address list. (Addresses are personal: train "
           "your voice in People & voices, or choose who this device belongs to in Settings → General.)")


def tools(edwin) -> list[Tool]:
    def who(ctx):
        return edwin.contacts.owner_of(ctx.person)

    async def save(a, ctx):
        pid = who(ctx)
        if pid is None:
            return NO_BOOK
        A = edwin.addresses
        name = str(a.get("name") or "").strip()
        if a.get("remove"):
            return f"Removed {name} from your saved addresses." if A.remove(pid, name) else \
                f"There's no saved address called {name}."
        lat = lon = None
        address = str(a.get("address") or "").strip()
        if a.get("here"):
            from .routes_tools import phone_of
            d = phone_of(edwin, ctx.person)
            if not d:
                return ToolResult("I don't know where you are right now (no tracked phone has a location). Tell me "
                                  "the address instead.", is_error=True)
            lat, lon = d["state"]["lat"], d["state"]["lon"]
            if not address:
                try:
                    adr = await edwin.locations.address(lat, lon)
                    address = ", ".join(x for x in (adr.get("street"), adr.get("label")) if x)
                except Exception:
                    address = ""
        elif address:
            try:                               # check it's findable now, so routes don't fail later
                from .routes_tools import lookup
                hit = await lookup(edwin, address, None)
                if hit:
                    lat, lon = hit[0], hit[1]
            except Exception:
                pass
        try:
            row = A.save(pid, name, address, lat=lat, lon=lon, note=str(a.get("note") or ""))
        except ValueError as ex:
            return ToolResult(str(ex), is_error=True)
        found = "" if row.get("lat") is not None else \
            " (I couldn't find it on the map just now, so check the spelling or add the town — routes use the text as is.)"
        return f"Saved {row['name']}: {row['address']}.{found} Say “route to {row['name']}” any time."

    async def lst(a, ctx):
        pid = who(ctx)
        if pid is None:
            return NO_BOOK
        rows = edwin.addresses.list(pid)
        if not rows:
            return f"{ctx.person.name} has no saved addresses yet."
        return f"{ctx.person.name}'s saved addresses ({len(rows)}):\n" + "\n".join(
            f"- {r['name']}: {r['address']}" + (f" ({r['note']})" if r.get("note") else "") for r in rows)

    return [
        Tool("address_save",
             "Save (or remove) a named address in the CURRENT speaker's own address book, e.g. name='Mom', "
             "address='12 Oak St, Cary NC', or here=true for where their phone is now. Routes and directions then "
             "understand the name ('route to Mom's'). For the owner's arrive/leave alerts use place_set instead.",
             schema({"name": {"type": "string"}, "address": {"type": "string"}, "here": {"type": "boolean"},
                     "note": {"type": "string", "description": "e.g. gate code, which door, parking"},
                     "remove": {"type": "boolean"}}, ["name"]),
             save, min_role="member", group="core"),
        Tool("address_list", "The CURRENT speaker's saved addresses.", schema({}), lst, min_role="member",
             group="core"),
    ]
