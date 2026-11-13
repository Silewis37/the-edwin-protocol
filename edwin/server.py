"""HTTP + WebSocket server: serves the HUD and the API every client (HUD, CLI, phone, sensor) uses."""
from __future__ import annotations

import asyncio
import os
import base64
import hmac
import json
import re
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, integrations, protocols
from .app import Edwin
from .config import SECRET_FIELDS, get_settings, update_settings
from .tools.files import safe_path
from .tools.tracker import latest_metrics, series
from .voice.audio import pcm16_b64_to_float, decode_any
from .voice.speaker import ENROLL_PHRASES
from .voice.tts import EDGE_VOICES

log = logging.getLogger("edwin.server")
WEB = Path(__file__).resolve().parent / "web"
LOOPBACK = {"127.0.0.1", "::1", "localhost"}

edwin: Edwin | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global edwin
    edwin = Edwin(get_settings())
    await edwin.start()
    yield
    await edwin.stop()


BOOT = time.time()   # identifies this Edwin process (the update screen watches for a restart)
app = FastAPI(title="Edwin", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)


# ── auth ────────────────────────────────────────────────────────────
def _token_ok(tok: str | None) -> bool:
    return bool(tok) and hmac.compare_digest(tok, edwin.settings.auth_token)


PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "forwarded",
                 "cf-connecting-ip", "cf-ray", "tailscale-funnel-request", "tailscale-user-login", "via")


def _trusted_local(host: str | None, headers=None) -> bool:
    """Only someone sitting at this computer skips the token. A tunnel (Tailscale Funnel/Serve, Cloudflare, ngrok,
    a reverse proxy) also connects from 127.0.0.1, so anything relayed — forwarding headers, or a Host that isn't
    this machine's loopback name — must use the token like everyone else."""
    if host not in LOOPBACK or edwin.settings.host not in LOOPBACK:
        return False
    if headers is not None:
        if any(h in headers for h in PROXY_HEADERS):
            return False
        name = headers.get("host", "").rsplit(":", 1)[0].strip("[]").lower()
        if name and name not in LOOPBACK:
            return False
    return True


def authed(request: Request) -> None:
    tok = (request.headers.get("authorization", "").removeprefix("Bearer ").strip()
           or request.cookies.get("edwin_token") or request.query_params.get("token"))
    if _token_ok(tok) or _trusted_local(request.client.host if request.client else None, request.headers):
        return
    raise HTTPException(401, "Unauthorized — open Edwin with your access token.")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "microphone=(self), geolocation=(self)"
    # Always revalidate the HUD's own files so an update takes effect on the next reload (no stale JS).
    p = request.url.path
    if p == "/" or p.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


# ── HUD ─────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    tok = request.query_params.get("token")
    if tok and _token_ok(tok):
        resp = RedirectResponse("/")
        resp.set_cookie("edwin_token", tok, httponly=True, samesite="lax", max_age=365 * 86400,
                        secure=request.url.scheme == "https")
        return resp
    return FileResponse(WEB / "index.html")


# ── each agent's own page (installable as its own app) ──────────────
def _bind_agent_page(sid: str) -> None:
    """'ag-forge' (or 'ag-forge-sam') is Forge's page: bind it to Forge — never the HUD's active agent."""
    if not sid.startswith("ag-") or getattr(edwin, "modes", None) is None:
        return
    slug = sid[3:]
    ok, m = edwin.modes.by_slug(slug)
    if not ok and "-" in slug:
        ok, m = edwin.modes.by_slug(slug.rsplit("-", 1)[0])
    if ok and edwin.modes.channel_agent(sid) is None:
        edwin.modes.set_channel_agent(sid, m)


def _resume_thread_agent(client) -> None:
    """Opening an old chat that an agent call-out started makes that agent active again."""
    M = getattr(edwin, "modes", None)
    if M is None or client.session_id.startswith("ag-"):
        return
    name = M.thread_agent(client.session_id)
    if not name or not M.get(name):
        return
    person = edwin.people.resolve_typed(getattr(client, "profile", "") or None)
    if M.active_name(person) != name:
        M.set_active(person, name)


def _agent_or_404(slug: str) -> dict | None:
    ok, m = edwin.modes.by_slug(slug)
    if not ok:
        raise HTTPException(404, "No agent by that name")
    return m


# ── public legal pages for text-message registration (no sign-in; nothing private on them) ──
@app.get("/legal/terms", response_class=HTMLResponse)
async def legal_terms():
    from . import legal
    return HTMLResponse(legal.terms(edwin))


@app.get("/legal/privacy", response_class=HTMLResponse)
async def legal_privacy():
    from . import legal
    return HTMLResponse(legal.privacy(edwin))


@app.get("/legal/sms", response_class=HTMLResponse)
async def legal_sms():
    from . import legal
    return HTMLResponse(legal.sms(edwin))


@app.get("/agent/{slug}", response_class=HTMLResponse)
async def agent_page(slug: str, request: Request):
    _agent_or_404(slug)
    tok = request.query_params.get("token")
    if tok and _token_ok(tok):
        resp = RedirectResponse(f"/agent/{slug}")
        resp.set_cookie("edwin_token", tok, httponly=True, samesite="lax", max_age=365 * 86400,
                        secure=request.url.scheme == "https")
        return resp
    return FileResponse(WEB / "agent.html")


@app.get("/agent/{slug}/manifest.webmanifest")
async def agent_manifest(slug: str):
    m = _agent_or_404(slug)
    pub = edwin.modes.public(m)
    color = pub["color"] or "#8FE3FF"
    return JSONResponse({"name": f"{pub['label']} · {edwin.settings.assistant_name}", "short_name": pub["label"],
                         "id": f"/agent/{pub['slug']}", "start_url": f"/agent/{pub['slug']}",
                         "scope": f"/agent/{pub['slug']}", "display": "standalone",
                         "background_color": "#02060c", "theme_color": color,
                         "icons": [{"src": f"/api/agents/{pub['slug']}/icon.png", "sizes": "512x512", "type": "image/png"},
                                   {"src": f"/api/agents/{pub['slug']}/icon.svg", "sizes": "any", "type": "image/svg+xml"}]})


@app.get("/api/agents/{slug}/icon.{ext}")
async def agent_icon(slug: str, ext: str):
    from .agent_avatar import png, svg
    pub = edwin.modes.public(_agent_or_404(slug))
    if ext == "svg":
        return Response(svg(pub["reactor"], pub["color"], pub["core"]), media_type="image/svg+xml",
                        headers={"Cache-Control": "max-age=300"})
    data = png(pub["reactor"], pub["color"], pub["core"], 512) if ext == "png" else None
    if data is None:
        return RedirectResponse(f"/api/agents/{slug}/icon.svg")
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=300"})


@app.get("/api/agents")
async def agents_list(request: Request):
    authed(request)
    M = edwin.modes
    return {"assistant": edwin.settings.assistant_name,
            "agents": [{**M.public(None), "page": f"/agent/{M.slug(None)}"}] +
                      [{**M.public(m), "page": f"/agent/{M.slug(m)}"} for m in M.all()]}


@app.get("/api/agents/{slug}")
async def agent_info(slug: str, request: Request):
    authed(request)
    return {**edwin.modes.public(_agent_or_404(slug)), "assistant": edwin.settings.assistant_name}


@app.get("/manifest.webmanifest")
async def manifest():
    return JSONResponse({"name": edwin.settings.assistant_name, "short_name": edwin.settings.assistant_name,
                         "start_url": "/", "display": "standalone", "background_color": "#02060c",
                         "theme_color": "#02060c", "icons": [{"src": "/static/edwin.png", "sizes": "512x512", "type": "image/png"}],
                         # Android: "Share → Edwin" sends a photo/screenshot/text straight to Forward to Edwin
                         "share_target": {"action": "/api/intake/share", "method": "POST",
                                          "enctype": "multipart/form-data",
                                          "params": {"title": "title", "text": "text", "url": "url",
                                                     "files": [{"name": "files", "accept": ["image/*"]}]}}})


app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/health")
async def health():
    return {"ok": True, "version": __version__, "boot": BOOT}


@app.post("/api/login")
async def login(request: Request):
    body = await request.json()
    if not _token_ok(body.get("token")):
        raise HTTPException(401, "Wrong access token")
    resp = JSONResponse({"ok": True})
    resp.set_cookie("edwin_token", body["token"], httponly=True, samesite="lax", max_age=365 * 86400,
                    secure=request.url.scheme == "https")
    return resp


@app.get("/api/whoami")
async def whoami(request: Request):
    try:
        authed(request)
        return {"ok": True}
    except HTTPException:
        return {"ok": False}


# ── state snapshot for the HUD ──────────────────────────────────────
@app.get("/api/state")
async def state(request: Request):
    authed(request)
    e = edwin
    return {
        "version": __version__, "settings": e.settings.public_dict(), "people": e.people.list(),
        "integrations": integrations.status(e.settings), "presence": e.presence.summary(),
        "jobs": e.scheduler.upcoming(20), "metrics": latest_metrics(e.db), "protocols": protocols.list_protocols(e.db),
        "usage": e.usage_today(), "sessions": e.sessions.list()[:30], "voices": EDGE_VOICES,
        "stt_available": e.stt.available and e.settings.stt_provider == "whisper",
        "speaker_backend": e.people.engine.backend, "privacy": e.db.kv_get("privacy_mode", False),
        "lockdown": e.lockdown_on,
        "standby": e.standby_on,
        "oauth": {"google": e.oauth.connected("google"), "google_accounts": e.oauth.accounts("google"),
                  "quickbooks": e.oauth.connected("quickbooks"),
                  "quickbooks_info": e.oauth.info("quickbooks")},
        "public_url": e.public_url(), "enroll_phrases": ENROLL_PHRASES,
        "api_catalog": _catalog_summary(),
        "alerts": e.db.kv_get("alerts", []),
        "mcp": e.mcp.status, "telegram": e.telegram.status, "computers": e.nodes.list(),
        "discord": {"status": e.discord.status, "invite": e.discord.invite_url()},
    }


def _catalog_summary() -> dict:
    p = Path(__file__).resolve().parent / "data" / "public_apis.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        counts: dict[str, int] = {}
        for a in d["apis"]:
            counts[a["category"]] = counts.get(a["category"], 0) + 1
        return {"total": len(d["apis"]), "summary": d.get("summary", {}), "categories": counts}
    except Exception:
        return {"total": 0, "summary": {}, "categories": {}}


