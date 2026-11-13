"""Public Terms / Privacy / SMS opt-in pages for text-message (A2P 10DLC) registration."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

from fastapi.testclient import TestClient  # noqa: E402

from edwin import server  # noqa: E402
from edwin.app import Edwin  # noqa: E402

server.edwin = Edwin()
c = TestClient(server.app)
server.edwin.apply_settings({"sms_business_name": "Lewis <HVAC>", "sms_contact_email": "office@example.com",
                             "sms_business_desc": "Heating and cooling repair.", "phone_number": "+19845550100"})
t, p, s = (c.get(f"/legal/{x}") for x in ("terms", "privacy", "sms"))
assert t.status_code == p.status_code == s.status_code == 200          # no sign-in needed
assert "Lewis &lt;HVAC&gt;" in t.text and "<HVAC>" not in t.text       # escaped
assert "Terms &amp; Conditions" in t.text and "STOP" in t.text and "Message and data rates may apply" in t.text
assert "Privacy Policy" in p.text and "do not sell, rent or share" in p.text and "office@example.com" in p.text
assert "text <b>START</b> to +19845550100" in s.text and "Consent is not a condition of purchase" in s.text
assert "auth_token" not in (t.text + p.text + s.text)
print("legal pages OK")
