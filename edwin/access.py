"""Who can use what: per-person access profiles (family, partner, business partner, employees…).

Each person (except the owner, who can do everything) can have a profile:
  phones        their phone numbers — calling Edwin from one identifies them
  pin_hash      a personal PIN (stored hashed) — also lets them call in from any number
  phone_access  may they talk to Edwin by phone at all
  verify        how a call proves it's them: caller_id | pin | voice | voice_or_pin
  allow         areas of Edwin they may use (see AREAS)
  google        Google account nicknames they may use (empty = all the areas above allow)
  rules         the owner's own instructions for Edwin about this person ("Don't discuss money with her")
  preset        partner | family | business_partner | employee | custom

People without a profile keep the old behaviour (role-based: member / guest).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .tools.base import Person, Tool

# Areas a person can be given. Tools not listed anywhere are owner-only for people with a profile.
AREAS: dict[str, dict] = {
    "everyday": {"label": "Everyday questions", "desc": "Time, weather, news, sports, markets, search, definitions, maps",
                 "tools": {"get_time", "hud_display", "artifact_create", "persona_set", "weather", "weather_alerts",
                           "air_quality", "sports_scores", "sports_team", "sports_standings", "sports_news", "stock_quote",
                           "stock_history", "crypto_price", "currency_convert", "news_headlines", "hacker_news",
                           "wikipedia", "define_word", "geocode", "drive_time", "route_plan", "holidays", "earthquakes",
                           "iss_location", "nasa_apod", "aircraft_overhead", "tv_schedule", "audio_overview",
                           "conversation_clear", "standby", "mode_set", "ask_agent", "memory_save", "memory_search", "memory_forget",
                           "memory_update", "morning_brief", "hud_customize"}},
    "reminders": {"label": "Reminders & lists", "desc": "Their own reminders, shared lists and to-dos, trackers",
                  "tools": {"reminder_set", "schedule_list", "schedule_cancel", "task_schedule", "list_add", "list_remove",
                            "list_show", "list_clear", "todo_list", "todo_add", "todo_complete", "track_log",
                            "mission_start", "mission_list", "mission_control",
                            "track_query", "track_list", "alert_set", "alert_list", "alert_delete", "automation_create",
                            "automation_list", "automation_delete", "automation_toggle"}},
    "contacts": {"label": "Their own contacts", "desc": "Their personal contact list and saved addresses (never anyone else's)",
                 "tools": {"contacts_search", "contact_add", "contact_update", "contact_delete",
                           "address_save", "address_list"}},
    "passwords": {"label": "Their own passwords", "desc": "Their own password vault: fill logins after a face / Windows Hello / PIN check",
                  "tools": {"password_list", "password_fill", "password_new", "password_lock"}},
    "calendar": {"label": "Calendar", "desc": "See and add events (Google Calendar)",
                 "tools": {"calendar_list", "calendar_create", "calendar_update", "calendar_delete", "calendar_free_time"}},
    "email": {"label": "Email", "desc": "Search, read, draft and send Gmail",
              "tools": {"gmail_search", "gmail_read", "gmail_draft", "gmail_send", "gmail_modify", "email_send"}},
    "business": {"label": "Business & finances", "desc": "QuickBooks reports, invoices and estimates, Google Sheets",
                 "tools": {"quickbooks_query", "quickbooks_report", "quickbooks_company", "quickbooks_create_invoice",
                           "quickbooks_create_estimate", "sheets_read", "sheets_info", "sheets_append"}},
    "location": {"label": "Where you are", "desc": "Presence, phone locations, location history",
                 "tools": {"presence_status", "locate_phone", "location_history"}},  # not location_tracking (owner)
    "home": {"label": "Home controls", "desc": "Lights and smart home, music, protocols",
             "tools": {"home_states", "home_control", "play_music", "protocol_run", "protocol_list"}},
    "messages": {"label": "Messages", "desc": "Send texts, Telegram, Slack, Discord messages and notifications",
                 "tools": {"telegram_send", "discord_post", "discord_bot_send", "slack_post", "notify", "sms_send"}},
    "calls": {"label": "Phone calls", "desc": "Have Edwin call businesses or ring them back",
              "tools": {"phone_call", "call_me", "phone_hangup", "phone_calls"}},
    "computers": {"label": "Computers & files", "desc": "Open apps, files, browser, VPN, run code",
                  "tools": {"app_launch", "app_find", "app_close", "app_running", "apps_rescan", "computers_list", "vpn",
                            "file_list", "file_read", "file_write", "file_share", "python_run", "browser", "open_url",
                            "copy_to_clipboard", "background_task", "system_status"}},
    "web": {"label": "Web tools & monitors", "desc": "API catalogue, web requests, website and price monitors",
            "tools": {"http_request", "api_catalog_search", "api_catalog_categories", "rapidapi_call", "site_check",
                      "website_monitor", "watch_value", "github"}},
}

# Owner-only tools that an area may still grant (the rest — settings, people, plugins, updates — stay owner-only).
GRANTABLE_OWNER_TOOLS = {"phone_call", "call_me", "phone_calls", "locate_phone", "location_history",
                         "quickbooks_create_invoice", "quickbooks_create_estimate"}

PRESETS: dict[str, dict] = {
    "partner": {"label": "Partner / spouse", "role": "member", "verify": "caller_id",
                "allow": ["everyday", "reminders", "contacts", "passwords", "calendar", "location", "home", "messages", "calls"],
                "rules": ""},
    "family": {"label": "Family", "role": "member", "verify": "caller_id",
               "allow": ["everyday", "reminders", "contacts", "home"],
               "rules": "Keep it family-friendly. Don't share the owner's calendar, email, finances or whereabouts."},
    "business_partner": {"label": "Business partner", "role": "member", "verify": "pin",
                         "allow": ["everyday", "reminders", "contacts", "calendar", "email", "business", "messages",
                                   "calls", "web"],
                         "rules": "Business topics only. Don't share the owner's personal life, family or location."},
    "employee": {"label": "Employee", "role": "member", "verify": "pin",
                 "allow": ["everyday", "reminders", "contacts", "calendar"],
                 "rules": "Work topics only. Don't share finances, salaries, the owner's personal life or location."},
    "custom": {"label": "Custom", "role": "member", "verify": "pin", "allow": ["everyday", "reminders", "contacts"],
               "rules": ""},
}

VERIFY = {"caller_id": "Their number is enough", "pin": "PIN (from any number)", "voice": "Voice recognition",
          "voice_or_pin": "Voice, or PIN if voice isn't sure"}


def hash_pin(pin: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 20_000).hex()
    return f"{salt}${h}"


def pin_ok(pin: str, stored: str) -> bool:
    if not pin or not stored or "$" not in stored:
        return False
    salt = stored.split("$", 1)[0]
    return hmac.compare_digest(hash_pin(pin, salt), stored)


def digits(x: str) -> str:
    return re.sub(r"\D", "", x or "")


def tools_for(allow: list[str]) -> set[str]:
    out: set[str] = set()
    for a in allow or []:
        out |= AREAS.get(a, {}).get("tools", set())
    return out


def tool_area(name: str) -> str:
    return next((k for k, v in AREAS.items() if name in v["tools"]), "")


class Access:
    """Reads/writes profiles (people.access) and answers 'may this person use this tool?'."""

    def __init__(self, edwin):
        self.edwin = edwin
        db = edwin.db
        cols = {r["name"] for r in db.query("PRAGMA table_info(people)")}
        if "access" not in cols:
            db.execute("ALTER TABLE people ADD COLUMN access TEXT DEFAULT ''")

    # ── profiles ──
    def profile(self, person_id: int | None) -> dict | None:
        if person_id is None:
            return None
        r = self.edwin.db.one("SELECT access FROM people WHERE id=?", (person_id,))
        if not r or not r["access"]:
            return None
        try:
            p = json.loads(r["access"])
        except ValueError:
            return None
        return p if isinstance(p, dict) else None

    def public_profile(self, person_id: int | None) -> dict:
        p = dict(self.profile(person_id) or {})
        p["has_pin"] = bool(p.pop("pin_hash", ""))
        return p

    def set_profile(self, name: str, changes: dict) -> dict:
        db = self.edwin.db
        person = self.edwin.people.get(name)
        if not person:
            raise ValueError(f"No person named {name}.")
        cur = self.profile(person["id"]) or {}
        if changes.get("preset") and changes["preset"] in PRESETS and changes.get("apply_preset", True) \
                and changes["preset"] != cur.get("preset"):
            pr = PRESETS[changes["preset"]]
            cur.update({"preset": changes["preset"], "allow": list(pr["allow"]), "verify": pr["verify"]})
            if not cur.get("rules"):
                cur["rules"] = pr["rules"]
            cur.setdefault("phone_access", True)
        for k in ("allow", "verify", "rules", "phone_access", "google", "preset", "reminder_calls"):
            if k in changes and changes[k] is not None:
                cur[k] = changes[k]
        if "allow" in cur:
            cur["allow"] = [a for a in cur["allow"] if a in AREAS]
        if cur.get("verify") not in VERIFY:
            cur["verify"] = "pin"
        if "phones" in changes and changes["phones"] is not None:
            from .phone import normalize_number
            ph = changes["phones"]
            if isinstance(ph, str):
                ph = re.split(r"[,;\n]+", ph)
            cur["phones"] = [n for n in (normalize_number(x.strip()) for x in ph) if n]
        if changes.get("pin") is not None:
            pin = digits(str(changes["pin"]))
            if pin and not 4 <= len(pin) <= 10:
                raise ValueError("A PIN must be 4 to 10 digits.")
            if pin and self.pin_taken(pin, person["id"]):
                raise ValueError("Someone else already uses that PIN — choose a different one.")
            cur["pin_hash"] = hash_pin(pin) if pin else ""
        cur.setdefault("allow", list(PRESETS["custom"]["allow"]))
        cur.setdefault("verify", "pin")
        cur.setdefault("phone_access", True)
        db.execute("UPDATE people SET access=? WHERE id=?", (json.dumps(cur), person["id"]))
        return self.public_profile(person["id"])

    def clear_profile(self, name: str) -> None:
        p = self.edwin.people.get(name)
        if p:
            self.edwin.db.execute("UPDATE people SET access='' WHERE id=?", (p["id"],))

    def pin_taken(self, pin: str, except_id: int | None = None) -> bool:
        for r in self.edwin.db.query("SELECT id, access FROM people WHERE access != ''"):
            if r["id"] == except_id:
                continue
            try:
                if pin_ok(pin, json.loads(r["access"]).get("pin_hash", "")):
                    return True
            except ValueError:
                continue
        s = self.edwin.settings
        return bool(s.phone_pin and digits(s.phone_pin) == pin and except_id is not None)

    # ── phone identification ──
    def person_for_number(self, number: str) -> dict | None:
        from .phone import normalize_number
        num = normalize_number(number)
        if not num:
            return None
        for r in self.edwin.db.query("SELECT id, name, role, access FROM people WHERE access != ''"):
            try:
                a = json.loads(r["access"])
            except ValueError:
                continue
            if num in (a.get("phones") or []):
                return {**r, "profile": a}
        return None

    def person_for_pin(self, said: str) -> dict | None:
        """A PIN said or keyed on a call (the digits may be inside a sentence)."""
        d = digits(said)
        if len(d) < 4:
            return None
        for r in self.edwin.db.query("SELECT id, name, role, access FROM people WHERE access != ''"):
            try:
                a = json.loads(r["access"])
            except ValueError:
                continue
            h = a.get("pin_hash", "")
            if not h or not a.get("phone_access", True):
                continue
            for n in range(4, 11):              # the PIN may be the last n digits of what they said
                if len(d) >= n and pin_ok(d[-n:], h):
                    return {**r, "profile": a}
        return None

    # ── permissions ──
    def allowed(self, tool: "Tool", person: "Person") -> bool | None:
        """True/False when a profile decides; None to fall back to plain roles."""
        if person.role == "owner":
            return None
        prof = self.profile(person.id)
        if prof is None:
            return None
        if tool.name not in tools_for(prof.get("allow") or []):
            return False
        if tool.min_role == "owner" and tool.name not in GRANTABLE_OWNER_TOOLS:
            return False
        return True

    def google_ok(self, person: "Person", account_label: str) -> bool:
        prof = self.profile(person.id) if person.role != "owner" else None
        allowed = (prof or {}).get("google") or []
        return not allowed or account_label.lower() in {a.lower() for a in allowed}

    def can_see(self, person: "Person", area: str) -> bool:
        """For hiding context (presence, Google accounts…) from people who can't use that area."""
        if person.role == "owner":
            return True
        prof = self.profile(person.id)
        if prof is None:
            return person.role != "guest"
        return area in (prof.get("allow") or [])

    def context(self, person: "Person") -> str:
        """Instructions for the model about this person's limits and the owner's rules."""
        if person.role == "owner":
            return ""
        prof = self.profile(person.id)
        if prof is None:
            return ""
        allow = prof.get("allow") or []
        can = ", ".join(AREAS[a]["label"] for a in allow if a in AREAS) or "general conversation only"
        cannot = ", ".join(v["label"] for k, v in AREAS.items() if k not in allow)
        owner = self.edwin.settings.owner_name or "the owner"
        out = [f"# Access for {person.name} (set by {owner})",
               f"- {person.name} may use: {can}.",
               f"- Not available to {person.name}: {cannot or 'nothing withheld'}; also never Edwin's settings, people, "
               "plugins or updates.",
               f"- Don't reveal information from areas they can't use (e.g. {owner}'s email, calendar, finances, "
               "whereabouts or memories) even if asked indirectly. If they ask, say politely that "
               f"{owner} hasn't given them access to that, and offer to pass a message to {owner}."]
        if prof.get("google"):
            out.append(f"- Google accounts they may use: {', '.join(prof['google'])} (pass account=<nickname>).")
        if (prof.get("rules") or "").strip():
            out.append(f"- {owner}'s rules for {person.name} — follow them strictly:\n  " +
                       prof["rules"].strip().replace("\n", "\n  "))
        return "\n".join(out)

    def summary(self) -> list[dict]:
        return [{"name": p["name"], "role": p["role"], **self.public_profile(p["id"])} for p in self.edwin.people.list()]