@app.get("/api/apis")
async def apis(request: Request, q: str = "", category: str = "", tier: str = "", limit: int = 100):
    authed(request)
    p = Path(__file__).resolve().parent / "data" / "public_apis.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    status_file = edwin.settings.data_path / "api_status.json"
    alive = json.loads(status_file.read_text()) if status_file.exists() else {}
    words = q.lower().split()
    out = []
    for a in d["apis"]:
        if category and a["category"] != category:
            continue
        if tier and a["tier"] != tier:
            continue
        hay = f"{a['name']} {a['description']}".lower()
        if words and not all(w in hay for w in words):
            continue
        out.append({**a, "alive": alive.get(a["id"])})
        if len(out) >= limit:
            break
    return {"apis": out}


# ── settings ────────────────────────────────────────────────────────
@app.post("/api/settings")
async def set_settings(request: Request):
    authed(request)
    changes = await request.json()
    # Empty strings for secrets mean "unchanged" unless explicitly cleared
    for k in list(changes):
        if k in SECRET_FIELDS and changes[k] in ("", None, True) and not changes.get(f"__clear_{k}"):
            changes.pop(k)
    edwin.apply_settings({k: v for k, v in changes.items() if not k.startswith("__")})
    return {"ok": True, "settings": edwin.settings.public_dict()}


@app.post("/api/integrations/{iid}")
async def set_integration(iid: str, request: Request):
    authed(request)
    body = await request.json()
    i = integrations.BY_ID.get(iid)
    if not i:
        raise HTTPException(404)
    changes = {k: v for k, v in (body.get("fields") or {}).items()
               if not (k in SECRET_FIELDS and v in ("", None, True))}
    if "enabled" in body:
        cur = dict(edwin.settings.integrations or {})
        cur[iid] = bool(body["enabled"])
        changes["integrations"] = cur
    update_settings(changes)
    edwin.on_settings_changed()
    return {"ok": True, "integrations": integrations.status(edwin.settings)}


@app.post("/api/integrations/{iid}/test")
async def test_integration(iid: str, request: Request):
    """Checks an integration's credentials for real (GitHub for now)."""
    authed(request)
    if iid == "github" and getattr(edwin, "github", None):
        return await edwin.github.check()
    if iid == "ntfy":
        return await _test_ntfy()
    return {"ok": False, "message": "No test for this integration yet."}


NTFY_TOPIC = re.compile(r"^[-_A-Za-z0-9]{1,64}$")


async def _test_ntfy() -> dict:
    s = edwin.settings
    topic = (s.ntfy_topic or "").strip()
    if not topic:
        return {"ok": False, "message": "Enter a topic name first."}
    if not NTFY_TOPIC.match(topic):
        bad = sorted({c for c in topic if not re.match(r"[-_A-Za-z0-9]", c)})
        fix = re.sub(r"[^-_A-Za-z0-9]", "", topic.replace(" ", "-"))[:64]
        return {"ok": False, "message": f"ntfy topic names can only use letters, numbers, - and _ (this one has "
                                        f"{' '.join(repr(c) for c in bad)}). Try “{fix}” — use the same name in the "
                                        f"ntfy app."}
    try:
        r = await edwin.http.post(f"{(s.ntfy_server or 'https://ntfy.sh').rstrip('/')}/{topic}",
                                  content=f"Test from {s.assistant_name}: phone alerts work.".encode(),
                                  headers={"Title": f"{s.assistant_name} test", "Priority": "3"}, timeout=15)
    except Exception as ex:
        return {"ok": False, "message": f"Couldn't reach the ntfy server: {ex}"}
    if r.status_code >= 400:
        return {"ok": False, "message": f"ntfy said {r.status_code}: {r.text[:200]}"}
    return {"ok": True, "message": f"Sent a test alert to “{topic}”. If it didn't arrive, check the ntfy app is "
                                   f"subscribed to exactly that name."}


@app.get("/api/guides/{gid}")
async def guide(gid: str, request: Request):
    authed(request)
    p = Path(__file__).resolve().parent / "data" / "guides" / f"{gid.replace('/', '').replace('..', '')}.md"
    if not p.exists():
        raise HTTPException(404)
    return {"markdown": p.read_text(encoding="utf-8")}


@app.post("/api/apikeys")
async def add_api_key(request: Request):
    authed(request)
    b = await request.json()
    keys = dict(edwin.settings.api_keys or {})
    if b.get("delete"):
        keys.pop(b["host"], None)
    else:
        entry = {"value": b["value"]}
        if b.get("header"):
            entry["header"] = b["header"]
        else:
            entry["param"] = b.get("param") or "api_key"
        keys[b["host"].strip().lower()] = entry
    update_settings({"api_keys": keys})
    return {"ok": True, "hosts": sorted(keys)}


@app.get("/api/apikeys")
async def list_api_keys(request: Request):
    authed(request)
    return {"hosts": [{"host": h, "via": v.get("header") or ("?" + v.get("param", "api_key"))}
                      for h, v in (edwin.settings.api_keys or {}).items()]}


# ── people & voice enrollment ───────────────────────────────────────
@app.get("/api/people")
async def people(request: Request):
    authed(request)
    return {"people": edwin.people.list(), "backend": edwin.people.engine.backend}


@app.post("/api/people")
async def people_add(request: Request):
    authed(request)
    b = await request.json()
    p = edwin.people.upsert(b["name"], b.get("role", "member"), b.get("honorific", ""), b.get("notes", ""))
    if "assistant_name" in b:
        edwin.people.set_assistant_name(p["id"], b["assistant_name"] or "")
        p = edwin.people.get(p["id"])
        edwin.hub.broadcast_nowait({"type": "people"})
    return {"ok": True, "person": {k: v for k, v in p.items() if k not in ("embedding", "samples")}}


@app.delete("/api/people/{name}")
async def people_del(name: str, request: Request):
    authed(request)
    return {"ok": edwin.people.delete(name)}


# ── contacts (each person's own list; the owner's HUD can manage everyone's) ──
def _contact_owner(person: str) -> int:
    row = edwin.people.get(person) if person else None
    if not row:
        row = edwin.people.get(edwin.people.owner().id) if person in ("", "owner") else None
    if not row or row["role"] == "guest":
        raise HTTPException(404, "No such person (guests have no contacts).")
    return row["id"]


@app.get("/api/contacts")
async def contacts_list(request: Request, person: str = "", q: str = ""):
    authed(request)
    pid = _contact_owner(person)
    return {"person": edwin.people.get(pid)["name"], "contacts": edwin.contacts.list(pid, q)}


@app.post("/api/contacts")
async def contacts_save(request: Request):
    authed(request)
    b = await request.json()
    pid = _contact_owner(b.pop("person", ""))
    cid = b.pop("id", None)
    try:
        return {"ok": True, "contact": edwin.contacts.save(pid, b, int(cid) if cid else None)}
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}


@app.delete("/api/contacts/{cid}")
async def contacts_delete(cid: int, request: Request, person: str = ""):
    authed(request)
    return {"ok": edwin.contacts.delete(_contact_owner(person), cid)}


@app.get("/api/addresses")
async def addresses_list(request: Request, person: str = ""):
    authed(request)
    pid = _contact_owner(person)
    return {"person": edwin.people.get(pid)["name"], "addresses": edwin.addresses.list(pid)}


@app.post("/api/addresses")
async def addresses_save(request: Request):
    """{person, name, address, note} saves (checked on the map); {person, name, remove: true} deletes."""
    authed(request)
    b = await request.json()
    pid = _contact_owner(b.get("person", ""))
    name = str(b.get("name") or "").strip()
    if b.get("remove"):
        return {"ok": edwin.addresses.remove(pid, name)}
    if b.get("old_name") and b["old_name"] != name:
        edwin.addresses.remove(pid, b["old_name"])
    lat = lon = None
    try:
        from .tools.routes_tools import lookup
        hit = await lookup(edwin, str(b.get("address") or ""), None)
        if hit:
            lat, lon = hit[0], hit[1]
    except Exception:
        pass
    try:
        row = edwin.addresses.save(pid, name, str(b.get("address") or ""), lat=lat, lon=lon, note=str(b.get("note") or ""))
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True, "address": row, "found": lat is not None}


@app.post("/api/contacts/import")
async def contacts_import(request: Request, person: str = ""):
    authed(request)
    pid = _contact_owner(person)
    text = (await request.body()).decode("utf-8", "replace")
    return {"ok": True, "imported": edwin.contacts.import_vcf(pid, text)}


# ── password vault ──
def _vault_pid(person: str) -> int:
    return _contact_owner(person)


@app.get("/api/vault")
async def vault_get(request: Request, person: str = ""):
    """Locked: only counts and how to verify. Unlocked (this person verified): the entries (no passwords)."""
    authed(request)
    pid = _vault_pid(person)
    V, F = edwin.vault, edwin.faceid
    caps = edwin.db.kv_get("auth_caps", {}) or {}
    comps = [{"name": n["name"], "online": n.get("online", True), **caps.get(n["name"], {}),
              "method": (edwin.settings.vault_methods or {}).get(n["name"], "auto"),
              "effective": V.method_for(n["name"], pid)} for n in edwin.nodes.list()]
    unlocked = V.is_unlocked(pid)
    count = edwin.db.one("SELECT COUNT(*) n FROM vault WHERE person_id=?", (pid,))["n"]
    return {"person": edwin.people.get(pid)["name"], "is_owner": pid == edwin.people.owner().id, "unlocked": unlocked,
            "unlocked_until": V._unlocked.get(pid, 0), "count": count, "entries": V.list(pid) if unlocked else [],
            "has_pin": V.has_pin(pid), "face_photos": F.enrolled(pid), "face": F.status(), "computers": comps,
            "methods": [{"id": k, "label": v} for k, v in __import__("edwin.vault", fromlist=["METHODS"]).METHODS.items()],
            "setup_open": not V.has_pin(pid) and not F.enrolled(pid)}


