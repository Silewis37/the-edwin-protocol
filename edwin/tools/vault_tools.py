"""Password vault tools. The model NEVER receives a password: it can list sites, ask Edwin to type a login into the
window in front of you (after Windows Hello / face / PIN), or save a new generated password."""
from __future__ import annotations

import re
import time

from .base import Tool, ToolResult, schema

NOBODY = ("I don't recognise who's speaking, so I can't open a password vault. Passwords are personal: train your "
          "voice in People & voices, or set who this device belongs to in Settings → General.")


def tools(edwin) -> list[Tool]:
    V = lambda: edwin.vault  # noqa: E731

    def pid_of(ctx):
        return edwin.contacts.owner_of(ctx.person)

    def computer_of(ctx, a) -> str:
        if a.get("computer"):
            return edwin.nodes.find(a["computer"]) or a["computer"]
        c = edwin.hub.clients.get(ctx.client_id or "")
        if c and getattr(c, "computer", ""):
            return edwin.nodes.find(c.computer) or c.computer
        return edwin.nodes.default_for_apps("")

    async def plist(a, ctx):
        pid = pid_of(ctx)
        if pid is None:
            return NOBODY
        rows = V().list(pid, a.get("query", ""))
        if not rows:
            return "No saved logins match." if a.get("query") else f"{ctx.person.name}'s vault is empty."
        return f"{ctx.person.name}'s saved logins ({len(rows)}):\n" + "\n".join(
            f"- [#{r['id']}] {r['site']}{' · ' + r['username'] if r['username'] else ''}"
            f"{' · ' + r['url'] if r['url'] else ''}" for r in rows[:40]) + "\n(Passwords are never shown here.)"

    async def fill(a, ctx):
        pid = pid_of(ctx)
        if pid is None:
            return NOBODY
        hits = ([r for r in V().list(pid) if r["id"] == int(a["id"])] if a.get("id")
                else V().find(pid, a.get("site", "")))
        if a.get("username"):
            hits = [h for h in hits if a["username"].lower() in (h["username"] or "").lower()] or hits
        if not hits:
            return ToolResult(f"No saved login for “{a.get('site')}”. Save one in Settings → Passwords, or ask me to "
                              "make a new password for it.", is_error=True)
        if len(hits) > 1:
            return ToolResult("Several logins match: " + "; ".join(f"#{h['id']} {h['site']} ({h['username']})"
                                                                  for h in hits[:8]) + ". Pass id or username.",
                              is_error=True)
        h = hits[0]
        comp = computer_of(ctx, a)
        caps = (edwin.db.kv_get("auth_caps", {}) or {}).get(comp, {})
        if caps and not caps.get("can_type", True):
            return ToolResult(f"{comp} can't type logins (Linux needs xdotool).", is_error=True)
        ok, how = await V().verify(pid, comp, f"Edwin wants to fill your {h['site']} login on {comp}",
                                   session_id=ctx.session_id, client_id=ctx.client_id)
        if not ok:
            return ToolResult(f"Not verified, so I didn't fill it: {how}", is_error=True)
        sec = V().reveal(pid, h["id"])
        mode = a.get("fields") or "both"
        parts = []
        if mode in ("both", "username") and sec["username"]:
            parts.append({"text": sec["username"]})
            if mode == "both":
                parts.append({"key": "tab"})
        if mode in ("both", "password"):
            parts.append({"text": sec["password"]})
        if a.get("submit", True) and mode != "username":
            parts.append({"key": "enter"})
        expect = []
        if edwin.settings.vault_check_window and not a.get("skip_window_check"):
            from ..vault import _host
            host = _host(sec["url"]) or _host(sec["site"])
            words = [w for w in re.split(r"[^a-z0-9]+", (sec["site"] + " " + host.split(".")[0] if host else sec["site"]).lower())
                     if len(w) >= 3 and w not in ("com", "www", "login", "the", "app")]
            expect = list(dict.fromkeys(words))
        r = await edwin.nodes.command(comp, "auth.type", {"parts": parts, "expect_any": expect, "site": h["site"]},
                                      timeout=60)
        del sec, parts
        if not r.get("ok"):
            if r.get("wrong_window"):
                return ToolResult(f"I didn't type anything: {r.get('error')} Click into the {h['site']} sign-in box "
                                  "and ask again (or say to skip the window check).", is_error=True)
            return ToolResult(r.get("error") or "Couldn't type the login.", is_error=True)
        edwin.db.execute("UPDATE vault SET last_used=? WHERE id=?", (time.time(), h["id"]))
        edwin.db.log("vault", {"person": pid, "filled": h["site"], "computer": comp, "window": r.get("title", "")})
        return (f"Filled the {h['site']} login{' and pressed Enter' if a.get('submit', True) and mode != 'username' else ''}"
                f" in “{r.get('title') or 'the active window'}” on {comp} (verified by {how}).")

    async def save(a, ctx):
        pid = pid_of(ctx)
        if pid is None:
            return NOBODY
        comp = computer_of(ctx, a)
        ok, how = await V().verify(pid, comp, f"Edwin wants to save a login for {a['site']}",
                                   session_id=ctx.session_id, client_id=ctx.client_id)
        if not ok:
            return ToolResult(f"Not verified: {how}", is_error=True)
        pw = V().generate(int(a.get("length") or 20))
        existing = [h for h in V().find(pid, a["site"]) if (h["username"] or "") == (a.get("username") or "")]
        eid = V().save(pid, a["site"], a.get("username", ""), pw, a.get("url", ""),
                       entry_id=existing[0]["id"] if existing else None)
        msg = (f"{'Updated' if existing else 'Saved'} a new {len(pw)}-character password for {a['site']}"
               f"{' (' + a['username'] + ')' if a.get('username') else ''} as #{eid}.")
        if a.get("type_it"):
            r = await edwin.nodes.command(comp, "auth.type", {"parts": [{"text": pw}], "expect_any": [],
                                                              "site": a["site"]}, timeout=60)
            msg += " Typed it into the active window." if r.get("ok") else f" Couldn't type it: {r.get('error')}"
        del pw
        return msg + " (I can't see the password myself; reveal it in Settings → Passwords.)"

    async def lock(a, ctx):
        pid = pid_of(ctx)
        if pid is None:
            return NOBODY
        V().lock(pid)
        return "Vault locked."

    return [
        Tool("password_list", "List the CURRENT speaker's saved logins (site, username) — never passwords.",
             schema({"query": {"type": "string"}}), plist, min_role="member", group="core"),
        Tool("password_fill", "Log the speaker in: after Windows Hello / webcam face check / vault PIN on the computer "
             "they're at, Edwin types username, Tab, password (and Enter) into the window in front. Tell them to click "
             "the username box first. fields = both | password | username. You never see the password.",
             schema({"site": {"type": "string"}, "id": {"type": "integer"}, "username": {"type": "string"},
                     "fields": {"type": "string", "enum": ["both", "password", "username"]},
                     "submit": {"type": "boolean"}, "computer": {"type": "string"},
                     "skip_window_check": {"type": "boolean"}}), fill, min_role="member", group="core"),
        Tool("password_new", "Create a strong random password for a site and save it to the speaker's vault "
             "(after verification). type_it=true also types it into the active window (e.g. a sign-up form).",
             schema({"site": {"type": "string"}, "username": {"type": "string"}, "url": {"type": "string"},
                     "length": {"type": "integer"}, "type_it": {"type": "boolean"}, "computer": {"type": "string"}},
                    ["site"]), save, min_role="member", group="core"),
        Tool("password_lock", "Lock the speaker's password vault now.", schema({}), lock, min_role="member",
             group="core"),
    ]
