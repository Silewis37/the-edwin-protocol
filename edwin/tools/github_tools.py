"""GitHub: your repositories, issues, pull requests, commits, files, releases, Actions runs and notifications.

Works with classic tokens (scope "repo", plus "notifications" for the inbox) and fine-grained tokens (pick the
repositories, then read access to Contents, Issues, Pull requests, Metadata and Actions). Fine-grained tokens can't
read notifications — GitHub doesn't allow it — so Edwin says so and suggests a classic token if you want them.
"""
from __future__ import annotations

import base64
from typing import TYPE_CHECKING

from .base import Tool, ToolResult, schema

if TYPE_CHECKING:
    from ..app import Edwin

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


class GitHub:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin

    @property
    def token(self) -> str:
        return (self.edwin.settings.github_token or "").strip()

    def kind(self) -> str:
        t = self.token
        return "fine-grained" if t.startswith("github_pat_") else "classic" if t.startswith(("ghp_", "gho_")) else "token"

    async def get(self, path: str, **params):
        if not self.token:
            raise GitHubError("No GitHub token saved. Add one in Settings → Integrations → GitHub.")
        r = await self.edwin.http.get(API + path, params=params or None, timeout=20, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "the-edwin-protocol"})
        if r.status_code >= 400:
            try:
                msg = r.json().get("message", "")
            except ValueError:
                msg = r.text[:200]
            if r.status_code == 401:
                raise GitHubError("GitHub rejected the token (401 Bad credentials): it's wrong, expired or revoked. "
                                  "Make a new one at github.com/settings/tokens and paste it in Settings → "
                                  "Integrations → GitHub.")
            if r.status_code == 403 and "personal access token" in msg.lower():
                raise GitHubError(f"GitHub says: {msg}. Fine-grained tokens need the right permissions (Contents, "
                                  "Issues, Pull requests, Metadata, Actions: read) and can't read notifications at "
                                  "all — use a classic token with the 'repo' and 'notifications' scopes for those.")
            if r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0":
                raise GitHubError("GitHub's rate limit is used up for now; try again in a few minutes.")
            if r.status_code == 404:
                raise GitHubError(f"Not found ({path}). Check the owner/repo name — and for a fine-grained token, "
                                  "that this repository is one the token can access.")
            raise GitHubError(f"GitHub error {r.status_code}: {msg}")
        return r.json()

    async def me(self) -> dict:
        return await self.get("/user")

    async def repos(self, limit: int = 100) -> list[dict]:
        out, page = [], 1
        while len(out) < limit and page <= 5:
            batch = await self.get("/user/repos", per_page=100, page=page, sort="updated",
                                   affiliation="owner,collaborator,organization_member")
            out += batch
            if len(batch) < 100:
                break
            page += 1
        return out[:limit]

    async def check(self) -> dict:
        """For the Test button: who the token belongs to and how many repositories it can see."""
        try:
            u = await self.me()
            rs = await self.repos(300)
        except GitHubError as ex:
            return {"ok": False, "message": str(ex)}
        priv = sum(1 for r in rs if r.get("private"))
        msg = (f"Connected as {u.get('login')} with a {self.kind()} token. It can see {len(rs)} repositories "
               f"({priv} private).")
        if not rs:
            msg += (" None visible: for a fine-grained token, choose 'All repositories' or pick them under "
                    "'Repository access'; for a classic token, tick the 'repo' scope.")
        return {"ok": True, "message": msg, "login": u.get("login"), "repos": [r["full_name"] for r in rs[:20]]}


def _repo_of(gh_repos: list[dict], q: str) -> str:
    q = (q or "").strip().strip("/")
    if "/" in q:
        return q
    hit = next((r["full_name"] for r in gh_repos if r["name"].lower() == q.lower()), None)
    return hit or q