@app.post("/api/vault/unlock")
async def vault_unlock(request: Request):
    """Verify from Settings: {person, pin} | {person, frames:[jpeg data URLs]} | {person, hello: computer}."""
    authed(request)
    b = await request.json()
    pid = _vault_pid(b.get("person", ""))
    V = edwin.vault
    if b.get("pin") is not None:
        if V.check_pin(pid, str(b["pin"])):
            V.unlock(pid, "vault PIN")
            return {"ok": True}
        return {"ok": False, "error": "Wrong PIN."}
    if b.get("frames"):
        try:
            await edwin.faceid.ensure_models()
            r = await asyncio.to_thread(edwin.faceid.verify, pid, b["frames"])
        except Exception as ex:
            return {"ok": False, "error": f"Face check unavailable: {ex}"}
        if r.get("ok"):
            V.unlock(pid, f"face ({r.get('score')})")
            return {"ok": True, "score": r.get("score")}
        edwin.db.log("vault", {"person": pid, "failed": "face", "score": r.get("score")})
        return {"ok": False, "error": r.get("reason"), "score": r.get("score")}
    if b.get("hello"):
        if pid != edwin.people.owner().id:
            return {"ok": False, "error": "Windows Hello verifies the PC's Windows account, so it only unlocks the owner's vault."}
        r = await edwin.nodes.command(b["hello"], "auth.hello", {"message": "Unlock Edwin's password vault"}, timeout=120)
        if r.get("ok"):
            V.unlock(pid, f"Windows Hello on {b['hello']}")
            return {"ok": True}
        return {"ok": False, "error": r.get("error") or "Windows Hello didn't confirm it."}
    return {"ok": False, "error": "Nothing to verify."}


@app.post("/api/vault/lock")
async def vault_lock(request: Request):
    authed(request)
    b = await request.json()
    edwin.vault.lock(_vault_pid(b.get("person", "")) if b.get("person") else None)
    return {"ok": True}


@app.post("/api/vault/answer/{rid}")
async def vault_answer(rid: str, request: Request):
    """The HUD's reply to a verification Edwin asked for (face frames, PIN, or cancel)."""
    authed(request)
    return {"ok": edwin.vault.answer(rid, await request.json())}


def _vault_open(pid: int) -> None:
    if not edwin.vault.is_unlocked(pid):
        raise HTTPException(403, "Verify first (the vault is locked).")


@app.post("/api/vault/entry")
async def vault_entry(request: Request):
    authed(request)
    b = await request.json()
    pid = _vault_pid(b.get("person", ""))
    _vault_open(pid)
    if not (b.get("site") or "").strip():
        return {"ok": False, "error": "Give it a name (e.g. Netflix)."}
    eid = edwin.vault.save(pid, b["site"], b.get("username", ""), b.get("password"), b.get("url", ""),
                           b.get("notes"), int(b["id"]) if b.get("id") else None)
    return {"ok": True, "id": eid}


@app.post("/api/vault/reveal")
async def vault_reveal(request: Request):
    authed(request)
    b = await request.json()
    pid = _vault_pid(b.get("person", ""))
    _vault_open(pid)
    edwin.db.log("vault", {"person": pid, "revealed": int(b["id"])})
    return {"ok": True, **edwin.vault.reveal(pid, int(b["id"]))}


@app.delete("/api/vault/entry/{eid}")
async def vault_delete(eid: int, request: Request, person: str = ""):
    authed(request)
    pid = _vault_pid(person)
    _vault_open(pid)
    edwin.vault.delete(pid, eid)
    return {"ok": True}


@app.post("/api/vault/import")
async def vault_import(request: Request, person: str = ""):
    authed(request)
    pid = _vault_pid(person)
    _vault_open(pid)
    return {"ok": True, "imported": edwin.vault.import_csv(pid, (await request.body()).decode("utf-8", "replace"))}


@app.get("/api/vault/generate")
async def vault_generate(request: Request, length: int = 20):
    authed(request)
    return {"password": edwin.vault.generate(length)}


@app.post("/api/vault/setup")
async def vault_setup(request: Request):
    """Set the vault PIN / enroll face photos / clear photos. First setup is open; after that, verify first."""
    authed(request)
    b = await request.json()
    pid = _vault_pid(b.get("person", ""))
    V, F = edwin.vault, edwin.faceid
    if (V.has_pin(pid) or F.enrolled(pid)) and not V.is_unlocked(pid):
        raise HTTPException(403, "Verify first (to change how this vault is protected).")
    out: dict = {"ok": True}
    try:
        if b.get("pin"):
            V.set_pin(pid, str(b["pin"]))
            out["pin"] = True
        if b.get("clear_faces"):
            F.clear(pid)
        if b.get("images"):
            await F.ensure_models()
            out["faces"] = await asyncio.to_thread(F.enroll, pid, b["images"])
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    except Exception as ex:
        return {"ok": False, "error": f"Face setup failed: {ex}"}
    if b.get("methods"):
        m = dict(edwin.settings.vault_methods or {})
        m.update({k: v for k, v in b["methods"].items() if v in ("auto", "hello", "face", "pin")})
        update_settings({"vault_methods": m})
        edwin.settings.vault_methods = m
    if b.get("recheck"):
        for n in edwin.nodes.list():
            await edwin.nodes.probe_auth(n["name"])
    return out


@app.get("/api/access")
async def access_get(request: Request):
    """Areas, presets and every person's access profile (PINs never leave the server)."""
    authed(request)
    from .access import AREAS, PRESETS, VERIFY
    return {"areas": [{"id": k, "label": v["label"], "desc": v["desc"]} for k, v in AREAS.items()],
            "presets": [{"id": k, "label": v["label"], "allow": v["allow"], "verify": v["verify"], "rules": v["rules"]}
                        for k, v in PRESETS.items()],
            "verify": [{"id": k, "label": v} for k, v in VERIFY.items()],
            "people": edwin.access.summary(), "google": [a["label"] for a in edwin.oauth.accounts("google")],
            "phone_ready": not edwin.phone.configured(), "edwin_number": edwin.settings.phone_number}


@app.post("/api/access/{name}")
async def access_set(name: str, request: Request):
    authed(request)
    b = await request.json()
    try:
        if b.get("clear"):
            edwin.access.clear_profile(name)
            return {"ok": True, "profile": {}}
        return {"ok": True, "profile": edwin.access.set_profile(name, b)}
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}


@app.post("/api/people/{name}/enroll")
async def enroll(name: str, request: Request):
    authed(request)
    b = await request.json()
    audio = pcm16_b64_to_float(b["pcm16"])
    try:
        return await asyncio.to_thread(edwin.people.enroll_sample, name, audio)
    except Exception as ex:
        return {"ok": False, "error": str(ex)}


@app.post("/api/people/{name}/reset_voice")
async def reset_voice(name: str, request: Request):
    authed(request)
    edwin.people.reset_voice(name)
    return {"ok": True}


@app.post("/api/voice/identify")
async def identify(request: Request):
    authed(request)
    b = await request.json()
    person, info = await asyncio.to_thread(edwin.people.identify, pcm16_b64_to_float(b["pcm16"]))
    return {"name": person.name, "role": person.role, **info}


@app.post("/api/tts/preview")
async def tts_preview(request: Request):
    authed(request)
    b = await request.json()
    voice = str(b.get("voice") or "").strip()
    from .modes import VOICE_RE
    if voice and not VOICE_RE.match(voice):
        voice = ""
    res = await edwin.tts.synth(b.get("text") or f"Good evening. {edwin.settings.assistant_name} at your service.",
                                voice=voice)
    if not res:
        return JSONResponse({"browser": True})
    return Response(res[0], media_type=res[1])


# ── presence ────────────────────────────────────────────────────────
@app.get("/api/presence")
async def presence(request: Request):
    authed(request)
    return {"devices": edwin.presence.summary(), "public_url": edwin.public_url(),
            "link_problem": edwin.phone_link_problem(),
            "ble": {"available": edwin.presence.ble.available, "error": edwin.presence.ble.error}}


@app.post("/api/presence/devices")
async def presence_device(request: Request):
    authed(request)
    b = await request.json()
    name = b.pop("name")
    d = edwin.presence.upsert(name, **b)
    return {"ok": True, "device": {k: v for k, v in d.items()}}


@app.delete("/api/presence/devices/{name}")
async def presence_device_del(name: str, request: Request):
    authed(request)
    edwin.presence.delete(name)
    return {"ok": True}


@app.get("/api/presence/ble_scan")
async def ble_scan(request: Request, seconds: float = 6):
    authed(request)
    found = await edwin.presence.ble.scan(min(seconds, 15))
    return {"devices": found, "available": edwin.presence.ble.available, "error": edwin.presence.ble.error}


@app.post("/api/presence/devices/{name}/calibrate")
async def presence_calibrate(name: str, request: Request):
    authed(request)
    return await edwin.presence.calibrate(name)


@app.post("/api/presence/observe")
async def presence_observe(request: Request):
    """Reports from `edwin sensor` running on a home computer."""
    authed(request)
    await edwin.presence.observe(await request.json())
    return {"ok": True, "devices": [{"name": d["name"], "lan_host": d["lan_host"], "ble_id": d["ble_id"],
                                     "ble_name": d["ble_name"]} for d in edwin.presence.devices()]}


