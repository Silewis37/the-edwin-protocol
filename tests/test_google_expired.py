"""Google 'invalid_grant' (sign-in expired or revoked): a plain message, the account marked for Reconnect, one HUD alert,
and searches across several accounts still return the ones that work."""
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import ToolContext, call_handler  # noqa: E402


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    e.settings.google_client_id, e.settings.google_client_secret = "cid", "sec"
    e.settings.integrations = {**(e.settings.integrations or {}), "google": True}
    e.db.kv_set("oauth_accounts:google", [{"slug": "main", "label": "Main", "email": "sam@gmail.com", "default": True},
                                          {"slug": "ap", "label": "AP", "email": "ap@biz.com"}])
    for slug, rt in (("main", "rt-dead"), ("ap", "rt-good")):
        e.db.kv_set(f"oauth:google:{slug}", {"refresh_token": rt, "access_token": "", "expires_at": 0})
    notes = []

    async def notify(title, body, **kw):
        notes.append((title, body))
        return ["hud"]
    e.notify = notify

    def handler(req: httpx.Request):
        if req.url.host == "oauth2.googleapis.com":
            if b"rt-dead" in req.content:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
            return httpx.Response(200, json={"access_token": "at-good", "expires_in": 3600})
        assert req.headers["authorization"] == "Bearer at-good"
        if req.url.path.endswith("/messages"):
            return httpx.Response(200, json={"messages": [{"id": "m1"}]})
        if "/messages/m1" in req.url.path:
            return httpx.Response(200, json={"labelIds": ["UNREAD"], "snippet": "Invoice attached", "payload": {
                "headers": [{"name": "From", "value": "vendor@x.com"}, {"name": "Subject", "value": "Invoice 42"},
                            {"name": "Date", "value": "Mon, 9 Nov 2026"}]}})
        return httpx.Response(404, json={})
    await e.http.aclose()
    e.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ctx = ToolContext(edwin=e, session_id="g", person=owner)
    T = e.tools.tools["gmail_search"]

    # all accounts: the working one is shown, the expired one is named
    out = await T.handler({}, ctx)
    out = getattr(out, "content", out)
    assert "Invoice 42" in out and "Skipped Main" in out and "reconnect" in out.lower(), out
    acc = {a["slug"]: a for a in e.oauth.accounts("google")}
    assert acc["main"].get("expired") and not acc["ap"].get("expired")
    assert len(notes) == 1 and "Publish app" in notes[0][1] and "Main" in notes[0][1]

    # just the expired account: a plain explanation, not the raw token error; the alert isn't repeated
    try:
        await call_handler(T, {"account": "Main"}, ctx)
        raise AssertionError("expected an error")
    except RuntimeError as ex:
        msg = str(ex)
    assert "expired or was revoked" in msg and "Settings" in msg and "{" not in msg, msg
    assert len(notes) == 1
    # brief/automation helpers skip it quietly
    got = await e.google.messages("is:unread")
    assert [m["account"] for m in got] == ["AP"]

    # reconnecting clears the mark and re-arms the alert
    e.oauth._add_account("google", {"access_token": "x", "refresh_token": "rt-new", "expires_in": 3600,
                                    "id_token": "a." + __import__("base64").urlsafe_b64encode(b'{"email":"sam@gmail.com"}').decode().rstrip("=") + ".c"}, "")
    acc = {a["slug"]: a for a in e.oauth.accounts("google")}
    assert not acc["main"].get("expired") and not e.db.kv_get("oauth_expired_note:oauth:google:main")
    # redirect_uri_mismatch: with a Public URL set (Tailscale/phone), a sign-in started on this computer still comes
    # back via localhost (what the setup guide registers); one started elsewhere uses the Public URL — and the code
    # exchange sends the same address that the sign-in used.
    e.settings.public_base_url = "https://desk.tail1234.ts.net/"
    import urllib.parse as up
    u = up.urlsplit(e.oauth.authorize_url("google", "", "http://localhost:8750"))
    q = dict(up.parse_qsl(u.query))
    assert q["redirect_uri"] == "http://localhost:8750/api/oauth/google/callback", q
    st = e.db.kv_get(f"oauth_state:{q['state']}")
    assert st["redirect"] == q["redirect_uri"]
    q2 = dict(up.parse_qsl(up.urlsplit(e.oauth.authorize_url("google", "", "https://desk.tail1234.ts.net")).query))
    assert q2["redirect_uri"] == "https://desk.tail1234.ts.net/api/oauth/google/callback"
    assert e.oauth.redirect_uris("google") == ["http://localhost:8750/api/oauth/google/callback",
                                               "https://desk.tail1234.ts.net/api/oauth/google/callback"]
    print("google expired OK")
    await e.http.aclose()


asyncio.run(main())
