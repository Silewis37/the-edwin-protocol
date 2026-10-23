"""OAuth 2.0 connections (Google, QuickBooks): authorize, exchange, store, refresh."""
from __future__ import annotations

import base64
import secrets
import time
import urllib.parse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

PROVIDERS = {
    "google": {
        "auth": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/gmail.modify",
                   "https://www.googleapis.com/auth/calendar",
                   "https://www.googleapis.com/auth/spreadsheets",
                   "openid", "email"],
        "id": "google_client_id", "secret": "google_client_secret",
        "extra": {"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
    },
    "quickbooks": {
        "auth": "https://appcenter.intuit.com/connect/oauth2",
        "token": "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer",
        "scopes": ["com.intuit.quickbooks.accounting"],
        "id": "quickbooks_client_id", "secret": "quickbooks_client_secret",
        "extra": {},
        "basic_auth": True,
    },
}


class OAuth:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    def redirect_uri(self, provider: str) -> str:
        return f"{self.edwin.public_url()}/api/oauth/{provider}/callback"

    def creds(self, provider: str) -> tuple[str, str]:
        p = PROVIDERS[provider]
        s = self.edwin.settings
        return getattr(s, p["id"]), getattr(s, p["secret"])

    def authorize_url(self, provider: str) -> str:
        p = PROVIDERS[provider]
        cid, _ = self.creds(provider)
        if not cid:
            raise ValueError(f"Enter the {provider} client ID and secret in Settings first.")
        state = secrets.token_urlsafe(16)
        self.edwin.db.kv_set(f"oauth_state:{state}", {"provider": provider, "ts": time.time()})
        q = {"client_id": cid, "redirect_uri": self.redirect_uri(provider), "response_type": "code",
             "scope": " ".join(p["scopes"]), "state": state, **p["extra"]}
        return p["auth"] + "?" + urllib.parse.urlencode(q)

    async def _token_request(self, provider: str, data: dict) -> dict:
        p = PROVIDERS[provider]
        cid, secret = self.creds(provider)
        headers = {"Accept": "application/json"}
        if p.get("basic_auth"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"{cid}:{secret}".encode()).decode()
        else:
            data = {**data, "client_id": cid, "client_secret": secret}
        r = await self.edwin.http.post(p["token"], data=data, headers=headers, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"{provider} token error {r.status_code}: {r.text[:300]}")
        return r.json()

    async def exchange(self, provider: str, code: str, state: str, extra: dict | None = None) -> None:
        st = self.edwin.db.kv_get(f"oauth_state:{state}")
        if not st or st["provider"] != provider or time.time() - st["ts"] > 900:
            raise RuntimeError("Login link expired or invalid — start the connection again.")
        self.edwin.db.execute("DELETE FROM kv WHERE k=?", (f"oauth_state:{state}",))
        tok = await self._token_request(provider, {"grant_type": "authorization_code", "code": code,
                                                   "redirect_uri": self.redirect_uri(provider)})
        self._store(provider, tok, extra or {})

    def save_manual(self, provider: str, refresh_token: str, extra: dict) -> None:
        """For QuickBooks: paste a refresh token + company (realm) ID from Intuit's OAuth Playground."""
        self._store(provider, {"refresh_token": refresh_token, "access_token": "", "expires_in": 0}, extra)

    def _store(self, provider: str, tok: dict, extra: dict) -> None:
        cur = self.edwin.db.kv_get(f"oauth:{provider}", {}) or {}
        cur.update({k: v for k, v in extra.items() if v})
        cur["access_token"] = tok.get("access_token", "")
        if tok.get("refresh_token"):
            cur["refresh_token"] = tok["refresh_token"]
        cur["expires_at"] = time.time() + float(tok.get("expires_in", 3600)) - 60
        cur["connected_at"] = cur.get("connected_at") or time.time()
        self.edwin.db.kv_set(f"oauth:{provider}", cur)

    def connected(self, provider: str) -> bool:
        return bool((self.edwin.db.kv_get(f"oauth:{provider}", {}) or {}).get("refresh_token"))

    def info(self, provider: str) -> dict:
        d = dict(self.edwin.db.kv_get(f"oauth:{provider}", {}) or {})
        return {k: v for k, v in d.items() if "token" not in k}

    def disconnect(self, provider: str) -> None:
        self.edwin.db.execute("DELETE FROM kv WHERE k=?", (f"oauth:{provider}",))

    async def access_token(self, provider: str) -> str:
        cur = self.edwin.db.kv_get(f"oauth:{provider}", {}) or {}
        if not cur.get("refresh_token"):
            raise RuntimeError(f"{provider.title()} isn't connected. Open Settings → Integrations and press Connect.")
        if cur.get("access_token") and time.time() < cur.get("expires_at", 0):
            return cur["access_token"]
        tok = await self._token_request(provider, {"grant_type": "refresh_token", "refresh_token": cur["refresh_token"]})
        self._store(provider, tok, {})  # Intuit rotates refresh tokens — _store keeps the newest
        return tok["access_token"]