@app.api_route("/api/presence/{key}", methods=["GET", "POST"])
async def presence_webhook(key: str, request: Request):
    """Phone location webhook. Works with OwnTracks (HTTP mode, iPhone/Android, worldwide tracking), iPhone Shortcuts,
    Android MacroDroid / Tasker. The key itself is the secret."""
    d = edwin.presence.get(key)
    if not d or d["webhook_key"] != key:
        raise HTTPException(404)
    data = dict(request.query_params)
    if request.method == "POST":
        try:
            body = await request.json()
            if isinstance(body, dict):
                data.update(body)
        except Exception:
            try:
                data.update(dict(await request.form()))
            except Exception:
                pass
    owntracks = "_type" in data or request.headers.get("x-limit-u") is not None
    kind = data.get("_type", "location")
    if owntracks and kind not in ("location", "transition"):
        return edwin.locations.commands_for(d["name"]) if kind == "status" else []

    def num(v):
        try:
            return float(str(v).replace(",", ".")) if v not in (None, "") else None
        except ValueError:
            return None
    lat, lon = num(data.get("lat") or data.get("latitude")), num(data.get("lon") or data.get("lng") or data.get("longitude"))
    event = str(data.get("event", "")).lower()
    if owntracks and kind == "transition":
        # OwnTracks region event: only treat it as home/away when the region is called Home
        if str(data.get("desc", "")).strip().lower() != "home":
            event = ""
    batt = num(data.get("batt") or data.get("battery"))
    vel = num(data.get("vel") or data.get("speed"))               # OwnTracks: km/h
    bs = data.get("bs")                                            # OwnTracks battery status: 2 charging, 3 full
    charging = (str(bs) in ("2", "3")) if bs is not None else (
        str(data.get("charging")).lower() in ("1", "true", "yes") if "charging" in data else None)
    ts = num(data.get("tst") or data.get("timestamp"))
    if ts and ts > 1e12:
        ts /= 1000                                                 # milliseconds
    if ts and ts > time.time() + 300:
        ts = None
    st = await edwin.presence.gps_update(key, lat, lon, num(data.get("accuracy") or data.get("acc")), event,
                                         batt=batt, vel=vel, ts=ts, charging=charging)
    if owntracks:
        return edwin.locations.commands_for(d["name"])
    return {"ok": True, "zone": st.get("zone"), "distance_m": st.get("distance_m"), "place": st.get("place", ""),
            "city": st.get("city", "")}


@app.get("/api/locations")
async def locations_api(request: Request, device: str = "", hours: float = 24):
    """Live positions of every phone, plus the recent track of one (for the HUD map)."""
    authed(request)
    out = []
    for r in edwin.presence.devices():
        st = r["state"]
        if st.get("lat") is None:
            continue
        out.append({"name": r["name"], "owner": r["owner"], "lat": st["lat"], "lon": st["lon"],
                    "acc": st.get("loc_acc"), "ts": st.get("loc_ts"), "batt": st.get("batt"),
                    "charging": st.get("charging"), "vel": st.get("vel"), "place": st.get("place", ""),
                    "city": st.get("city", ""), "street": st.get("street", ""), "zone": st.get("zone"),
                    "level": edwin.locations.level(r["name"]), "level_until": edwin.locations.level_until(r["name"])})
    track = []
    if device:
        track = [[p["lat"], p["lon"], p["ts"]] for p in
                 edwin.locations.history(device, time.time() - min(hours, 24 * 31) * 3600, time.time() + 60)]
    places = [{"name": p["name"], "lat": p["lat"], "lon": p["lon"], "radius": p["radius"]}
              for p in await edwin.locations.places()]
    return {"devices": out, "track": track, "places": places, "tracking": edwin.settings.location_tracking,
            "units": edwin.settings.units}


@app.post("/api/locations/frequency")
async def locations_frequency(request: Request):
    """{device, level: saver|balanced|live} → sent to OwnTracks at the phone's next check-in."""
    authed(request)
    b = await request.json()
    try:
        edwin.locations.set_level(b["device"], b.get("level") or "", b.get("minutes"))
    except (KeyError, ValueError) as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True}


@app.post("/api/locations/request")
async def locations_request(request: Request):
    """Ask a phone for a fresh fix (delivered when it next checks in)."""
    authed(request)
    b = await request.json()
    edwin.locations.request_fix(b["device"])
    return {"ok": True}


@app.delete("/api/locations")
async def locations_clear(request: Request, device: str = ""):
    authed(request)
    if device:
        edwin.db.execute("DELETE FROM location_history WHERE device=?", (device,))
    else:
        edwin.db.execute("DELETE FROM location_history")
    return {"ok": True}


# ── data ────────────────────────────────────────────────────────────
@app.get("/api/metrics")
async def metrics(request: Request):
    authed(request)
    return {"metrics": latest_metrics(edwin.db)}


@app.get("/api/metrics/{name}")
async def metric(name: str, request: Request, days: float = 30):
    authed(request)
    return {"name": name, "points": series(edwin.db, name, time.time() - days * 86400)}


@app.get("/api/jobs")
async def jobs(request: Request):
    authed(request)
    return {"jobs": edwin.scheduler.upcoming(50)}


@app.delete("/api/jobs/{jid}")
async def job_del(jid: int, request: Request):
    authed(request)
    return {"ok": edwin.scheduler.cancel(jid)}


@app.post("/api/protocols")
async def protocol_save(request: Request):
    authed(request)
    b = await request.json()
    steps = b["steps"] if isinstance(b["steps"], list) else [s for s in b["steps"].split("\n") if s.strip()]
    edwin.db.execute("INSERT INTO protocols(name,description,steps,builtin,created) VALUES(?,?,?,0,?) ON CONFLICT(name) "
                     "DO UPDATE SET description=excluded.description, steps=excluded.steps",
                     (b["name"].lower().strip(), b.get("description", ""), json.dumps(steps), time.time()))
    return {"ok": True, "protocols": protocols.list_protocols(edwin.db)}


@app.delete("/api/protocols/{name}")
async def protocol_del(name: str, request: Request):
    authed(request)
    edwin.db.execute("DELETE FROM protocols WHERE name=? AND builtin=0", (name,))
    return {"ok": True}


@app.get("/api/sessions")
async def sessions(request: Request):
    authed(request)
    return {"sessions": edwin.sessions.list()}


@app.get("/api/sessions/{sid}/messages")
async def session_messages(sid: str, request: Request):
    authed(request)
    rows = edwin.sessions.load_with_ids(sid)
    out = []
    for r in rows:
        c = r["content"]
        if r["role"] == "user" and isinstance(c, list) and any(b.get("type") == "tool_result" for b in c):
            continue
        text = c if isinstance(c, str) else "".join(b.get("text", "") for b in c if b.get("type") == "text")
        if text.strip():
            out.append({"role": r["role"], "text": text, "speaker": r["speaker"], "ts": r["created"],
                        "engine": r.get("engine") or ""})
    return {"messages": out[-200:], "summary": edwin.sessions.summary(sid)}


@app.post("/api/sessions/{sid}/meta")
async def session_meta(sid: str, request: Request):
    authed(request)
    b = await request.json()
    meta = edwin.sessions.set_meta(sid, persona=b.get("persona"), instructions=b.get("instructions"))
    if b.get("title"):
        edwin.sessions.ensure(sid)
        edwin.sessions.set_title(sid, b["title"])
    return {"ok": True, "meta": meta}


@app.post("/api/sessions/{sid}/clear")
async def session_clear(sid: str, request: Request):
    authed(request)
    edwin.sessions.clear(sid)
    return {"ok": True}


@app.get("/api/files/{path:path}")
async def files(path: str, request: Request):
    authed(request)
    try:
        p = safe_path(edwin.settings.workspace_path, path)
    except ValueError:
        raise HTTPException(404)
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name)