def tools(edwin) -> list[Tool]:
    G = GitHub(edwin)
    edwin.github = G

    async def run(fn):
        try:
            return await fn()
        except GitHubError as ex:
            return ToolResult(str(ex), is_error=True)

    async def gh(a, ctx):
        what = (a.get("what") or "repos").lower()
        q = a.get("query") or a.get("repo") or ""

        async def go():
            if what == "repos":
                rs = await G.repos()
                if q:
                    rs = [r for r in rs if q.lower() in r["full_name"].lower()]
                if not rs:
                    return ("No repositories visible to this token. Fine-grained token: set Repository access to "
                            "All repositories (or pick some). Classic token: give it the 'repo' scope.")
                return f"{len(rs)} repositories (most recently updated first):\n" + "\n".join(
                    f"- {r['full_name']}{' (private)' if r['private'] else ''}{' · ' + r['language'] if r.get('language') else ''}"
                    f" · updated {r['pushed_at'][:10] if r.get('pushed_at') else '?'}"
                    f"{' — ' + r['description'][:80] if r.get('description') else ''}" for r in rs[:40])
            if what == "notifications":
                if G.kind() == "fine-grained":
                    return ToolResult("GitHub doesn't let fine-grained tokens read notifications. Use a classic token "
                                      "with the 'notifications' scope, or ask for issues / pull requests instead.",
                                      is_error=True)
                ns = await G.get("/notifications", per_page=30)
                return "\n".join(f"- [{n['repository']['full_name']}] {n['subject']['type']}: {n['subject']['title']}"
                                 for n in ns) or "No unread notifications."
            if what in ("issues", "pulls"):
                repo = _repo_of(await G.repos(), q) if q and " " not in q and ":" not in q else ""
                if repo and "/" in repo:
                    items = await G.get(f"/repos/{repo}/{'pulls' if what == 'pulls' else 'issues'}", state="open",
                                        per_page=20)
                    if what == "issues":
                        items = [i for i in items if "pull_request" not in i]
                    return f"Open {what} in {repo}:\n" + ("\n".join(f"- #{i['number']} {i['title']} ({i['user']['login']})"
                                                                   for i in items) or "None.")
                me = (await G.me())["login"]
                sq = q or (f"is:open involves:{me}" + (" is:pr" if what == "pulls" else " is:issue"))
                if what == "pulls" and "is:pr" not in sq:
                    sq += " is:pr"
                res = await G.get("/search/issues", q=sq, per_page=20)
                return "\n".join(f"- {i['title']} ({i['html_url']})" for i in res.get("items", [])) or "None."
            repo = _repo_of(await G.repos(), q)
            if "/" not in repo:
                return ToolResult("Which repository? Use owner/name (or just the name of one of yours).", is_error=True)
            if what == "repo":
                j = await G.get(f"/repos/{repo}")
                return (f"{j['full_name']}{' (private)' if j['private'] else ''}: {j.get('description') or ''}\n"
                        f"★{j['stargazers_count']} · {j['open_issues_count']} open issues/PRs · default branch "
                        f"{j['default_branch']} · last push {j.get('pushed_at', '')[:10]} · {j['html_url']}")
            if what == "commits":
                cs = await G.get(f"/repos/{repo}/commits", per_page=10)
                return "\n".join(f"- {c['sha'][:7]} {c['commit']['message'].splitlines()[0][:90]} "
                                 f"({c['commit']['author']['name']}, {c['commit']['author']['date'][:10]})" for c in cs)
            if what == "readme":
                j = await G.get(f"/repos/{repo}/readme")
                return base64.b64decode(j["content"]).decode("utf-8", "replace")[:6000]
            if what == "file":
                path = (a.get("path") or "").strip("/")
                j = await G.get(f"/repos/{repo}/contents/{path}")
                if isinstance(j, list):
                    return f"{repo}/{path or ''}:\n" + "\n".join(f"- {x['name']}{'/' if x['type'] == 'dir' else ''}" for x in j)
                return base64.b64decode(j.get("content", "")).decode("utf-8", "replace")[:12000]
            if what == "releases":
                rs = await G.get(f"/repos/{repo}/releases", per_page=5)
                return "\n".join(f"- {r['name'] or r['tag_name']} ({r['published_at'][:10] if r.get('published_at') else 'draft'})"
                                 f" · {len(r.get('assets', []))} files · {r['html_url']}" for r in rs) or "No releases yet."
            if what == "actions":
                j = await G.get(f"/repos/{repo}/actions/runs", per_page=8)
                return "\n".join(f"- {r['name']}: {r['conclusion'] or r['status']} · {r['head_branch']} · "
                                 f"{r['created_at'][:16].replace('T', ' ')}" for r in j.get("workflow_runs", [])) \
                    or "No workflow runs."
            return ToolResult("what = repos | repo | issues | pulls | commits | readme | file | releases | actions | "
                              "notifications", is_error=True)
        return await run(go)

    return [
        Tool("github", "GitHub. what = repos (list your repositories; query filters) | repo | issues | pulls | commits | "
             "readme | file (path) | releases | actions (workflow runs) | notifications. query = owner/repo (or just "
             "a repo name of yours) or a GitHub search for issues/pulls.",
             schema({"what": {"type": "string", "enum": ["repos", "repo", "issues", "pulls", "commits", "readme",
                                                          "file", "releases", "actions", "notifications"]},
                     "query": {"type": "string"}, "path": {"type": "string"}}, ["what"]), gh, group="github"),
    ]
