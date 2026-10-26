"""Several named Google accounts: storage, migration, routing of Gmail/Calendar calls by account."""
import asyncio
import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin.app import Edwin  # noqa: E402
from edwin.tools import google  # noqa: E402


def idtok(email):
    p = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"x.{p}.y"


class Resp:
    def __init__(self, code, data):
        self.status_code, self._d = code, data
        self.content = b"x" if data is not None else b""
        self.text = json.dumps(data)
    def json(self): return self._d


MAIL = {"tok-main": {"m1": "Quarterly plan"}, "tok-ap": {"a1": "Invoice 4411 due", "a2": "Vendor statement"},
        "tok-personal": {"p1": "Dinner Friday?"}}
EVENTS = {"tok-main": [("e1", "2026-10-27T09:00:00-04:00", "Crew meeting")],
          "tok-ap": [("e2", "2026-10-27T11:00:00-04:00", "Pay run review")],
          "tok-personal": [("e3", "2026-10-27T18:00:00-04:00", "Gym")]}
SENT = []


async def fake_request(method, url, headers=None, **kw):
    tok = headers["Authorization"].split()[1]
    box = MAIL[tok]
    if url.endswith("/messages") and method == "GET":
        return Resp(200, {"messages": [{"id": i} for i in box]})
    if "/messages/send" in url:
        SENT.append(tok); return Resp(200, {"id": "sent1"})
    if "/messages/" in url and method == "GET":
        mid = url.rsplit("/", 1)[-1]
        if mid not in box:
            return Resp(404, {"error": "not found"})
        return Resp(200, {"id": mid, "threadId": "t", "labelIds": ["UNREAD"], "snippet": box[mid],
                          "payload": {"headers": [{"name": "Subject", "value": box[mid]}, {"name": "From", "value": "x@y"},
                                                  {"name": "Date", "value": "Mon, 26 Oct 2026"}]}})
    if "/batchModify" in url:
        return Resp(200, {})
    if url.endswith("/events") and method == "GET":
        return Resp(200, {"items": [{"id": i, "summary": t, "start": {"dateTime": st}, "end": {"dateTime": st}}
                                    for i, st, t in EVENTS[tok]]})
    return Resp(500, {"error": url})


async def main():
    e = Edwin()
    # legacy single login (Edwin ≤ 1.2.13) migrates to the default account "Main"
    e.db.kv_set("oauth:google", {"refresh_token": "r", "access_token": "tok-main", "expires_at": time.time() + 3000})
    from edwin.oauth import OAuth
    e.oauth = OAuth(e)
    accts = e.oauth.accounts()
    assert len(accts) == 1 and accts[0]["label"] == "Main" and accts[0]["default"], accts
    e.oauth.rename("google", "main", "Main office")
    # add two more as Google's callback would
    for label, tok, mail in (("AP", "tok-ap", "ap@biz.com"), ("Personal", "tok-personal", "sam@gmail.com")):
        e.oauth._add_account("google", {"access_token": tok, "refresh_token": "r", "expires_in": 3000,
                                        "id_token": idtok(mail)}, label)
    print([(a["label"], a["email"], a["default"]) for a in e.oauth.accounts()])
    # reconnecting the same Google account keeps one slot
    e.oauth._add_account("google", {"access_token": "tok-ap", "refresh_token": "r", "expires_in": 3000,
                                    "id_token": idtok("ap@biz.com")}, "")
    assert len(e.oauth.accounts()) == 3
    assert e.oauth.resolve("google", "accounts payable" if False else "ap")["label"] == "AP"
    assert e.oauth.resolve("google", "sam@gmail.com")["label"] == "Personal"
    assert e.oauth.resolve("google", "personal")["label"] == "Personal"
    try:
        e.oauth.resolve("google", "shop"); raise SystemExit("should fail")
    except RuntimeError as ex:
        assert "Connected:" in str(ex)

    e.http.request = fake_request
    T = {t.name: t for t in google.tools(e)}
    run = lambda n, **a: asyncio.ensure_future(T[n].handler(a, None))
    out = await run("gmail_search"); print(out)
    assert "== AP" in out and "Invoice 4411" in out and "Dinner Friday" in out and "Quarterly plan" in out
    out = await run("gmail_search", account="AP"); assert "Invoice" in out and "Dinner" not in out and "==" not in out
    out = await run("gmail_read", id="p1"); assert "Account: Personal" in out, out          # found without naming it
    out = await run("gmail_modify", ids=["a1"], action="mark_read"); assert "AP" in out, out
    await run("gmail_send", to="v@x.com", body="hi"); assert SENT[-1] == "tok-main"          # default account
    await run("gmail_send", to="v@x.com", body="hi", account="AP"); assert SENT[-1] == "tok-ap"
    print(T["gmail_send"].confirm_text({"to": "v@x.com", "body": "hi", "account": "ap"}).splitlines()[0])
    out = await run("calendar_list"); print(out)
    assert out.index("Crew meeting") < out.index("Pay run") < out.index("Gym") and "(Personal)" in out
    out = await run("google_accounts", action="set_default", account="personal"); assert "Personal" in out
    await run("gmail_send", to="v@x.com", body="hi"); assert SENT[-1] == "tok-personal"
    print(await run("google_accounts"))
    ctx = e.dynamic_context(e.people.resolve_typed(None), "main")
    assert "Google accounts" in ctx and "AP <ap@biz.com>" in ctx
    e.oauth.disconnect("google", "AP"); assert [a["label"] for a in e.oauth.accounts()] == ["Main office", "Personal"]
    print("google accounts: all checks passed")

asyncio.run(main())

# Google rejects private-IP redirect URIs: sign-ins must come back via localhost even when phones use the LAN address
from edwin.config import update_settings  # noqa: E402
update_settings({"host": "0.0.0.0", "public_base_url": ""})
e2 = Edwin()
assert e2.oauth.redirect_uri("google").startswith("http://localhost:"), e2.oauth.redirect_uri("google")
print("redirect uri ok:", e2.oauth.redirect_uri("google"))
