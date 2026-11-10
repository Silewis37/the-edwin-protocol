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
        # select_account: always show Google's account chooser, so a second/third account can be added
        "extra": {"access_type": "offline", "prompt": "select_account consent", "include_granted_scopes": "true"},
        "multi": True,   # several named accounts ("main office", "AP", "personal")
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


import json
import re


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40] or "account"


def _norm(x: str) -> str:
    return re.sub(r"[^a-z0-9@.]+", " ", (x or "").lower()).strip()


def _jwt_email(id_token: str) -> str:
    """Email from Google's id_token (payload only — it came straight from Google over TLS)."""
    try:
        part = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email", "")
    except Exception:
        return ""


class OAuth:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self._migrate()

    # ── named accounts (Google) ─────────────────────────────────────
    def _migrate(self) -> None:
        """Edwin ≤1.2.13 stored one Google login at oauth:google — keep it as the default account."""
        db = self.edwin.db
        old = db.kv_get("oauth:google")
        if old and old.get("refresh_token") and not db.kv_get("oauth_accounts:google"):
            db.kv_set("oauth:google:main", old)
            db.kv_set("oauth_accounts:google", [{"slug": "main", "label": "Main", "email": old.get("email", ""),
                                                 "default": True}])
            db.execute("DELETE FROM kv WHERE k=?", ("oauth:google",))

    def accounts(self, provider: str = "google") -> list[dict]:
        return list(self.edwin.db.kv_get(f"oauth_accounts:{provider}", []) or [])

    def _save_accounts(self, provider: str, accts: list[dict]) -> None:
        if accts and not any(a.get("default") for a in accts):
            accts[0]["default"] = True
        self.edwin.db.kv_set(f"oauth_accounts:{provider}", accts)

    def resolve(self, provider: str, account: str | None) -> dict:
        """Find an account by nickname, email or part of either; None → the default account."""
        accts = self.accounts(provider)
        if not accts:
            raise RuntimeError(f"{provider.title()} isn't connected. Open Settings → Integrations and press Connect.")
        if not account or _norm(account) in ("default", ""):
            return next((a for a in accts if a.get("default")), accts[0])
        w = _norm(account)
        for test in (lambda a: _norm(a["label"]) == w or a["slug"] == _slug(account) or _norm(a.get("email", "")) == w,
                     lambda a: w in _norm(a["label"]) or w in _norm(a.get("email", "")),
                     lambda a: all(x in _norm(a["label"] + " " + a.get("email", "")) for x in w.split())):
            hit = [a for a in accts if test(a)]
            if len(hit) == 1:
                return hit[0]
        raise RuntimeError(f"No {provider.title()} account called '{account}'. Connected: " +
                           ", ".join(f"{a['label']} ({a.get('email') or 'email unknown'})" for a in accts))

    def rename(self, provider: str, account: str, new_label: str) -> dict:
        acct = self.resolve(provider, account)
        new_label = new_label.strip()
        accts = self.accounts(provider)
        if any(a["slug"] != acct["slug"] and _norm(a["label"]) == _norm(new_label) for a in accts):
            raise RuntimeError(f"Another account is already called '{new_label}'.")
        for a in accts:
            if a["slug"] == acct["slug"]:
                a["label"] = new_label
                acct = a
        self._save_accounts(provider, accts)
        return acct

    def set_default(self, provider: str, account: str) -> dict:
        acct = self.resolve(provider, account)
        accts = self.accounts(provider)
        for a in accts:
            a["default"] = a["slug"] == acct["slug"]
        self._save_accounts(provider, accts)
        return acct

    def _key(self, provider: str, account: str | None = None) -> str:
        if PROVIDERS.get(provider, {}).get("multi"):
            return f"oauth:{provider}:{self.resolve(provider, account)['slug']}"
        return f"oauth:{provider}"
    def redirect_uri(self, provider: str, started_on: str = "") -> str:
        """Where the provider sends the browser back after sign-in. Google only accepts localhost or a real public
        https address — never a home-network IP like 192.168.x.x. A sign-in started on this computer (localhost)
        comes back via localhost even when a Public URL is set (that one is for phones, Twilio, Tailscale…), so the
        localhost address from the setup guide keeps working; a sign-in started from elsewhere uses the Public URL."""
        s = self.edwin.settings
        local = f"http://localhost:{s.port}/api/oauth/{provider}/callback"
        host = (urllib.parse.urlsplit(started_on).hostname or "") if started_on else ""
        if not s.public_base_url or host in ("localhost", "127.0.0.1", "::1"):
            return local
        return f"{s.public_base_url.rstrip('/')}/api/oauth/{provider}/callback"

    def redirect_uris(self, provider: str) -> list[str]:
        """Every address the provider's app settings must list (Google: Authorized redirect URIs), exactly."""
        s = self.edwin.settings
        out = [f"http://localhost:{s.port}/api/oauth/{provider}/callback"]
        if s.public_base_url:
            out.append(f"{s.public_base_url.rstrip('/')}/api/oauth/{provider}/callback")
        return out

    def creds(self, provider: str) -> tuple[str, str]:
        p = PROVIDERS[provider]
        s = self.edwin.settings
        return getattr(s, p["id"]), getattr(s, p["secret"])

    def authorize_url(self, provider: str, account: str = "", back_to: str = "") -> str:
        p = PROVIDERS[provider]
        cid, _ = self.creds(provider)
        if not cid:
            raise ValueError(f"Enter the {provider} client ID and secret in Settings first.")
        state = secrets.token_urlsafe(16)
        redirect = self.redirect_uri(provider, back_to)
        self.edwin.db.kv_set(f"oauth_state:{state}", {"provider": provider, "ts": time.time(),
                                                      "account": (account or "").strip()[:60],
                                                      "back_to": back_to, "redirect": redirect})
        q = {"client_id": cid, "redirect_uri": redirect, "response_type": "code",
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
        self.last_back_to = (st or {}).get("back_to", "")
        if not st or st["provider"] != provider or time.time() - st["ts"] > 900:
            raise RuntimeError("Login link expired or invalid — start the connection again.")
        self.edwin.db.execute("DELETE FROM kv WHERE k=?", (f"oauth_state:{state}",))
        tok = await self._token_request(provider, {"grant_type": "authorization_code", "code": code,
                                                   "redirect_uri": st.get("redirect") or self.redirect_uri(provider)})
        if PROVIDERS[provider].get("multi"):
            return self._add_account(provider, tok, st.get("account", ""))
        self._store(f"oauth:{provider}", tok, extra or {})

    def _add_account(self, provider: str, tok: dict, label: str) -> dict:
        email = _jwt_email(tok.get("id_token", ""))
        accts = self.accounts(provider)
        # reconnecting the same Google account keeps its slot (and nickname unless a new one was typed)
        same = next((a for a in accts if email and a.get("email", "").lower() == email.lower()), None)
        if not same and label:
            same = next((a for a in accts if _norm(a["label"]) == _norm(label)), None)
        if same:
            same["label"] = label or same["label"]
            same["email"] = email or same.get("email", "")
            acct = same
        else:
            label = label or (email.split("@")[0] if email else f"Account {len(accts) + 1}")
            slug, n = _slug(label), 2
            while any(a["slug"] == slug for a in accts):
                slug, n = f"{_slug(label)}-{n}", n + 1
            acct = {"slug": slug, "label": label, "email": email, "default": not accts}
            accts.append(acct)
        acct.pop("expired", None)
        self._save_accounts(provider, accts)
        self._store(f"oauth:{provider}:{acct['slug']}", tok, {"email": email})
        return acct

    def save_manual(self, provider: str, refresh_token: str, extra: dict) -> None:
        """For QuickBooks: paste a refresh token + company (realm) ID from Intuit's OAuth Playground."""
        self._store(f"oauth:{provider}", {"refresh_token": refresh_token, "access_token": "", "expires_in": 0}, extra)

    def _store(self, key: str, tok: dict, extra: dict) -> None:
        cur = self.edwin.db.kv_get(key, {}) or {}
        cur.update({k: v for k, v in extra.items() if v})
        cur["access_token"] = tok.get("access_token", "")
        if tok.get("refresh_token"):
            cur["refresh_token"] = tok["refresh_token"]
        cur["expires_at"] = time.time() + float(tok.get("expires_in", 3600)) - 60
        cur["connected_at"] = cur.get("connected_at") or time.time()
        self.edwin.db.kv_set(key, cur)
        if tok.get("refresh_token"):        # a fresh sign-in: the "needs reconnecting" note can fire again later
            self.edwin.db.execute("DELETE FROM kv WHERE k=?", (f"oauth_expired_note:{key}",))

    def connected(self, provider: str) -> bool:
        if PROVIDERS.get(provider, {}).get("multi"):
            return bool(self.accounts(provider))
        return bool((self.edwin.db.kv_get(f"oauth:{provider}", {}) or {}).get("refresh_token"))

    def info(self, provider: str) -> dict:
        d = dict(self.edwin.db.kv_get(f"oauth:{provider}", {}) or {})
        return {k: v for k, v in d.items() if "token" not in k}

    def disconnect(self, provider: str, account: str | None = None) -> None:
        if PROVIDERS.get(provider, {}).get("multi"):
            accts = self.accounts(provider)
            gone = [self.resolve(provider, account)] if account else accts
            for a in gone:
                self.edwin.db.execute("DELETE FROM kv WHERE k=?", (f"oauth:{provider}:{a['slug']}",))
            self._save_accounts(provider, [a for a in accts if a["slug"] not in {g["slug"] for g in gone}])
            return
        self.edwin.db.execute("DELETE FROM kv WHERE k=?", (f"oauth:{provider}",))

    async def access_token(self, provider: str, account: str | None = None) -> str:
        key = self._key(provider, account)
        cur = self.edwin.db.kv_get(key, {}) or {}
        if not cur.get("refresh_token"):
            raise RuntimeError(f"{provider.title()} isn't connected. Open Settings → Integrations and press Connect.")
        if cur.get("access_token") and time.time() < cur.get("expires_at", 0):
            return cur["access_token"]
        try:
            tok = await self._token_request(provider, {"grant_type": "refresh_token",
                                                       "refresh_token": cur["refresh_token"]})
        except RuntimeError as ex:
            if "invalid_grant" not in str(ex):
                raise
            raise RuntimeError(await self._expired(provider, account, key)) from None
        self._store(key, tok, {})  # Intuit rotates refresh tokens — _store keeps the newest
        return tok["access_token"]

    async def _expired(self, provider: str, account: str | None, key: str) -> str:
        """The saved sign-in was expired or revoked by the provider (Google: 'invalid_grant'). Mark it, tell the
        owner once, and return a plain explanation instead of the raw token error."""
        name = provider.title()
        if PROVIDERS.get(provider, {}).get("multi"):
            acct = self.resolve(provider, account)
            name = f"{name} ({acct['label']}{', ' + acct['email'] if acct.get('email') else ''})"
            accts = self.accounts(provider)
            for a in accts:
                if a["slug"] == acct["slug"] and not a.get("expired"):
                    a["expired"] = time.time()
                    self._save_accounts(provider, accts)
                    break
        msg = (f"{name} sign-in has expired or was revoked, so Edwin can't reach it. Reconnect it in Settings → "
               f"Integrations → {provider.title()} (press Reconnect).")
        if provider == "google":
            msg += (" If this happens about every 7 days, your Google Cloud app is still in Testing: open Google "
                    "Auth Platform → Audience → Publish app.")
        flag = f"oauth_expired_note:{key}"
        if not self.edwin.db.kv_get(flag):
            self.edwin.db.kv_set(flag, time.time())
            try:
                await self.edwin.notify(f"{provider.title()} needs reconnecting", msg, priority="high", push=True)
            except Exception:
                pass
        return msg