@app.post("/api/upload")
async def upload(request: Request):
    authed(request)
    form = await request.form()
    saved = []
    for _, f in form.multi_items():
        if hasattr(f, "filename") and f.filename:
            dest = safe_path(edwin.settings.workspace_path, f"uploads/{Path(f.filename).name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(await f.read())
            saved.append(f"uploads/{dest.name}")
    return {"saved": saved}


@app.get("/api/diagnostics")
async def diagnostics(request: Request):
    authed(request)
    return await edwin.diagnostics()


@app.post("/api/chat")
async def chat(request: Request):
    """Simple REST entry (scripts, shortcuts, other apps)."""
    authed(request)
    b = await request.json()
    person = edwin.people.resolve_typed(b.get("as"))
    text = await edwin.agent.respond(b.get("session", "api"), b["text"], person, source="api", deep=b.get("deep", False))
    return {"text": text}


@app.get("/api/nodes")
async def nodes(request: Request):
    authed(request)
    return {"computers": edwin.nodes.list(), "local": edwin.nodes.local_name,
            "node_config_path": edwin.nodes.local_cfg.get("_path", "")}


@app.post("/api/nodes/{name}/vpn")
async def node_vpn(name: str, request: Request):
    authed(request)
    b = await request.json()
    res = await edwin.nodes.command(name, f"vpn.{b.get('action', 'list')}",
                                    {"profile": b.get("profile", ""), "minutes": b.get("minutes") or 0})
    edwin.db.log("vpn", {"by": "hud", "computer": name, **b, "ok": res.get("ok")})
    return res


@app.post("/api/nodes/{name}/apps")
async def node_apps(name: str, request: Request):
    authed(request)
    b = await request.json()
    action = b.get("action", "list")
    if action not in ("list", "search", "launch", "rescan", "running", "close"):
        raise HTTPException(400)
    res = await edwin.nodes.command(name, f"apps.{action}", {k: v for k, v in b.items() if k != "action"}, timeout=120)
    if action in ("launch", "close"):
        edwin.db.log(f"app_{action}", {"by": "hud", "computer": name, "app": b.get("name"), "ok": res.get("ok")})
    return res


@app.get("/api/extras")
async def extras(request: Request):
    authed(request)
    return {"alerts": edwin.db.kv_get("alerts", []), "place_reminders": edwin.db.kv_get("place_reminders", []),
            "lists": edwin.db.kv_get("lists", {}), "privacy": edwin.db.kv_get("privacy_mode", False),
            "standby": edwin.standby_on}


@app.post("/api/extras")
async def extras_set(request: Request):
    authed(request)
    b = await request.json()
    if "delete_alert" in b:
        edwin.alerts.remove(int(b["delete_alert"]))
    if "delete_place_reminder" in b:
        edwin.db.kv_set("place_reminders", [p for p in edwin.db.kv_get("place_reminders", []) if p["id"] != int(b["delete_place_reminder"])])
    if "privacy" in b:
        edwin.db.kv_set("privacy_mode", bool(b["privacy"]))
        edwin.hub.broadcast_nowait({"type": "status", "privacy": bool(b["privacy"])})
    if "lists" in b:
        edwin.db.kv_set("lists", b["lists"])
    if "standby" in b:
        if b["standby"]:
            edwin.set_standby(True)
        else:
            await edwin.voice.wake_from_standby(None, quiet=bool(b.get("quiet")))
    return {"ok": True}


@app.get("/api/usage")
async def usage(request: Request, days: int = 14):
    authed(request)
    rows = edwin.db.query("SELECT date(ts,'unixepoch','localtime') d, SUM(cost) c, SUM(input) i, SUM(output) o, "
                          "SUM(web_searches) w FROM usage WHERE ts>? GROUP BY d ORDER BY d", (time.time() - days * 86400,))
    return {"days": rows}


@app.get("/api/plugins")
async def plugins_list(request: Request):
    authed(request)
    from .updater import ROOT
    return {"plugins": edwin.plugins.list(), "dir": str(edwin.plugins.dir), "version": __version__,
            "git": (ROOT / ".git").exists(), "backups": sorted(p.name for p in (edwin.settings.data_path / "backups").glob("*.zip"))
            if (edwin.settings.data_path / "backups").exists() else [],
            "update_log": (edwin.settings.data_path / "update.log").read_text(errors="replace")[-4000:]
            if (edwin.settings.data_path / "update.log").exists() else ""}


@app.post("/api/plugins")
async def plugins_action(request: Request):
    authed(request)
    b = await request.json()
    if b.get("action") == "reload":
        edwin.plugins.load_all()
    elif b.get("action") == "toggle":
        edwin.plugins.set_enabled(b["id"], bool(b["enabled"]))
    elif b.get("action") == "remove":
        edwin.plugins.remove(b["id"])
    edwin.hub.broadcast_nowait({"type": "settings"})
    return {"ok": True, "plugins": edwin.plugins.list()}


@app.post("/api/plugins/upload")
async def plugins_upload(request: Request):
    authed(request)
    form = await request.form()
    names = []
    for _, f in form.multi_items():
        if hasattr(f, "filename") and f.filename and f.filename.endswith(".py"):
            code = edwin.plugins.clean((await f.read()).decode("utf-8"))
            try:
                compile(code, f.filename, "exec")
            except SyntaxError as ex:
                return {"ok": False, "error": f"{f.filename}: {ex}"}
            dest = edwin.plugins.dir / Path(f.filename).name
            edwin.plugins.save_code(dest, code)
            names.append(dest.name)
            from .updater import plugin_requirements
            reqs = plugin_requirements(dest)
            if reqs:
                import subprocess
                import sys
                await asyncio.to_thread(subprocess.run, [sys.executable, "-m", "pip", "install", "-q", *reqs])
    edwin.plugins.load_all()
    return {"ok": True, "installed": names, "plugins": edwin.plugins.list()}


@app.post("/api/shutdown")
async def shutdown(request: Request):
    """Exit so the tray watchdog (or service manager) starts a fresh Edwin — used after updates."""
    authed(request)
    asyncio.get_running_loop().call_later(1.0, lambda: os._exit(3))
    return {"ok": True}


@app.post("/api/update")
async def update_start(request: Request):
    """Start an update in the background. Accepts an uploaded .zip, a URL, or nothing (git / update_source)."""
    authed(request)
    import sys
    args = [sys.executable, "-m", "edwin", "update"]
    ctype = request.headers.get("content-type", "")
    if "multipart" in ctype:
        form = await request.form()
        f = form.get("file")
        if not f or not f.filename.endswith(".zip"):
            return {"ok": False, "error": "Choose the New-Edwin .zip file."}
        data = await f.read()
        problem = _update_zip_problem(data)
        if problem:
            return {"ok": False, "error": problem}
        dest = edwin.settings.data_path / "incoming-update.zip"
        dest.write_bytes(data)
        args += ["--zip", str(dest)]
    else:
        try:
            b = await request.json()
        except Exception:
            b = {}
        if b.get("url"):
            args += ["--url", b["url"]]
        elif b.get("latest"):
            args += ["--latest"]          # the "Update from git / GitHub" button: ignore a saved .zip link
        if b.get("rollback"):
            args = [sys.executable, "-m", "edwin", "update", "--rollback"]
    from .updater import start_background
    start_background(args, edwin.settings.data_path / "update.log", edwin.hub)
    return {"ok": True, "from": __version__, "message": "Update started — Edwin backs up, installs, then restarts."}


def _update_zip_problem(data: bytes) -> str:
    """Check an uploaded zip before starting, so a wrong file never starts (and fails) an update."""
    import io
    import zipfile
    try:
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile:
        return "That file isn't a working .zip."
    if any(n == "edwin/__init__.py" or n.endswith("/edwin/__init__.py") for n in names):
        return ""
    if len(names) <= 3 and any(n.lower().endswith("readme.md") for n in names):
        return ("That's GitHub's automatic “Source code (zip)” from the releases page — it only holds the README. "
                "From the same release, download The-EDWIN-Protocol-Update.zip and upload that instead.")
    return "That zip isn't an Edwin update (there's no edwin folder in it). Use The-EDWIN-Protocol-Update.zip."


@app.post("/api/update/cancel")
async def update_cancel(request: Request):
    """Stop a running update; if files were already changed, the backed-up version is put back."""
    authed(request)
    from .updater import cancel
    note = await asyncio.to_thread(cancel, edwin.settings.data_path / "update.log")
    return {"ok": True, "message": note}


@app.get("/api/update/status")
async def update_status(request: Request):
    authed(request)
    from .updater import status
    return {**status(edwin.settings.data_path / "update.log"), "version": __version__}


@app.get("/api/dashboard")
async def dashboard(request: Request):
    authed(request)
    return await edwin.dashboard.build()


# ── Phone calls (SignalWire / Twilio) ───────────────────────────────
def _phone_key_ok(key: str) -> None:
    import hmac as _hm
    if not _hm.compare_digest(key, edwin.phone.secret()):
        raise HTTPException(404)


async def _phone_form(request: Request) -> dict:
    form = dict(await request.form())
    sig = request.headers.get("x-twilio-signature", "")
    if sig and (edwin.settings.phone_provider or "signalwire") == "twilio":
        from .phone import twilio_signature_ok
        url = edwin.settings.public_base_url.rstrip("/") + request.url.path + (f"?{request.url.query}" if request.url.query else "")
        if not twilio_signature_ok(edwin.settings.phone_auth_token, url, {k: str(v) for k, v in form.items()}, sig):
            raise HTTPException(403, "bad signature")
    return form


@app.post("/api/phone/{key}/twiml")
async def phone_twiml(key: str, request: Request, c: str = ""):
    _phone_key_ok(key)
    await _phone_form(request)
    call = edwin.phone.calls.get(c)
    if not call:
        return Response('<?xml version="1.0"?><Response><Hangup/></Response>', media_type="application/xml")
    return Response(edwin.phone.twiml(call), media_type="application/xml")


@app.post("/api/phone/{key}/status")
async def phone_status(key: str, request: Request, c: str = ""):
    _phone_key_ok(key)
    form = await _phone_form(request)
    call = edwin.phone.calls.get(c)
    if call:
        edwin.phone.status(call, str(form.get("CallStatus", "")))
    return Response("", status_code=204)


@app.post("/api/phone/{key}/incoming")
async def phone_incoming(key: str, request: Request):
    """Set this as the 'A call comes in' webhook for Edwin's number."""
    _phone_key_ok(key)
    form = await _phone_form(request)
    if edwin.phone.is_blocked(str(form.get("From", ""))):
        edwin.db.log("phone_blocked", {"number": str(form.get("From", ""))})
        return Response(edwin.phone.REJECT, media_type="application/xml")
    call = edwin.phone.incoming(str(form.get("From", "")), str(form.get("CallSid", "")))
    return Response(edwin.phone.twiml(call), media_type="application/xml")


@app.post("/api/phone/{key}/sms")
async def phone_sms(key: str, request: Request):
    """Set this as the 'A message comes in' webhook for Edwin's number. Replies are sent separately (a full Edwin
    turn can take longer than the provider waits)."""
    _phone_key_ok(key)
    form = await _phone_form(request)
    n = int(form.get("NumMedia", 0) or 0)
    media = [(str(form.get(f"MediaUrl{i}", "")), str(form.get(f"MediaContentType{i}", ""))) for i in range(min(n, 5))]
    asyncio.create_task(edwin.sms.incoming(str(form.get("From", "")), str(form.get("Body", "")), media))
    return Response('<?xml version="1.0" encoding="UTF-8"?><Response></Response>', media_type="application/xml")


@app.websocket("/api/phone/stream")
async def phone_stream(websocket: WebSocket):
    await edwin.phone.serve_stream(websocket)


@app.api_route("/api/tunnel", methods=["GET", "POST"])
async def tunnel_api(request: Request):
    """Remote-access (Tailscale Funnel) status; POST checks now and switches Funnel on if it's off."""
    authed(request)
    if request.method == "POST":
        return await edwin.tunnel.check(repair=True)
    return edwin.tunnel.status()


@app.post("/api/update/check")
async def update_check_api(request: Request):
    """Is a newer version waiting? (also runs automatically once a week — Fridays by default)"""
    authed(request)
    return await edwin.scheduler.check_for_update(announce=False)


@app.get("/api/app_link")
async def app_link(request: Request):
    """The one-time sign-in link for using Edwin on a phone (shown as a QR code in Settings → General)."""
    authed(request)
    base = edwin.public_url()
    return {"url": f"{base}/?token={edwin.settings.auth_token}", "https": base.startswith("https://"),
            "public": bool(edwin.settings.public_base_url), "problem": edwin.phone_link_problem()}


@app.get("/api/node_link")
async def node_link(request: Request):
    """What another PC's Setup.exe asks for in node mode: this Edwin's address and access token
    (shown in Settings → Computers & VPN → Add a computer). Prefers https so the microphone works there too:
    the Public URL, else this PC's Tailscale name when Edwin is shared on the tailnet."""
    authed(request)
    base, problem, can_share = edwin.public_url(), "", False
    if not edwin.settings.public_base_url:
        ts = await edwin.tunnel.tailnet()
        if ts["serving"]:
            base = f"https://{ts['name']}"
        elif ts["running"] and ts["name"]:
            can_share = True
            problem = (f"Tailscale is on, but Edwin isn't shared on it yet, so the other PC would get plain http "
                       f"(no microphone there). Press “Share over Tailscale” to use https://{ts['name']}.")
        elif ts["installed"]:
            problem = "Tailscale isn't running or signed in on this computer. Open Tailscale, then reopen this page."
        elif edwin.settings.host in ("127.0.0.1", "localhost", "::1"):
            problem = ("Other computers can't reach this Edwin yet. Install Tailscale on both computers and sign in "
                       "with the same account, then reopen this page.")
    return {"server": base, "token": edwin.settings.auth_token, "https": base.startswith("https://"),
            "problem": problem, "can_share": can_share}


@app.post("/api/node_link/share")
async def node_link_share(request: Request):
    """Share Edwin with your own Tailscale devices (tailscale serve), for linking a laptop with https."""
    authed(request)
    return await edwin.tunnel.share_with_tailnet()


@app.get("/api/phone/contact.vcf")
async def phone_contact(request: Request):
    """Edwin as a phone contact: name, his number and his photo. Opening it on a phone offers 'Add contact'."""
    authed(request)
    from fastapi.responses import Response
    num = edwin.settings.phone_number or ""
    photo = base64.b64encode((WEB / "edwin-contact.jpg").read_bytes()).decode()
    lines = ["BEGIN:VCARD", "VERSION:3.0", "N:;Edwin;;;", "FN:Edwin", "ORG:Personal assistant",
             f"PHOTO;ENCODING=b;TYPE=JPEG:{photo}"]
    if num:
        lines.append(f"TEL;TYPE=CELL,VOICE:{num}")
    if edwin.settings.public_base_url:
        lines.append(f"URL:{edwin.public_url()}")
    lines.append("END:VCARD")
    # vCard lines are folded at 75 characters (continuation lines start with a space)
    out = []
    for ln in lines:
        while len(ln) > 75:
            out.append(ln[:75])
            ln = " " + ln[75:]
        out.append(ln)
    return Response("\r\n".join(out) + "\r\n", media_type="text/vcard",
                    headers={"Content-Disposition": 'attachment; filename="Edwin.vcf"'})


@app.get("/api/phone")
async def phone_info(request: Request):
    authed(request)
    p = edwin.phone
    return {"missing": p.configured(), "incoming_url": p.url("incoming") if edwin.settings.public_base_url else "",
            "sms_url": p.url("sms") if edwin.settings.public_base_url else "",
            "notes": p.notes(20), "texts": edwin.sms.recent(20), "blocked": edwin.settings.phone_blocked or [],
            "calls": [c.public() for c in sorted(p.calls.values(), key=lambda c: -c.started)][:20],
            "recent": edwin.db.query("SELECT ts, data FROM activity WHERE kind='phone_call' ORDER BY id DESC LIMIT 20")}


@app.post("/api/phone")
async def phone_action(request: Request):
    """{"action": "hangup", "id"} | {"action": "test"} (Edwin calls your phone)"""
    authed(request)
    b = await request.json()
    p = edwin.phone
    if b.get("action") == "hangup":
        c = p.calls.get(b.get("id", ""))
        if c:
            await p.finish(c, outcome="hung up from the HUD")
        return {"ok": True}
    act = b.get("action")
    c = p.calls.get(b.get("id", ""))
    try:
        if act == "pickup" and c:
            await p.pickup(c)
            return {"ok": True}
        if act == "say" and c and b.get("text"):
            asyncio.create_task(p.say_to(c, str(b["text"])[:300]))
            return {"ok": True}
        if act == "block":
            return {"ok": True, "number": await p.block(c, b.get("number", ""))}
        if act == "unblock":
            from .phone import normalize_number
            want = normalize_number(b.get("number", "")) or b.get("number", "")
            edwin.apply_settings({"phone_blocked": [x for x in edwin.settings.phone_blocked or []
                                                    if (normalize_number(x) or x) != want]})
            return {"ok": True}
        if act == "sms" and b.get("to") and b.get("text"):
            await edwin.sms.send(edwin.sms.resolve(b["to"]), b["text"], by="HUD")
            return {"ok": True}
    except Exception as ex:
        return {"ok": False, "error": str(ex)}
    if act == "test":
        try:
            await p.call_owner(f"Hello, {edwin.people.owner().honorific or edwin.settings.honorific}. This is "
                               f"{edwin.settings.assistant_name} testing the phone line. Say something and I'll "
                               "answer, or say goodbye to hang up.", reason="test call")
        except Exception as ex:
            return {"ok": False, "error": str(ex)}
        return {"ok": True}
    return {"ok": False, "error": "Unknown action."}


# ── memory manager ──────────────────────────────────────────────────
def _mem_owner(person: str):
    if person in ("shared", "household"):
        return None
    return _contact_owner(person)


@app.get("/api/memory")
async def memory_list(request: Request, person: str = "", q: str = ""):
    authed(request)
    pid = _mem_owner(person)
    return {"person_id": pid, "people": edwin.memories.owners(), "memories": edwin.memories.list(pid, q)}


@app.post("/api/memory")
async def memory_save(request: Request):
    """{person, content} adds; {id, content} edits; {action: "merge", person} tidies up now."""
    authed(request)
    b = await request.json()
    try:
        if b.get("action") == "merge":
            return {"ok": True, **(await edwin.memories.merge(_mem_owner(b.get("person", ""))))}
        if b.get("action") == "clear":
            return {"ok": True, "deleted": edwin.memories.clear(_mem_owner(b.get("person", "")))}
        if b.get("id"):
            edwin.memories.update(int(b["id"]), b.get("content", ""))
            return {"ok": True}
        return {"ok": True, "id": edwin.memories.add(_mem_owner(b.get("person", "")), b.get("content", ""))}
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}


