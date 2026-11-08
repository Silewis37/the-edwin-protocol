"""Contacts per person + password vault: encryption, per-person privacy, verification (Windows Hello / face / PIN)
per computer, typing into the right window only, and the model never seeing a password."""
import asyncio
import base64
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402

FACES = os.environ.get("EDWIN_TEST_FACES", "")     # dir with face models + astro.jpg / messi.jpg (optional)


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    e.people.upsert("Jess", "member")
    owner, jess = e.people.owner(), e.people.as_person(e.people.get("Jess"))
    guest = e.people.as_person(None)
    V = e.vault
    ctx = lambda p, cid=None: ToolContext(edwin=e, session_id="s", person=p, client_id=cid)  # noqa: E731
    T = lambda n: e.tools.tools[n].handler  # noqa: E731

    # ── contacts: personal lists; guests get none ──
    await T("contact_add")({"name": "Mike Torres", "phones": ["919-555-0102"]}, ctx(owner))
    await T("contact_add")({"name": "Mom", "relation": "mom", "phones": ["919 555 0110"]}, ctx(jess))
    assert "Mike" in await T("contacts_search")({}, ctx(owner)) and "Mom" not in await T("contacts_search")({}, ctx(owner))
    assert "Mom" in await T("contacts_search")({"query": "mom"}, ctx(jess)) and "Mike" not in await T("contacts_search")({}, ctx(jess))
    assert "don't recognise" in await T("contacts_search")({}, ctx(guest))

    # ── vault: encrypted at rest, bound to its person ──
    e.settings.vault_methods = {}
    sid = V.save(owner.id, "Netflix", "sam@example.com", "Hunter2-Netflix!", "https://www.netflix.com/login")
    raw = e.db.one("SELECT secret FROM vault WHERE id=?", (sid,))["secret"]
    assert b"Hunter2" not in raw and (e.settings.data_path / "vault.key").exists()
    try:
        V._dec(raw, V._aad(jess.id))
        raise AssertionError("entry decrypted under another person")
    except Exception as ex:
        assert "AssertionError" not in type(ex).__name__
    n = V.import_csv(owner.id, "name,url,username,password,note\nBank,https://bank.example,sam,B@nk-pass-99,\n")
    assert n == 1 and len(V.list(owner.id)) == 2
    g = V.generate(24)
    assert len(g) == 24 and any(c.isdigit() for c in g) and any(not c.isalnum() for c in g)

    from edwin import server
    server.edwin = e
    cl = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                           base_url="http://127.0.0.1:8750")
    # locked: entries hidden; first-time setup allowed; then changing protection needs verification
    d = (await cl.get("/api/vault?person=Sam")).json()
    assert not d["unlocked"] and d["entries"] == [] and d["count"] == 2 and d["setup_open"]
    assert (await cl.post("/api/vault/setup", json={"person": "Sam", "pin": "2468"})).json()["ok"]
    assert (await cl.post("/api/vault/setup", json={"person": "Sam", "pin": "1111"})).status_code == 403
    assert (await cl.post("/api/vault/reveal", json={"person": "Sam", "id": sid})).status_code == 403
    assert not (await cl.post("/api/vault/unlock", json={"person": "Sam", "pin": "0000"})).json()["ok"]
    assert (await cl.post("/api/vault/unlock", json={"person": "Sam", "pin": "2468"})).json()["ok"]
    d = (await cl.get("/api/vault?person=Sam")).json()
    assert d["unlocked"] and {x["site"] for x in d["entries"]} == {"Netflix", "Bank"} and "password" not in d["entries"][0]
    assert (await cl.post("/api/vault/reveal", json={"person": "Sam", "id": sid})).json()["password"] == "Hunter2-Netflix!"
    # Jess's vault stays locked even though Sam's is open; Windows Hello can't open Jess's
    V.save(jess.id, "Instagram", "jess", "J-insta-secret")
    assert not (await cl.get("/api/vault?person=Jess")).json()["unlocked"]
    assert "owner" in (await cl.post("/api/vault/unlock", json={"person": "Jess", "hello": "x"})).json()["error"]
    V.lock()

    # ── fill: per-computer method; Windows Hello on the laptop, then type into the right window only ──
    calls = []
    window = {"title": "Netflix - Google Chrome"}

    async def command(node, action, args, timeout=90):
        calls.append((node, action, args))
        if action == "auth.hello":
            return {"ok": True, "result": "Verified"}
        if action == "auth.type":
            exp = args.get("expect_any") or []
            if exp and not any(w in window["title"].lower() for w in exp):
                return {"ok": False, "wrong_window": True, "title": window["title"],
                        "error": f"The window in front is “{window['title']}”, not {args['site']}."}
            return {"ok": True, "title": window["title"]}
        return {"ok": False}
    e.nodes.command = command
    e.nodes.find = lambda n: n
    e.db.kv_set("auth_caps", {"Laptop": {"hello": True, "can_type": True}, "Desktop": {"hello": False, "can_type": True}})
    assert V.method_for("Laptop", owner.id) == "hello" and V.method_for("Desktop", owner.id) == "pin"
    assert V.method_for("Laptop", jess.id) == "pin"          # Hello is only for the owner's own vault
    out = await T("password_fill")({"site": "netflix", "computer": "Laptop"}, ctx(owner))
    assert "Filled the Netflix login" in out and "Hunter2" not in out, out
    typed = [c for c in calls if c[1] == "auth.type"][-1][2]
    assert typed["parts"] == [{"text": "sam@example.com"}, {"key": "tab"}, {"text": "Hunter2-Netflix!"}, {"key": "enter"}]
    assert "netflix" in typed["expect_any"]
    assert any(c[1] == "auth.hello" and c[0] == "Laptop" for c in calls)
    # wrong window → nothing typed (the vault is still unlocked from the Hello check)
    window["title"] = "Discord"
    out = await T("password_fill")({"site": "netflix", "computer": "Laptop"}, ctx(owner))
    assert "didn't type anything" in str(getattr(out, "content", out)), out
    window["title"] = "Netflix - Google Chrome"
    V.lock()

    # ── desktop: no Hello → the HUD asks (PIN here; face below) ──
    e.settings.vault_methods = {"Desktop": "pin"}

    async def emit(ev, session_id=None, client_id=None):
        if ev.get("type") == "vault_verify":
            assert ev["method"] == "pin" and ev["person"] == "Sam"
            asyncio.get_running_loop().call_later(0.05, V.answer, ev["id"], {"pin": "2468"})
    e.hub.emit = emit
    window["title"] = "Sign in · Bank Example - Microsoft Edge"
    out = await T("password_fill")({"site": "bank", "computer": "Desktop", "submit": False}, ctx(owner))
    out = getattr(out, "content", out)
    assert "Filled the Bank login" in out and "B@nk" not in out, out
    V.lock()

    # a guest can't touch any vault
    assert "don't recognise" in await T("password_fill")({"site": "netflix"}, ctx(guest))
    # password_new: the model gets no password back
    e.settings.vault_methods = {"Desktop": "pin"}
    out = await T("password_new")({"site": "Hulu", "username": "sam", "computer": "Desktop"}, ctx(owner))
    hulu = V.find(owner.id, "Hulu")[0]
    assert "Saved a new 20-character password" in out and V.reveal(owner.id, hulu["id"])["password"] not in out

    # ── face check with the real models (when available) ──
    if FACES and Path(FACES, "astro.jpg").exists():
        import cv2
        for f in ("face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec.onnx"):
            shutil.copy(Path(FACES) / f, e.faceid.dir / f)
        a = cv2.imread(str(Path(FACES, "astro.jpg")))
        m = cv2.resize(cv2.imread(str(Path(FACES, "messi.jpg"))), None, fx=3, fy=3)
        j = lambda img: "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", img)[1]).decode()  # noqa: E731
        v = lambda img, k: cv2.convertScaleAbs(cv2.warpAffine(img, cv2.getRotationMatrix2D((256, 256), 3 * k, 1 + .03 * k), (512, 512)), alpha=1 + .05 * k, beta=5 * k)  # noqa: E731
        V.unlock(jess.id, "test")
        r = (await cl.post("/api/vault/setup", json={"person": "Jess", "images": [j(a), j(v(a, 2))]})).json()
        assert r["ok"] and r["faces"]["added"] == 2, r
        V.lock()
        bad = (await cl.post("/api/vault/unlock", json={"person": "Jess", "frames": [j(m), j(cv2.convertScaleAbs(m, alpha=1.1))]})).json()
        assert not bad["ok"] and bad["score"] < 0.3, bad
        frozen = (await cl.post("/api/vault/unlock", json={"person": "Jess", "frames": [j(a)] * 3})).json()
        assert not frozen["ok"] and "still picture" in frozen["error"]
        good = (await cl.post("/api/vault/unlock", json={"person": "Jess", "frames": [j(v(a, 1)), j(v(a, -1)), j(v(a, 3))]})).json()
        assert good["ok"] and good["score"] > 0.8, good
        print("face check: real models ok")
    await cl.aclose()
    print("vault: all checks passed")

asyncio.run(main())
