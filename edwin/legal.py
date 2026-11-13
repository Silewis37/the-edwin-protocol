"""Public Terms, Privacy and SMS opt-in pages (/legal/terms, /legal/privacy, /legal/sms).

US carriers only deliver texts from a registered number (A2P 10DLC), and the registration asks for links to these
three pages. They are filled in from Settings → Integrations → Phone calls & texts → "Texting registration", need no
sign-in, and contain nothing private (no keys, contacts or messages)."""
from __future__ import annotations

import html
from datetime import date
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

STYLE = ("body{font:16px/1.6 system-ui,-apple-system,Segoe UI,sans-serif;max-width:760px;margin:40px auto;padding:0 20px;"
         "color:#1b1f24}h1{font-size:28px}h2{font-size:19px;margin-top:28px}.box{background:#f3f6fa;border:1px solid "
         "#d8e0ea;border-radius:8px;padding:14px 18px}small{color:#5b6672}a{color:#0b62c4}")


def _info(e: "Edwin") -> dict:
    s = e.settings
    biz = (s.sms_business_name or s.owner_name or "the account owner").strip()
    return {"biz": html.escape(biz),
            "what": html.escape((s.sms_business_desc or "").strip()),
            "email": html.escape((s.sms_contact_email or "").strip()),
            "number": html.escape(s.phone_number or ""),
            "assistant": html.escape(s.assistant_name or "Edwin"),
            "updated": date.today().isoformat()}


def _page(title: str, body: str, i: dict) -> str:
    contact = (f'Questions: <a href="mailto:{i["email"]}">{i["email"]}</a>' if i["email"] else "")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{title} — {i["biz"]}</title><style>{STYLE}</style>'
            f'</head><body><h1>{title}</h1><small>{i["biz"]} · Last updated {i["updated"]}</small>{body}'
            f'<hr><p><a href="/legal/terms">Terms</a> · <a href="/legal/privacy">Privacy</a> · '
            f'<a href="/legal/sms">Text message program</a></p><p><small>{contact}</small></p></body></html>')


def _sms_terms(i: dict) -> str:
    num = f" from {i['number']}" if i["number"] else ""
    return (f'<div class="box"><p><b>{i["biz"]} text messages.</b> {i["biz"]} sends text messages{num} using its '
            f'assistant, {i["assistant"]}: appointment and job reminders, scheduling and status updates, directions, '
            f'and replies to messages you send. Message frequency varies. <b>Message and data rates may apply.</b></p>'
            f'<p>Reply <b>STOP</b> to stop receiving messages at any time, <b>START</b> to start again, and <b>HELP</b> '
            f'for help. Carriers are not liable for delayed or undelivered messages.</p>'
            f'<p>Mobile phone numbers and opt-in consent are never sold, rented or shared with third parties or '
            f'affiliates for marketing purposes.</p></div>')


def terms(e: "Edwin") -> str:
    i = _info(e)
    what = f"<p>{i['what']}</p>" if i["what"] else ""
    body = (f"<h2>1. Who we are</h2><p>These terms cover services provided by {i['biz']}, including text messages and "
            f"phone calls from its assistant, {i['assistant']}.</p>{what}"
            f"<h2>2. Text message program</h2>{_sms_terms(i)}"
            f"<h2>3. Opting in and out</h2><p>You only receive texts after you have agreed to them (see "
            f'<a href="/legal/sms">how to opt in</a>). Reply STOP to any message to opt out; you will get one '
            f"confirmation and no further messages unless you reply START.</p>"
            f"<h2>4. Acceptable use</h2><p>Do not use the service to send unlawful, abusive or fraudulent content. "
            f"Messages from the assistant are informational; please confirm important details (prices, times, "
            f"addresses) directly with {i['biz']} when it matters.</p>"
            f"<h2>5. Availability</h2><p>The service is provided as is. Messages can be delayed or not delivered for "
            f"reasons outside our control, such as carrier outages.</p>"
            f"<h2>6. Privacy</h2><p>See our <a href=\"/legal/privacy\">Privacy Policy</a>.</p>"
            f"<h2>7. Changes</h2><p>We may update these terms; the date above shows the latest version.</p>")
    return _page("Terms &amp; Conditions", body, i)


def privacy(e: "Edwin") -> str:
    i = _info(e)
    body = (f"<h2>What we collect</h2><p>When you text or call {i['biz']}, we receive your phone number, the "
            f"messages you send, and the time they were sent. If you give us other details (such as your name, an "
            f"address or an appointment time), we keep those to provide the service you asked for.</p>"
            f"<h2>How we use it</h2><p>Only to communicate with you: to send the reminders, updates and replies you "
            f"agreed to, and to answer your messages. Messages may be processed by an AI assistant to understand and "
            f"answer them.</p>"
            f"<h2>Sharing</h2><p><b>We do not sell, rent or share your phone number, your consent to receive texts, or "
            f"your messages with third parties or affiliates for marketing or promotional purposes.</b> We share data "
            f"only with the service providers needed to deliver messages and run the service (our phone carrier and "
            f"messaging provider, and the AI and hosting services the assistant runs on), or when the law requires "
            f"it.</p>"
            f"<h2>Storage and security</h2><p>Data is stored on {i['biz']}'s own computer, protected by access "
            f"controls and encryption at rest for sensitive items. We keep messages only as long as needed to provide "
            f"the service.</p>"
            f"<h2>Your choices</h2><p>Reply STOP to stop texts at any time. You can ask us to see or delete the "
            f"information we hold about you"
            + (f' by emailing <a href="mailto:{i["email"]}">{i["email"]}</a>' if i["email"] else "") + ".</p>"
            f"<h2>Children</h2><p>The service is not directed at children under 13.</p>")
    return _page("Privacy Policy", body, i)


def sms(e: "Edwin") -> str:
    i = _info(e)
    num = i["number"] or "our business number"
    body = (f"<h2>How to opt in</h2><p>You can agree to receive text messages from {i['biz']} in either of these ways:"
            f"</p><ul><li><b>By text:</b> text <b>START</b> to {num}.</li>"
            f"<li><b>In person, by phone or in writing:</b> when you give {i['biz']} your mobile number (for example "
            f"when booking a job or appointment, or as a member of staff), we ask for your permission using the "
            f"wording below and only text you if you say yes.</li></ul>"
            f'<h2>Consent wording</h2><div class="box"><p>“By providing your mobile number, you agree to receive text '
            f"messages from {i['biz']} about your appointments, jobs, scheduling and replies to your messages. "
            f"Message frequency varies. Message and data rates may apply. Reply STOP to opt out, HELP for help. "
            f"Consent is not a condition of purchase. See our Terms (/legal/terms) and Privacy Policy "
            f"(/legal/privacy).”</p></div>"
            f"<h2>Program details</h2>{_sms_terms(i)}")
    return _page("Text Message Program", body, i)