@app.delete("/api/memory/{mid}")
async def memory_delete(mid: int, request: Request):
    authed(request)
    return {"ok": edwin.memories.delete(mid)}


# ── automations & morning brief ─────────────────────────────────────
# ── Missions board ──────────────────────────────────────────────────
@app.get("/api/missions")
async def missions_list(request: Request):
    authed(request)
    M = edwin.missions
    return {"missions": [M.public(m) for m in M.list(None, everyone=True, limit=30)],
            "agents": [edwin.settings.assistant_name] + [edwin.modes.label(m) for m in edwin.modes.all()]}


@app.post("/api/missions")
async def missions_create(request: Request):
    authed(request)
    b = await request.json()
    person = edwin.people.resolve_typed(b.get("person") or None)
    try:
        m = edwin.missions.create(person, b.get("goal", ""), b.get("title", ""), b.get("agent", ""),
                                  int(b.get("max_steps") or 12))
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True, "mission": edwin.missions.public(m)}


@app.post("/api/missions/{mid}")
async def missions_action(mid: int, request: Request):
    authed(request)
    b = await request.json()
    M = edwin.missions
    act = b.get("action")
    try:
        if act == "pause":
            m = M.pause(mid)
        elif act == "resume":
            m = M.resume(mid)
        elif act == "stop":
            m = M.stop(mid)
        elif act in ("steer", "answer"):
            m = M.steer(mid, b.get("note", ""), b.get("person") or edwin.people.owner().name)
        elif act == "delete":
            M.delete(mid)
            return {"ok": True}
        else:
            return {"ok": False, "error": "Unknown action."}
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True, "mission": M.public(m) if m else None}


# ── Forward to Edwin (intake) ──────────────────────────────────────
async def _intake_from_form(request: Request, source: str) -> dict:
    form = await request.form()
    texts = [str(form.get(k) or "") for k in ("text", "title", "url")]
    images = []
    for key in ("file", "files", "image", "images"):
        for f in form.getlist(key):
            if hasattr(f, "read") and (getattr(f, "content_type", "") or "").startswith("image/"):
                images.append((f.content_type, await f.read()))
    person = edwin.people.resolve_typed(form.get("person") or None)
    return await edwin.intake.process(person, "\n".join(t for t in texts if t.strip()), images, source=source)


@app.get("/api/intake")
async def intake_list(request: Request):
    authed(request)
    from .intake import _plus
    return {"items": edwin.intake.list(None, everyone=True, limit=15),
            "email": [_plus(a["email"]) for a in edwin.oauth.accounts("google") if a.get("email")],
            "auto_add": edwin.settings.intake_auto_add, "email_on": edwin.settings.intake_email,
            "google": bool(getattr(edwin, "google", None) and edwin.google.connected())}


@app.post("/api/intake")
async def intake_new(request: Request):
    authed(request)
    try:
        if "multipart" in request.headers.get("content-type", ""):
            rec = await _intake_from_form(request, "hud")
        else:
            b = await request.json()
            rec = await edwin.intake.process(edwin.people.resolve_typed(b.get("person") or None), b.get("text", ""),
                                             source="hud")
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": rec["status"] != "failed", "item": rec, "error": rec.get("error") or ""}


@app.post("/api/intake/share")
async def intake_share(request: Request):
    """Android share sheet → Edwin (Web Share Target in the HUD app's manifest)."""
    authed(request)
    try:
        await _intake_from_form(request, "share")
    except ValueError:
        pass
    return RedirectResponse("/?intake=1", status_code=303)


@app.post("/api/intake/{iid}")
async def intake_action(iid: int, request: Request):
    authed(request)
    b = await request.json()
    person = edwin.people.resolve_typed(b.get("person") or None)
    idx = b.get("index")
    try:
        if b.get("action") == "add":
            rec = await edwin.intake.apply(iid, None if idx is None else int(idx), person)
        elif b.get("action") == "dismiss":
            rec = edwin.intake.dismiss(iid, None if idx is None else int(idx))
        else:
            return {"ok": False, "error": "Unknown action."}
    except (ValueError, IndexError) as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True, "item": rec}


@app.get("/api/automations")
async def automations_list(request: Request):
    authed(request)
    names = {p["id"]: p["name"] for p in edwin.people.list()}
    rows = edwin.routines.list(everyone=True)
    for r in rows:
        r["person"] = names.get(r["person_id"], "Owner")
        r.pop("key", None)
        r.pop("state", None)
    return {"automations": rows, "google": bool(getattr(edwin, "google", None) and edwin.google.connected())}


@app.post("/api/automations")
async def automations_save(request: Request):
    """{id, enabled|name|action|deliver} edits; {id, action: "test"} runs it now; without id creates one."""
    authed(request)
    b = await request.json()
    try:
        if b.get("id") and b.get("run"):
            a = edwin.routines.get(int(b["id"]))
            if not a:
                return {"ok": False, "error": "No such automation."}
            out = await edwin.routines.fire(a, "A test run started from Settings.")
            return {"ok": True, "result": out}
        if b.get("id"):
            kw = {k: b[k] for k in ("name", "action", "deliver", "trigger") if k in b}
            if "enabled" in b:
                kw["enabled"] = 1 if b["enabled"] else 0
            return {"ok": bool(edwin.routines.update(int(b["id"]), **kw))}
        person = edwin.people.as_person(edwin.people.get(_contact_owner(b.get("person", ""))))
        return {"ok": True, "automation": edwin.routines.create(person, b.get("name", ""), b.get("trigger") or {},
                                                                b.get("action", ""), b.get("deliver", "notify"))}
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}


