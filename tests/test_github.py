"""GitHub integration (repos, issues, files, actions, clear errors for bad/fine-grained tokens, the Test button) and
the 'switched agent' note so a reply after Forge → Edwin doesn't keep talking as Forge."""
import asyncio
import base64
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update({"EDWIN_DATA_DIR": tempfile.mkdtemp(), "EDWIN_STT_PROVIDER": "browser", "EDWIN_TTS_PROVIDER": "none"})

import httpx  # noqa: E402

from edwin.app import Edwin  # noqa: E402
from edwin.tools.base import ToolContext  # noqa: E402

REPOS = [{"name": "the-edwin-protocol", "full_name": "Silewis37/the-edwin-protocol", "private": True, "language": "Python",
          "pushed_at": "2026-11-09T01:00:00Z", "description": "Edwin"},
         {"name": "skyblock-notes", "full_name": "Silewis37/skyblock-notes", "private": False, "language": None,
          "pushed_at": "2026-10-01T00:00:00Z", "description": ""}]


async def main():
    e = Edwin()
    e.people.upsert("Sam", "owner")
    owner = e.people.owner()
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        tok = req.headers.get("authorization", "")
        if tok != "Bearer ghp_good" and tok != "Bearer github_pat_fine":
            return httpx.Response(401, json={"message": "Bad credentials"})
        p = req.url.path
        if p == "/user":
            return httpx.Response(200, json={"login": "Silewis37"})
        if p == "/user/repos":
            assert "organization_member" in req.url.params["affiliation"]
            return httpx.Response(200, json=REPOS)
        if p == "/notifications":
            return httpx.Response(200, json=[{"repository": {"full_name": "a/b"}, "subject": {"type": "Issue", "title": "Hi"}}])
        if p == "/repos/Silewis37/the-edwin-protocol/issues":
            return httpx.Response(200, json=[{"number": 7, "title": "Echo on calls", "user": {"login": "x"}},
                                             {"number": 8, "title": "PR", "user": {"login": "x"}, "pull_request": {}}])
        if p == "/repos/Silewis37/the-edwin-protocol/actions/runs":
            return httpx.Response(200, json={"workflow_runs": [{"name": "Build apps", "conclusion": "success", "status": "completed",
                                                                "head_branch": "main", "created_at": "2026-11-09T02:00:00Z"}]})
        if p == "/repos/Silewis37/the-edwin-protocol/contents/edwin/__init__.py":
            return httpx.Response(200, json={"content": base64.b64encode(b'__version__ = "1.19.0"').decode()})
        if p == "/repos/Silewis37/nope":
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(404, json={"message": "Not Found"})
    await e.http.aclose()
    e.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    e.settings.integrations = {**(e.settings.integrations or {}), "github": True}
    e.settings.github_token = "  ghp_good \n"            # pasted with spaces: trimmed
    T = e.tools.tools["github"]
    ctx = ToolContext(edwin=e, session_id="m", person=owner)
    out = await T.handler({"what": "repos"}, ctx)
    assert "2 repositories" in out and "Silewis37/the-edwin-protocol (private)" in out, out
    out = await T.handler({"what": "issues", "query": "the-edwin-protocol"}, ctx)
    assert "#7 Echo on calls" in out and "PR" not in out.split("\n", 1)[1]
    out = await T.handler({"what": "actions", "query": "the-edwin-protocol"}, ctx)
    assert "Build apps: success" in out
    out = await T.handler({"what": "file", "query": "the-edwin-protocol", "path": "edwin/__init__.py"}, ctx)
    assert "1.19.0" in out
    assert "Not found" in (await T.handler({"what": "repo", "query": "Silewis37/nope"}, ctx)).content
    assert "Hi" in await T.handler({"what": "notifications"}, ctx)
    assert seen[-1].headers["x-github-api-version"]
    # fine-grained tokens: no notifications, explained
    e.settings.github_token = "github_pat_fine"
    r = await T.handler({"what": "notifications"}, ctx)
    assert r.is_error and "classic token" in r.content
    # bad token: a clear message instead of a crash
    e.settings.github_token = "ghp_bad"
    r = await T.handler({"what": "repos"}, ctx)
    assert r.is_error and "401" in r.content
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as c:
        r = (await c.post("/api/integrations/github/test")).json()
        assert not r["ok"] and "Bad credentials" in r["message"]
        e.settings.github_token = "github_pat_fine"
        r = (await c.post("/api/integrations/github/test")).json()
        assert r["ok"] and "Silewis37" in r["message"] and "fine-grained" in r["message"] and "2 repositories" in r["message"]
    d = await e.widgets.data("github", {"what": "repos"})
    assert any("the-edwin-protocol" in ln["t"] for ln in d["lines"]), d

    # after Forge → Edwin, the next message says who's answering now (local models follow the history otherwise)
    e.modes.set_active(owner, "Coding")
    got = []

    def route(text, deep=False, images=None, focus=None):
        return "local"

    async def local_turn(sid, history, *a, **k):
        got.append(json.dumps(history[-1]["content"]))
        return "ok"
    e.local.route, e.agent._local_turn = route, local_turn
    e.settings.anthropic_api_key = "sk-test"
    await e.agent.respond("t1", "write a test", owner)
    assert "Switched" not in got[-1]
    e.modes.set_active(owner, "")
    await e.agent.respond("t1", "and now?", owner)
    assert "you are now Edwin, not Forge" in got[-1], got[-1]
    await e.agent.respond("t1", "thanks", owner)
    assert "Switched" not in got[-1]
    print("github + agent switch OK")
    await e.http.aclose()


asyncio.run(main())
