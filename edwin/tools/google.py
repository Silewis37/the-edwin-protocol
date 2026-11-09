"""Gmail, Google Calendar and Google Sheets (OAuth; your data stays between Google and your Edwin)."""
from __future__ import annotations

import base64
import re
from datetime import datetime, timedelta
from email.message import EmailMessage

from .base import Tool, ToolContext, ToolResult, schema

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CAL = "https://www.googleapis.com/calendar/v3"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"


def _hdr(msg: dict, name: str) -> str:
    for h in msg.get("payload", {}).get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _body(payload: dict) -> str:
    def walk(p):
        mt = p.get("mimeType", "")
        data = p.get("body", {}).get("data")
        if mt == "text/plain" and data:
            return base64.urlsafe_b64decode(data + "==").decode("utf-8", "replace")
        for sp in p.get("parts", []) or []:
            t = walk(sp)
            if t:
                return t
        if mt == "text/html" and data:
            html = base64.urlsafe_b64decode(data + "==").decode("utf-8", "replace")
            return re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", "", html))
        return ""
    return re.sub(r"\n{3,}", "\n\n", walk(payload) or "").strip()


def tools(edwin) -> list[Tool]:
    class NotHere(RuntimeError):
        """404/403 for an id that belongs to a different account."""

    async def api(method: str, url: str, account: str | None = None, **kw):
        tok = await edwin.oauth.access_token("google", account)
        r = await edwin.http.request(method, url, headers={"Authorization": f"Bearer {tok}"}, timeout=30, **kw)
        if r.status_code == 404 or (r.status_code == 403 and any(x in url for x in ("/messages/", "/spreadsheets/", "/events/"))):
            raise NotHere(f"Google API {r.status_code}: {r.text[:200]}")
        if r.status_code >= 400:
            raise RuntimeError(f"Google API {r.status_code}: {r.text[:400]}")
        return r.json() if r.content else {}

    # ── several named accounts ("main office", "AP", "personal") ──
    def accts() -> list[dict]:
        return edwin.oauth.accounts("google")

    def name(acct: dict) -> str:
        return f"{acct['label']}" + (f" <{acct['email']}>" if acct.get("email") else "")

    def expired(ex: Exception) -> bool:
        return "expired or was revoked" in str(ex)

    def skipped_note(skipped: list[str]) -> str:
        return ("\n(Skipped " + ", ".join(skipped) + ": that Google sign-in has expired — reconnect it in Settings → "
                "Integrations → Google.)") if skipped else ""

    def chosen(a: dict) -> list[dict]:
        """The account asked for, or every account (searches and calendar views)."""
        w = (a.get("account") or "").strip()
        if w and w.lower() not in ("all", "every", "everything", "all accounts"):
            return [edwin.oauth.resolve("google", w)]
        return accts() or [edwin.oauth.resolve("google", None)]

    async def first_ok(a: dict, fn):
        """Run fn(acct) on the named account; if none was named, the default first, then the others (ids are per account)."""
        if (a.get("account") or "").strip():
            acct = edwin.oauth.resolve("google", a["account"])
            return acct, await fn(acct)
        order = sorted(accts(), key=lambda x: not x.get("default"))
        last = None
        for acct in order:
            try:
                return acct, await fn(acct)
            except NotHere as ex:
                last = ex
        raise RuntimeError(f"Not found in any connected Google account ({last}).")

    def sender(a: dict) -> str:
        try:
            return name(edwin.oauth.resolve("google", a.get("account")))
        except Exception as ex:
            return f"(unknown account: {ex})"

    tzname = lambda: edwin.settings.timezone or str(edwin.tz)  # noqa: E731

    # ── Gmail ───────────────────────────────────────────────────────
    async def gmail_search(a, ctx):
        q = a.get("query") or "in:inbox is:unread"
        targets = chosen(a)
        many = len(targets) > 1
        out, skipped = [], []
        for acct in targets:
            acc = acct["slug"]
            try:
                d = await api("GET", f"{GMAIL}/messages", acc, params={"q": q, "maxResults": min(int(a.get("max", 15)), 50)})
            except RuntimeError as ex:
                if not (many and expired(ex)):
                    raise
                skipped.append(name(acct))
                continue
            ids = [m["id"] for m in d.get("messages", [])]
            if many:
                out.append(f"== {name(acct)} — {len(ids)} match{'es' if len(ids) != 1 else ''} ==")
            for mid in ids:
                m = await api("GET", f"{GMAIL}/messages/{mid}", acc, params={"format": "metadata",
                                                                            "metadataHeaders": ["From", "Subject", "Date"]})
                unread = "UNREAD " if "UNREAD" in m.get("labelIds", []) else ""
                out.append(f"[{mid}] {unread}{_hdr(m, 'Date')[:22]} | {_hdr(m, 'From')} | {_hdr(m, 'Subject')} — "
                           f"{m.get('snippet', '')[:160]}")
        if skipped and len(skipped) == len(targets):
            raise RuntimeError("Every connected Google account's sign-in has expired — reconnect them in Settings → "
                               "Integrations → Google.")
        if not any(line.startswith("[") for line in out):
            return "No messages match" + (" in any account." if many else ".") + skipped_note(skipped)
        if many:
            out.append("(Pass account='<label>' with the id to read, reply to or change a message.)")
        return "\n".join(out) + skipped_note(skipped)

    async def gmail_read(a, ctx):
        acct, m = await first_ok(a, lambda ac: api("GET", f"{GMAIL}/messages/{a['id']}", ac["slug"], params={"format": "full"}))
        atts = []
        def find_atts(p):
            if p.get("filename"):
                atts.append(p["filename"])
            for sp in p.get("parts", []) or []:
                find_atts(sp)
        find_atts(m.get("payload", {}))
        return (f"Account: {name(acct)}\nFrom: {_hdr(m, 'From')}\nTo: {_hdr(m, 'To')}\nCc: {_hdr(m, 'Cc')}\nDate: {_hdr(m, 'Date')}\n"
                f"Subject: {_hdr(m, 'Subject')}\nThread: {m.get('threadId')}\n"
                + (f"Attachments: {', '.join(atts)}\n" if atts else "") + "\n" + _body(m.get("payload", {}))[:20000])

    async def _compose(a) -> dict:
        acc = edwin.oauth.resolve("google", a.get("account"))["slug"]
        msg = EmailMessage()
        msg["To"] = a["to"]
        if a.get("cc"):
            msg["Cc"] = a["cc"]
        msg["Subject"] = a.get("subject", "")
        thread = None
        if a.get("reply_to_id"):
            orig = await api("GET", f"{GMAIL}/messages/{a['reply_to_id']}", acc, params={"format": "metadata",
                             "metadataHeaders": ["Message-ID", "Subject", "References"]})
            mid = _hdr(orig, "Message-ID")
            if mid:
                msg["In-Reply-To"] = mid
                msg["References"] = (_hdr(orig, "References") + " " + mid).strip()
            if not a.get("subject"):
                sub = _hdr(orig, "Subject")
                msg.replace_header("Subject", sub if sub.lower().startswith("re:") else "Re: " + sub)
            thread = orig.get("threadId")
        msg.set_content(a["body"])
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        return {"raw": raw, **({"threadId": thread} if thread else {})}

    async def gmail_draft(a, ctx):
        m = await _compose(a)
        d = await api("POST", f"{GMAIL}/drafts", a.get("account"), json={"message": m})
        return f"Draft saved in {sender(a)} (id {d.get('id')}). It's in that account's Drafts folder to review and send."

    async def gmail_send(a, ctx):
        m = await _compose(a)
        d = await api("POST", f"{GMAIL}/messages/send", a.get("account"), json=m)
        return f"Sent from {sender(a)} (message id {d.get('id')})."

    async def gmail_modify(a, ctx):
        add, rem = [], []
        act = a["action"]
        if act == "archive": rem.append("INBOX")
        elif act == "mark_read": rem.append("UNREAD")
        elif act == "mark_unread": add.append("UNREAD")
        elif act == "star": add.append("STARRED")
        elif act == "unstar": rem.append("STARRED")
        # find the account that owns these ids (the first one is enough)
        acct, _ = await first_ok(a, lambda ac: api("GET", f"{GMAIL}/messages/{a['ids'][0]}", ac["slug"],
                                                   params={"format": "minimal"}))
        if act == "trash":
            for i in a["ids"]:
                await api("POST", f"{GMAIL}/messages/{i}/trash", acct["slug"])
            return f"Moved {len(a['ids'])} to Trash in {name(acct)} (recoverable for 30 days)."
        await api("POST", f"{GMAIL}/messages/batchModify", acct["slug"],
                  json={"ids": a["ids"], "addLabelIds": add, "removeLabelIds": rem})
        return f"{act} applied to {len(a['ids'])} message(s) in {name(acct)}."

    # ── Calendar ────────────────────────────────────────────────────
    def iso(s: str | None, default: datetime) -> str:
        if not s:
            return default.isoformat()
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=edwin.tz)
        return dt.isoformat()

    async def cal_list(a, ctx):
        now = datetime.now(edwin.tz)
        start = iso(a.get("start"), now.replace(hour=0, minute=0, second=0, microsecond=0))
        end = iso(a.get("end"), datetime.fromisoformat(start) + timedelta(days=int(a.get("days", 1))))
        params = {"timeMin": start, "timeMax": end, "singleEvents": "true", "orderBy": "startTime", "maxResults": 100}
        if a.get("query"):
            params["q"] = a["query"]
        targets = chosen(a)
        many = len(targets) > 1
        items, skipped = [], []
        for acct in targets:
            try:
                d = await api("GET", f"{CAL}/calendars/{a.get('calendar', 'primary')}/events", acct["slug"], params=params)
            except RuntimeError as ex:
                if not (many and expired(ex)) or len(skipped) + 1 == len(targets):
                    raise
                skipped.append(name(acct))
                continue
            for ev in d.get("items", []):
                ev["_acct"] = acct["label"]
                items.append(ev)
        if not items:
            return "Nothing on the calendar in that range" + (" (all accounts)." if many else ".") + skipped_note(skipped)
        items.sort(key=lambda ev: ev["start"].get("dateTime") or ev["start"].get("date"))
        out = []
        for ev in items:
            st = ev["start"].get("dateTime") or ev["start"].get("date")
            en = ev["end"].get("dateTime") or ev["end"].get("date")
            when = (datetime.fromisoformat(st).astimezone(edwin.tz).strftime("%a %d %b %I:%M %p") + "–" +
                    datetime.fromisoformat(en).astimezone(edwin.tz).strftime("%I:%M %p")) if "T" in st else f"{st} (all day)"
            who = ", ".join(x.get("email", "") for x in ev.get("attendees", [])[:6])
            out.append((f"({ev['_acct']}) " if many else "") + f"[{ev['id']}] {when}: {ev.get('summary', '(no title)')}"
                       + (f" @ {ev['location']}" if ev.get("location") else "") + (f" · with {who}" if who else "")
                       + (f" · {ev['hangoutLink']}" if ev.get("hangoutLink") else ""))
        return "\n".join(out) + skipped_note(skipped)

    def ev_body(a: dict) -> dict:
        body: dict = {}
        if a.get("title"): body["summary"] = a["title"]
        if a.get("description"): body["description"] = a["description"]
        if a.get("location"): body["location"] = a["location"]
        if a.get("start"):
            if a.get("all_day"):
                body["start"] = {"date": a["start"][:10]}
                body["end"] = {"date": (a.get("end") or a["start"])[:10]}
            else:
                st = datetime.fromisoformat(iso(a["start"], datetime.now(edwin.tz)))
                en = datetime.fromisoformat(iso(a["end"], st + timedelta(minutes=int(a.get("duration_minutes", 60))))) \
                    if a.get("end") else st + timedelta(minutes=int(a.get("duration_minutes", 60)))
                body["start"] = {"dateTime": st.isoformat(), "timeZone": tzname()}
                body["end"] = {"dateTime": en.isoformat(), "timeZone": tzname()}
        if a.get("attendees"):
            body["attendees"] = [{"email": e} for e in a["attendees"]]
        if a.get("reminder_minutes") is not None:
            body["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": int(a["reminder_minutes"])}]}
        return body

    async def cal_create(a, ctx):
        params = {"sendUpdates": "all" if a.get("notify_attendees") else "none"}
        d = await api("POST", f"{CAL}/calendars/{a.get('calendar', 'primary')}/events", a.get("account"),
                      json=ev_body(a), params=params)
        return f"Created on {sender(a)}'s calendar: {d.get('summary')} ({d.get('htmlLink')})"

    async def cal_update(a, ctx):
        acct, d = await first_ok(a, lambda ac: api(
            "PATCH", f"{CAL}/calendars/{a.get('calendar', 'primary')}/events/{a['id']}", ac["slug"], json=ev_body(a),
            params={"sendUpdates": "all" if a.get("notify_attendees") else "none"}))
        return f"Updated on {acct['label']}'s calendar: {d.get('summary')}"

    async def cal_delete(a, ctx):
        acct, _ = await first_ok(a, lambda ac: api("DELETE", f"{CAL}/calendars/{a.get('calendar', 'primary')}/events/{a['id']}",
                                                   ac["slug"]))
        return f"Event deleted from {acct['label']}'s calendar."

    async def cal_free(a, ctx):
        now = datetime.now(edwin.tz)
        start = iso(a.get("start"), now)
        end = iso(a.get("end"), datetime.fromisoformat(start) + timedelta(days=int(a.get("days", 1))))
        busy = []
        for acct in chosen(a):
            d = await api("POST", f"{CAL}/freeBusy", acct["slug"], json={"timeMin": start, "timeMax": end,
                                                                         "timeZone": tzname(), "items": [{"id": "primary"}]})
            busy += d["calendars"]["primary"]["busy"]
        busy.sort(key=lambda b: b["start"])
        if not busy:
            return "Completely free in that window."
        return "Busy:\n" + "\n".join(
            f"- {datetime.fromisoformat(b['start']).astimezone(edwin.tz).strftime('%a %I:%M %p')} – "
            f"{datetime.fromisoformat(b['end']).astimezone(edwin.tz).strftime('%I:%M %p')}" for b in busy) + \
            "\n(Everything else in the window is free.)"

    # ── Sheets ──────────────────────────────────────────────────────
    def sheet_id(s: str) -> str:
        m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", s)
        return m.group(1) if m else s

    async def sheets_read(a, ctx):
        _, d = await first_ok(a, lambda ac: api("GET", f"{SHEETS}/{sheet_id(a['spreadsheet'])}/values/{a.get('range', 'A1:Z200')}", ac["slug"]))
        rows = d.get("values", [])
        return "\n".join(" | ".join(map(str, r)) for r in rows) or "(empty)"

    async def sheets_append(a, ctx):
        _, d = await first_ok(a, lambda ac: api("POST", f"{SHEETS}/{sheet_id(a['spreadsheet'])}/values/{a.get('range', 'A1')}:append", ac["slug"],
                      params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
                      json={"values": a["rows"]}))
        return f"Appended {d.get('updates', {}).get('updatedRows', len(a['rows']))} row(s)."

    async def sheets_info(a, ctx):
        _, d = await first_ok(a, lambda ac: api("GET", f"{SHEETS}/{sheet_id(a['spreadsheet'])}", ac["slug"],
                                                params={"fields": "properties.title,sheets.properties"}))
        return d["properties"]["title"] + ": " + ", ".join(s["properties"]["title"] for s in d.get("sheets", []))

    async def google_accounts(a, ctx):
        act = a.get("action", "list")
        if act == "rename":
            acct = edwin.oauth.rename("google", a["account"], a["new_name"])
            return f"Renamed: {name(acct)}"
        if act == "set_default":
            acct = edwin.oauth.set_default("google", a["account"])
            return f"Default account is now {name(acct)} (used for sending and new events unless you name another)."
        if not accts():
            return "No Google accounts connected. Add them in Settings → Integrations → Gmail, Calendar & Sheets."
        return "Google accounts:\n" + "\n".join(f"- {name(x)}" + (" (default)" if x.get("default") else "") for x in accts())

    ACCT = {"account": {"type": "string", "description":
            "Which Google account: its nickname (e.g. 'main office', 'AP', 'personal') or email. "
            "Searches and calendar views: omit for ALL accounts. Sending/creating: omit for the default account."}}
    email_args = {**ACCT, "to": {"type": "string"}, "cc": {"type": "string"}, "subject": {"type": "string"},
                  "body": {"type": "string"}, "reply_to_id": {"type": "string", "description": "message id to reply to"}}
    ev = {"title": {"type": "string"}, "start": {"type": "string", "description": "ISO local datetime"},
          "end": {"type": "string"}, "duration_minutes": {"type": "integer"}, "all_day": {"type": "boolean"},
          "location": {"type": "string"}, "description": {"type": "string"},
          "attendees": {"type": "array", "items": {"type": "string"}}, "reminder_minutes": {"type": "integer"},
          "notify_attendees": {"type": "boolean"}, "calendar": {"type": "string"}, **ACCT}
    show_mail = lambda a: f"From: {sender(a)}\nTo: {a.get('to')}\nCc: {a.get('cc', '')}\nSubject: {a.get('subject', '(reply)')}\n\n{a.get('body', '')}"  # noqa
    show_ev = lambda a: f"Calendar: {sender(a)}\n" + "\n".join(f"{k}: {v}" for k, v in a.items() if k != "account")  # noqa
    G = dict(group="google")
    # ── structured helpers for the morning brief and automations (no model involved) ──
    async def events_between(start: datetime, end: datetime) -> list[dict]:
        out = []
        for acct in accts():
            try:
                d = await api("GET", f"{CAL}/calendars/primary/events", acct["slug"], params={
                    "timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                    "orderBy": "startTime", "maxResults": 100})
            except RuntimeError as ex:
                if expired(ex):
                    continue
                raise
            for ev in d.get("items", []):
                st = ev["start"].get("dateTime") or ev["start"].get("date")
                out.append({"id": ev["id"], "account": acct["label"], "summary": ev.get("summary", "(no title)"),
                            "location": ev.get("location", ""), "all_day": "T" not in st,
                            "start": datetime.fromisoformat(st).astimezone(edwin.tz) if "T" in st else
                            datetime.fromisoformat(st).replace(tzinfo=edwin.tz)})
        return sorted(out, key=lambda x: x["start"])

    async def messages_matching(q: str, limit: int = 10) -> list[dict]:
        out = []
        for acct in accts():
            try:
                d = await api("GET", f"{GMAIL}/messages", acct["slug"], params={"q": q, "maxResults": limit})
            except RuntimeError as ex:
                if expired(ex):
                    continue
                raise
            for m0 in d.get("messages", []):
                m = await api("GET", f"{GMAIL}/messages/{m0['id']}", acct["slug"],
                              params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
                out.append({"id": m0["id"], "account": acct["label"], "from": _hdr(m, "From"),
                            "subject": _hdr(m, "Subject"), "snippet": m.get("snippet", "")[:300],
                            "unread": "UNREAD" in m.get("labelIds", [])})
        return out

    import types as _types
    edwin.google = _types.SimpleNamespace(events=events_between, messages=messages_matching,
                                          connected=lambda: bool(accts()))

    return [
        Tool("google_accounts", "List the connected Google accounts and their nicknames, rename one ('call the AP "
             "account Accounts Payable'), or choose the default account for sending and new events.",
             schema({"action": {"type": "string", "enum": ["list", "rename", "set_default"]},
                     "account": {"type": "string"}, "new_name": {"type": "string"}}),
             google_accounts, min_role="owner", **G),
        Tool("gmail_search", "Search Gmail with Gmail syntax (default: unread in inbox) — all connected accounts unless one is named. e.g. 'from:bob newer_than:7d', "
             "'is:important is:unread', 'subject:invoice has:attachment'.",
             schema({"query": {"type": "string"}, "max": {"type": "integer"}, **ACCT}), gmail_search, **G),
        Tool("gmail_read", "Read one email in full by id.", schema({"id": {"type": "string"}, **ACCT}, ["id"]), gmail_read, **G),
        Tool("gmail_draft", "Create a Gmail draft (or reply draft) for the user to review. Prefer this over sending.",
             schema(email_args, ["to", "body"]), gmail_draft, **G),
        Tool("gmail_send", "Send an email from the user's Gmail (always shown for approval first).",
             schema(email_args, ["to", "body"]), gmail_send, confirm="always", confirm_text=show_mail, **G),
        Tool("gmail_modify", "Archive, mark read/unread, star/unstar, or trash messages.",
             schema({"ids": {"type": "array", "items": {"type": "string"}},
                     "action": {"type": "string", "enum": ["archive", "mark_read", "mark_unread", "star", "unstar", "trash"]},
                     **ACCT},
                    ["ids", "action"]), gmail_modify,
             confirm=lambda a: "always" if a.get("action") == "trash" else "ask", **G),
        Tool("calendar_list", "List calendar events (default today). Use days=7 for the week, query to search.",
             schema({"start": {"type": "string"}, "end": {"type": "string"}, "days": {"type": "integer"},
                     "query": {"type": "string"}, "calendar": {"type": "string"}, **ACCT}), cal_list, **G),
        Tool("calendar_create", "Create a calendar event.", schema(ev, ["title", "start"]), cal_create,
             confirm="ask", confirm_text=show_ev, **G),
        Tool("calendar_update", "Change an event (move, rename, invite people…).", schema({"id": {"type": "string"}, **ev}, ["id"]),
             cal_update, confirm="ask", confirm_text=show_ev, **G),
        Tool("calendar_delete", "Delete a calendar event.", schema({"id": {"type": "string"}, "calendar": {"type": "string"}, **ACCT}, ["id"]),
             cal_delete, confirm="always", **G),
        Tool("calendar_free_time", "When is the user busy/free in a window.",
             schema({"start": {"type": "string"}, "end": {"type": "string"}, "days": {"type": "integer"}, **ACCT}), cal_free, **G),
        Tool("sheets_read", "Read a range from a Google Sheet (URL or id; range like 'Sheet1!A1:F100').",
             schema({"spreadsheet": {"type": "string"}, "range": {"type": "string"}, **ACCT}, ["spreadsheet"]), sheets_read, **G),
        Tool("sheets_info", "Spreadsheet title and tab names.", schema({"spreadsheet": {"type": "string"}, **ACCT}, ["spreadsheet"]),
             sheets_info, **G),
        Tool("sheets_append", "Append rows to a Google Sheet.",
             schema({"spreadsheet": {"type": "string"}, "range": {"type": "string"},
                     "rows": {"type": "array", "items": {"type": "array"}}, **ACCT}, ["spreadsheet", "rows"]),
             sheets_append, confirm="ask", confirm_text=lambda a: "\n".join(map(str, a.get("rows", []))), **G),
    ]