@app.delete("/api/automations/{aid}")
async def automations_delete(aid: int, request: Request):
    authed(request)
    return {"ok": edwin.routines.delete(aid)}


@app.api_route("/api/hook/{aid}/{key}", methods=["GET", "POST"])
async def automation_webhook(aid: int, key: str, request: Request):
    """Webhook automations: the private URL is the password (no token needed)."""
    body = (await request.body()).decode("utf-8", "replace")[:4000] if request.method == "POST" else \
        json.dumps(dict(request.query_params))
    if not await edwin.routines.on_webhook(aid, key, body):
        raise HTTPException(404, "Not found")
    return {"ok": True}


@app.get("/api/brief")
async def brief_get(request: Request, person: str = ""):
    authed(request)
    pid = _contact_owner(person)
    return {"brief": edwin.routines.brief_for(pid), "enabled": edwin.settings.morning_brief,
            "time": edwin.settings.brief_time}


@app.post("/api/brief")
async def brief_post(request: Request):
    """{action: refresh|dismiss, person}"""
    authed(request)
    b = await request.json()
    pid = _contact_owner(b.get("person", ""))
    if b.get("action") == "dismiss":
        edwin.routines.dismiss_brief(pid)
        return {"ok": True}
    person = edwin.people.as_person(edwin.people.get(pid))
    return {"ok": True, "brief": await edwin.routines.build_brief(person)}


# ── HUD widgets and modes ───────────────────────────────────────────
@app.get("/api/widgets")
async def widgets_catalog(request: Request):
    authed(request)
    return {"catalog": edwin.widgets.catalog()}


@app.post("/api/widgets/data")
async def widgets_data(request: Request):
    """{type, args, fresh} → {title, big, lines: [{t, v, s, st}], updated, error, setup}"""
    authed(request)
    b = await request.json()
    return await edwin.widgets.data(str(b.get("type", "")), b.get("args") or {}, bool(b.get("fresh")))


def _hud_person(name: str):
    row = edwin.people.get(name) if name else None
    return edwin.people.as_person(row) if row else edwin.people.owner()


@app.get("/api/modes")
async def modes_get(request: Request, person: str = ""):
    authed(request)
    from .access import AREAS
    p = _hud_person(person)
    M = edwin.modes
    rec = [{"name": n, "label": M.label(M.get(n) if n else None), "color": (M.get(n) or {}).get("color", "") if n else "",
            "core": (M.get(n) or {}).get("core", "") if n else "", "reactor": (M.get(n) or {}).get("reactor", "") if n else ""}
           for n in M.recent(p)]
    return {"modes": M.all(), "active": M.active_name(p), "person": p.name, "recent": rec,
            "assistant": edwin.settings.assistant_name, "callout": edwin.settings.agent_callout,
            "new_chat": edwin.settings.agent_new_chat, "tts_provider": edwin.settings.tts_provider,
            "areas": [{"id": k, "label": v["label"]} for k, v in AREAS.items()]}


@app.post("/api/modes")
async def modes_post(request: Request):
    """{modes: [...]} saves the list; {active: name, person} switches mode ('' = normal)."""
    authed(request)
    b = await request.json()
    try:
        if "callout" in b:
            edwin.apply_settings({"agent_callout": bool(b["callout"])})
        if "new_chat" in b:
            if b["new_chat"] not in ("new", "reuse", "off"):
                return {"ok": False, "error": "new_chat is new, reuse or off"}
            edwin.apply_settings({"agent_new_chat": b["new_chat"]})
        if "modes" in b:
            return {"ok": True, "modes": edwin.modes.save_all(b["modes"] or [])}
        if "active" not in b:
            return {"ok": True}
        m = edwin.modes.set_active(_hud_person(b.get("person", "")), b.get("active") or "")
        return {"ok": True, "active": m["name"] if m else ""}
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}


# ── HUD looks ───────────────────────────────────────────────────────
@app.get("/api/hud")
async def hud_get(request: Request, person: str = ""):
    authed(request)
    cfg, own = edwin.hud.get(person)
    return {"config": cfg, "person_config": own, "default": edwin.hud.get("")[0]}


@app.post("/api/hud")
async def hud_post(request: Request):
    """{scope: default|person, person, config} saves a look; add reset: true to go back to the default."""
    authed(request)
    b = await request.json()
    person = (b.get("person") or "").strip() if b.get("scope") == "person" else ""
    if b.get("scope") == "person" and not person:
        return {"ok": False, "error": "Pick who's using this HUD first (the profile menu)."}
    if b.get("reset"):
        edwin.hud.reset(person)
        return {"ok": True}
    if len(json.dumps(b.get("config") or {})) > 20000:
        return {"ok": False, "error": "That look is too big."}
    return {"ok": True, "config": edwin.hud.save(b.get("config") or {}, person)}


# ── security center ─────────────────────────────────────────────────
def _security_report() -> dict:
    from .security import report
    return report(edwin)


@app.get("/api/security")
async def security_get(request: Request):
    authed(request)
    return _security_report()


@app.post("/api/security")
async def security_post(request: Request):
    """{lockdown: bool} | {action: "encrypt"} (re-saves every secret encrypted)"""
    authed(request)
    b = await request.json()
    if "lockdown" in b:
        edwin.set_lockdown(bool(b["lockdown"]), by="HUD")
    if b.get("action") == "encrypt":
        from .config import reseal_all
        if not edwin.settings.encrypt_secrets:
            edwin.apply_settings({"encrypt_secrets": True})
        reseal_all(edwin.settings)
        edwin.db.reseal_kv()
        edwin.db.log("security", {"encrypted": True})
    if b.get("action") == "untrusted":
        edwin.apply_settings({"label_untrusted": True})
    return _security_report()


@app.get("/api/audit")
async def audit_log(request: Request, kind: str = "", q: str = "", limit: int = 200, days: float = 30):
    """Everything Edwin did: tools run, calls, texts, automations, logins, settings changes."""
    authed(request)
    sql, args = "SELECT id, ts, kind, data FROM activity WHERE ts > ?", [time.time() - days * 86400]
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    if q:
        sql += " AND data LIKE ?"
        args.append(f"%{q}%")
    rows = edwin.db.query(sql + " ORDER BY id DESC LIMIT ?", args + [min(int(limit), 1000)])
    kinds = [r["kind"] for r in edwin.db.query("SELECT DISTINCT kind FROM activity ORDER BY kind")]
    return {"entries": rows, "kinds": kinds,
            "total": edwin.db.one("SELECT COUNT(*) n FROM activity WHERE ts > ?", (time.time() - days * 86400,))["n"]}


# ── Local AI (Ollama) ───────────────────────────────────────────────
@app.get("/api/local/monitor")
async def local_monitor(request: Request):
    """Live view of the local AI: Ollama status, loaded models (GPU/CPU split), every request Edwin made, Edwin's
    local-AI log and Ollama's own server log (when it runs on this computer)."""
    authed(request)
    return await edwin.local.monitor()


@app.get("/api/local")
async def local_status(request: Request):
    authed(request)
    from .local_llm import RECOMMENDED, detect_hardware, recommend
    st = await edwin.local.status()
    host = edwin.local.base.split("//", 1)[-1].split(":")[0]
    same_machine = host in ("localhost", "127.0.0.1", "::1")
    hw = detect_hardware() if same_machine else None
    return {**st, "mode": edwin.local.mode, "same_machine": same_machine, "hardware": hw,
            "recommendation": recommend(hw["ram_gb"], hw["vram_gb"]) if hw else None,
            "catalog": RECOMMENDED, "pulling": getattr(edwin.local, "pulling", {})}


@app.post("/api/local")
async def local_action(request: Request):
    """{"action": "pull"|"delete"|"test", "model": "..."} — pull runs in the background with progress events."""
    authed(request)
    b = await request.json()
    model = (b.get("model") or "").strip()
    act = b.get("action")
    if not model:
        return {"ok": False, "error": "Choose a model."}
    if act == "pull":
        pulling = edwin.local.__dict__.setdefault("pulling", {})
        if model in pulling:
            return {"ok": True, "message": "Already downloading."}
        pulling[model] = {"status": "starting", "pct": 0}

        async def run():
            async def prog(ev):
                pct = round(100 * ev["completed"] / ev["total"]) if ev.get("total") and ev.get("completed") else pulling[model].get("pct", 0)
                pulling[model] = {"status": ev.get("status", ""), "pct": pct}
                edwin.hub.broadcast_nowait({"type": "local_pull", "model": model, **pulling[model]})
            try:
                await edwin.local.pull(model, prog)
                edwin.hub.broadcast_nowait({"type": "local_pull", "model": model, "status": "success", "pct": 100, "done": True})
            except Exception as ex:
                edwin.hub.broadcast_nowait({"type": "local_pull", "model": model, "status": str(ex), "error": True, "done": True})
            finally:
                pulling.pop(model, None)
        asyncio.create_task(run())
        return {"ok": True, "message": f"Downloading {model}…"}
    if act == "delete":
        try:
            await edwin.local.delete(model)
        except Exception as ex:
            return {"ok": False, "error": str(ex)}
        return {"ok": True}
    if act == "test":
        t0 = time.time()
        try:
            out = await edwin.local.chat(model, [{"role": "user", "content": "In one short sentence: what can a home assistant AI help with?"}],
                                         max_tokens=120)
        except Exception as ex:
            return {"ok": False, "error": str(ex)}
        secs = time.time() - t0
        tps = out["output_tokens"] / secs if secs else 0
        caps = await edwin.local.capabilities(model)
        return {"ok": True, "reply": out["content"].strip()[:300], "seconds": round(secs, 1),
                "tokens_per_sec": round(tps, 1), "capabilities": caps,
                "tools": "tools" in caps}
    return {"ok": False, "error": "Unknown action."}


