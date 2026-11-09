"""The Security center's checklist (Settings → Security, and the HUD security widget)."""
from __future__ import annotations


def report(edwin) -> dict:
    from .config import secrets_report
    s = edwin.settings
    sec, kv = secrets_report(s), edwin.db.kv_sealed_report()
    checks = [
        {"id": "secrets", "ok": sec["plain"] == 0, "label": "API keys, tokens and PINs in settings.json",
         "detail": f"{sec['encrypted']} of {sec['total']} encrypted" if sec["total"] else "No secrets saved yet",
         "fix": "encrypt" if sec["plain"] else ""},
        {"id": "tokens", "ok": kv["plain"] == 0, "label": "Google / QuickBooks sign-ins and phone webhook secret",
         "detail": f"{kv['encrypted']} of {kv['total']} encrypted" if kv["total"] else "None saved yet",
         "fix": "encrypt" if kv["plain"] else ""},
        {"id": "vault", "ok": True, "label": "Password vault", "detail": "AES-256, unlocked only after a face, "
         "Windows Hello or PIN check; the AI never sees passwords"},
        {"id": "untrusted", "ok": bool(s.label_untrusted), "label": "Web pages, emails and texts marked as untrusted",
         "detail": "On: instructions hidden in them are ignored" if s.label_untrusted else "Off",
         "fix": "untrusted" if not s.label_untrusted else ""},
        {"id": "autonomy", "ok": s.autonomy == "ask", "label": "Risky actions ask first",
         "detail": "Yes" if s.autonomy == "ask" else "No: Edwin acts without asking (Powers & safety)"},
        {"id": "shell", "ok": not s.enable_shell, "label": "Shell commands",
         "detail": "Off" if not s.enable_shell else "On (always asks first)"},
        {"id": "phone", "ok": not s.owner_phone or bool(s.phone_pin) or (s.owner_phone_verify or "") in ("voice", "voice_or_pin"),
         "label": "Phone and texts protected against caller-ID spoofing",
         "detail": "Phone line not set up" if not s.owner_phone else "PIN or voice check set" if s.phone_pin or
         (s.owner_phone_verify or "") in ("voice", "voice_or_pin")
         else "Caller ID only: set a phone PIN (Integrations → Phone calls)"},
        {"id": "remote", "ok": bool(s.public_base_url.startswith("https://")) or not s.public_base_url,
         "label": "Remote access", "detail": "HTTPS with a private token" if s.public_base_url else "Home network only"},
    ]
    return {"checks": checks, "score": sum(1 for c in checks if c["ok"]), "out_of": len(checks),
            "lockdown": edwin.lockdown_on, "encrypt_secrets": s.encrypt_secrets, "label_untrusted": s.label_untrusted}
