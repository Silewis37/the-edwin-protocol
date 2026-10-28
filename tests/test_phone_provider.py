"""The real HTTP request to Twilio/SignalWire: form-encoded, Basic auth, repeated StatusCallbackEvent, right URL."""
import asyncio
import base64
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.phone import Provider  # noqa: E402


async def main():
    e = Edwin()
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        return httpx.Response(201, json={"sid": "CA123"})
    await e.http.aclose()
    e.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    for prov, host in (("twilio", "api.twilio.com"), ("signalwire", "me.signalwire.com")):
        e.settings.phone_provider, e.settings.signalwire_space = prov, "me.signalwire.com"
        e.settings.phone_account_sid, e.settings.phone_auth_token = "AC42", "tok"
        e.settings.phone_number = "+19195550100"
        sid = await Provider(e).create_call("+19195550111", "https://x/twiml", "https://x/status", 600)
        r = seen[-1]
        assert sid == "CA123" and r.method == "POST" and r.url.host == host and r.url.path.endswith("/Accounts/AC42/Calls.json")
        assert r.headers["content-type"] == "application/x-www-form-urlencoded"
        assert r.headers["authorization"] == "Basic " + base64.b64encode(b"AC42:tok").decode()
        f = parse_qs(r.content.decode())
        assert f["To"] == ["+19195550111"] and f["From"] == ["+19195550100"] and f["TimeLimit"] == ["600"]
        assert f["StatusCallbackEvent"] == ["initiated", "ringing", "answered", "completed"], f
        await Provider(e).hangup("CA123")
        assert parse_qs(seen[-1].content.decode()) == {"Status": ["completed"]}
    e.settings.phone_auth_token = ""
    try:
        await Provider(e).create_call("+1", "u", "s", 1)
        raise AssertionError("should need a token")
    except RuntimeError as ex:
        assert "Settings" in str(ex)
    # Edwin as a phone contact (vCard with photo)
    from edwin import server
    server.edwin = e
    e.settings.phone_number = "+19195550100"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        t = (await c.get("/api/phone/contact.vcf")).text
        lines = t.split("\r\n")
        assert lines[0] == "BEGIN:VCARD" and "FN:Edwin" in lines and "TEL;TYPE=CELL,VOICE:+19195550100" in lines
        assert max(len(x) for x in lines) <= 75
        i = next(k for k, ln in enumerate(lines) if ln.startswith("PHOTO"))
        j = i + 1
        while lines[j].startswith(" "):
            j += 1
        jpg = base64.b64decode(lines[i].split(":", 1)[1] + "".join(x[1:] for x in lines[i + 1:j]))
        assert jpg[:3] == b"\xff\xd8\xff"
    print("phone provider: all checks passed")

asyncio.run(main())