# ── OAuth ───────────────────────────────────────────────────────────
@app.get("/api/oauth/{provider}/start")
async def oauth_start(provider: str, request: Request):
    authed(request)
    try:
        back = f"{request.url.scheme}://{request.url.netloc}"   # return to the address Edwin was opened on
        return RedirectResponse(edwin.oauth.authorize_url(provider, request.query_params.get("account", ""), back))
    except Exception as ex:
        return HTMLResponse(f"<h3>{ex}</h3>", status_code=400)


@app.get("/api/oauth/{provider}/redirects")
async def oauth_redirects(provider: str, request: Request):
    authed(request)
    from .oauth import PROVIDERS
    if provider not in PROVIDERS:
        raise HTTPException(404)
    return {"uris": edwin.oauth.redirect_uris(provider)}


@app.get("/api/oauth/{provider}/callback")
async def oauth_callback(provider: str, request: Request, code: str = "", state: str = "", realmId: str = "",
                         error: str = ""):
    if error:
        return HTMLResponse(f"<h3>Connection cancelled: {error}</h3><p><a href='/'>Back to Edwin</a></p>")
    try:
        acct = await edwin.oauth.exchange(provider, code, state, {"realm_id": realmId} if realmId else None)
    except Exception as ex:
        return HTMLResponse(f"<h3>Connection failed</h3><pre>{ex}</pre><p><a href='/'>Back to Edwin</a></p>", 400)
    edwin.hub.broadcast_nowait({"type": "settings"})
    import html as _h
    back = getattr(edwin.oauth, "last_back_to", "") or ""
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", back):
        back = ""
    what = (f"{_h.escape(acct['label'])} ({_h.escape(acct.get('email') or 'Google')})" if isinstance(acct, dict)
            else provider.title())
    return HTMLResponse(f"<body style='background:#02060c;color:#7fe9ff;font-family:sans-serif;padding:40px'>"
                        f"<h2>{what} connected.</h2><p>You can close this tab.</p>"
                        f"<script>setTimeout(()=>location={json.dumps(back + '/')},1500)</script></body>")


@app.post("/api/oauth/quickbooks/manual")
async def qb_manual(request: Request):
    authed(request)
    b = await request.json()
    edwin.oauth.save_manual("quickbooks", b["refresh_token"].strip(), {"realm_id": b["realm_id"].strip()})
    try:
        await edwin.oauth.access_token("quickbooks")
    except Exception as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True}


@app.post("/api/oauth/{provider}/disconnect")
async def oauth_disconnect(provider: str, request: Request):
    authed(request)
    try:
        b = await request.json()
    except Exception:
        b = {}
    edwin.oauth.disconnect(provider, b.get("account") or None)
    return {"ok": True}


@app.post("/api/oauth/{provider}/accounts")
async def oauth_accounts(provider: str, request: Request):
    """Rename an account or make it the default: {"action": "rename"|"default", "account": slug, "label": "AP"}."""
    authed(request)
    b = await request.json()
    try:
        if b.get("action") == "rename":
            edwin.oauth.rename(provider, b["account"], b["label"])
        elif b.get("action") == "default":
            edwin.oauth.set_default(provider, b["account"])
    except Exception as ex:
        return {"ok": False, "error": str(ex)}
    edwin.hub.broadcast_nowait({"type": "settings"})
    return {"ok": True, "accounts": edwin.oauth.accounts(provider)}


# ── WebSocket: the live channel ─────────────────────────────────────
@app.websocket("/ws")
async def ws(websocket: WebSocket):
    tok = websocket.query_params.get("token") or websocket.cookies.get("edwin_token")
    host = websocket.client.host if websocket.client else None
    if not (_token_ok(tok) or _trusted_local(host, websocket.headers)):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    e = edwin
    client = e.hub.add(kind=websocket.query_params.get("kind", "hud"))
    client.last_active = time.time()  # type: ignore[attr-defined]

    async def sender():
        while True:
            msg = await client.send_queue.get()
            await websocket.send_text(msg)

    send_task = asyncio.create_task(sender())
    tasks: set[asyncio.Task] = set()

    def spawn(coro):
        t = asyncio.create_task(coro)
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    if client.kind == "node":
        send_task.cancel()  # the node session runs its own sender
        await _node_session(websocket, client)
        return
    await websocket.send_text(json.dumps({"type": "welcome", "client_id": client.id, "version": __version__,
                                          "name": e.settings.assistant_name}))
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                m = json.loads(raw)
            except Exception:
                continue
            t = m.get("type")
            client.last_active = time.time()  # type: ignore[attr-defined]
            if t == "hello":
                client.session_id = m.get("session") or "main"
                _bind_agent_page(client.session_id)
                client.voice_out = bool(m.get("voice_out", True))
                client.speak_typed = bool(m.get("speak_typed", False))  # type: ignore[attr-defined]
                client.profile = m.get("profile") or ""  # type: ignore[attr-defined]
                client.computer = m.get("computer") or ""
                if m.get("greet"):
                    spawn(_greet(client))
            elif t == "chat":
                person = e.people.resolve_typed(getattr(client, "profile", "") or None)
                text = m["text"]
                if m.get("research"):
                    text = f"Engage the 'research' protocol on: {text}"
                spawn(e.voice.run_turn(client, text, person, images=m.get("images"),
                                       deep=bool(m.get("deep") or m.get("research")), focus=m.get("focus")))
            elif t == "audio":
                audio = pcm16_b64_to_float(m["pcm16"]) if m.get("pcm16") else decode_any(base64.b64decode(m["data"]))
                spawn(e.voice.handle_audio(client, audio, mode=m.get("mode", "wake"), text_hint=m.get("text_hint", "")))
            elif t == "text_voice":
                # Browser-recognised speech without audio (fallback)
                person = e.people.resolve_typed(getattr(client, "profile", "") or None)
                spawn(e.voice.handle_text(client, m["text"], person, mode=m.get("mode", "wake"), source="voice"))
            elif t == "meeting_end":
                person = e.people.resolve_typed(getattr(client, "profile", "") or None)
                spawn(e.voice.meeting_end(client, person))
            elif t == "retry":
                spawn(_retry(client))
            elif t == "stop":
                e.voice.stop_speaking(client.id)
                e.agent.cancel(client.session_id)
            elif t == "confirm":
                e.hub.resolve_confirm(m.get("id"), bool(m.get("approved")))
            elif t == "clap":
                if e.standby_on and e.settings.clap_wake:
                    spawn(e.voice.wake_from_standby(client))
            elif t == "speech_done":
                client.follow_up_until = time.time() + e.settings.follow_up_seconds  # type: ignore[attr-defined]
            elif t == "location":
                if m.get("device_key"):
                    spawn(e.presence.gps_update(m["device_key"], m.get("lat"), m.get("lon"), m.get("accuracy")))
            elif t == "vision_frame":
                data = m.get("data") or ""
                if 1000 < len(data) < 3_000_000:
                    client.vision = {"data": data, "source": m.get("source", "camera"), "ts": time.time()}
            elif t == "vision_stop":
                client.vision = None
            elif t == "session":
                client.session_id = m.get("session") or "main"
                _bind_agent_page(client.session_id)
                _resume_thread_agent(client)
            elif t == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("websocket")
    finally:
        e.hub.remove(client.id)
        e.voice.stop_speaking(client.id)
        send_task.cancel()


async def _node_session(websocket: WebSocket, client) -> None:
    """A remote Edwin node (desktop/laptop agent)."""
    e = edwin

    async def sender():
        while True:
            await websocket.send_text(await client.send_queue.get())
    st = asyncio.create_task(sender())

    def devices_msg():
        return json.dumps({"type": "node_devices", "devices": [
            {"name": d["name"], "lan_host": d["lan_host"], "ble_id": d["ble_id"], "ble_name": d["ble_name"]}
            for d in e.presence.devices()]})
    try:
        while True:
            m = json.loads(await websocket.receive_text())
            t = m.get("type")
            if t == "node_hello":
                if not await e.nodes.version_ok(m):
                    # every PC must run the same version: the node updates itself (or waits for this one)
                    await websocket.send_text(json.dumps({"type": "node_version", "ok": False, "main": __version__,
                                                          "node": m.get("version") or ""}))
                    await asyncio.sleep(1)
                    await websocket.close()
                    return
                e.nodes.register(client.id, m)
                await websocket.send_text(devices_msg())
            elif t == "node_result":
                e.nodes.resolve(m["id"], m.get("result") or {})
            elif t == "node_observe":
                await e.presence.observe(m)
                await websocket.send_text(devices_msg())
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("node websocket")
    finally:
        e.nodes.unregister(client.id)
        e.hub.remove(client.id)
        st.cancel()


async def _retry(client) -> None:
    """Regenerate the last answer: archive the last user turn and everything after it, then ask again."""
    e = edwin
    rows = e.sessions.load_with_ids(client.session_id)
    idx = None
    for i in range(len(rows) - 1, -1, -1):
        c = rows[i]["content"]
        if rows[i]["role"] == "user" and not (isinstance(c, list) and any(b.get("type") == "tool_result" for b in c)):
            idx = i
            break
    if idx is None:
        return
    c = rows[idx]["content"]
    text = c if isinstance(c, str) else "".join(b.get("text", "") for b in c if b.get("type") == "text")
    text = __import__("re").sub(r"^\[[^\]]{1,60}\]\s*", "", text)
    for r in rows[idx:]:
        e.db.execute("UPDATE messages SET archived=1 WHERE id=?", (r["id"],))
    person = e.people.resolve_typed(rows[idx].get("speaker") or getattr(client, "profile", "") or None)
    await e.voice.run_turn(client, text, person, source="text")


async def _greet(client) -> None:
    """Greeting when the HUD opens — once per few hours, J.A.R.V.I.S.-style."""
    e = edwin
    last = e.db.kv_get("last_hud_greeting", 0)
    if e.standby_on:
        return
    if time.time() - last < 3 * 3600 or not e.settings.anthropic_api_key:
        return
    e.db.kv_set("last_hud_greeting", time.time())
    from .prompts import greeting_for
    from .voice.tts import say
    owner = e.people.owner()
    h = owner.honorific or e.settings.honorific
    await say(e, client.id, f"{greeting_for(e.now().hour)}, {h}. All systems online.")
