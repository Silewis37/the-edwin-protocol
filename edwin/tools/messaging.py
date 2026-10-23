"""Outbound messages (Telegram, Discord, Slack, ntfy, email) plus Todoist and GitHub."""
from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

from .base import Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    s = lambda: edwin.settings  # noqa: E731

    async def telegram(a, ctx):
        chats = [c.strip() for c in s().telegram_allowed_chats.split(",") if c.strip()]
        if not chats:
            return ToolResult("No allowed Telegram chats configured.", is_error=True)
        target = a.get("chat_id") or chats[0]
        if target not in chats:
            return ToolResult("Edwin only messages allowed chats.", is_error=True)
        r = await edwin.http.post(f"https://api.telegram.org/bot{s().telegram_bot_token}/sendMessage",
                                  json={"chat_id": target, "text": a["text"]})
        return "Sent on Telegram." if r.status_code == 200 else ToolResult(f"Telegram error: {r.text[:200]}", is_error=True)

    async def discord(a, ctx):
        r = await edwin.http.post(s().discord_webhook_url, json={"content": a["text"][:1900],
                                                                 "username": s().assistant_name})
        return "Posted to Discord." if r.status_code < 300 else ToolResult(f"Discord error {r.status_code}", is_error=True)

    async def discord_bot_send(a, ctx):
        ok = await edwin.discord.send(a["channel_id"], a["text"])
        return "Sent on Discord." if ok else ToolResult("The Discord bot isn't connected.", is_error=True)

    async def slack(a, ctx):
        r = await edwin.http.post(s().slack_webhook_url, json={"text": a["text"]})
        return "Posted to Slack." if r.status_code < 300 else ToolResult(f"Slack error {r.status_code}", is_error=True)

    async def email(a, ctx):
        msg = EmailMessage()
        msg["From"] = s().smtp_from or s().smtp_user
        msg["To"] = a["to"]
        msg["Subject"] = a["subject"]
        msg.set_content(a["body"])

        def send():
            with smtplib.SMTP(s().smtp_host, int(s().smtp_port), timeout=30) as srv:
                srv.starttls()
                srv.login(s().smtp_user, s().smtp_password)
                srv.send_message(msg)
        await asyncio.to_thread(send)
        return f"Email sent to {a['to']}."

    # ── Todoist ─────────────────────────────────────────────────────
    TD = "https://api.todoist.com/rest/v2"

    def td_h():
        return {"Authorization": f"Bearer {s().todoist_token}"}

    async def todo_list(a, ctx):
        params = {"filter": a.get("filter", "today | overdue")}
        r = await edwin.http.get(f"{TD}/tasks", headers=td_h(), params=params)
        r.raise_for_status()
        t = r.json()
        return "\n".join(f"[{x['id']}] {x['content']}" + (f" (due {x['due']['string']})" if x.get("due") else "")
                         + (" !" * (5 - x.get("priority", 1)) if x.get("priority", 1) > 1 else "") for x in t) or "No tasks."

    async def todo_add(a, ctx):
        body = {"content": a["content"]}
        if a.get("due"):
            body["due_string"] = a["due"]
        if a.get("priority"):
            body["priority"] = int(a["priority"])
        r = await edwin.http.post(f"{TD}/tasks", headers=td_h(), json=body)
        r.raise_for_status()
        return f"Added: {r.json()['content']}"

    async def todo_done(a, ctx):
        r = await edwin.http.post(f"{TD}/tasks/{a['id']}/close", headers=td_h())
        return "Completed." if r.status_code < 300 else ToolResult(f"Todoist error {r.status_code}", is_error=True)

    # ── GitHub ──────────────────────────────────────────────────────
    async def gh(a, ctx):
        h = {"Authorization": f"Bearer {s().github_token}", "Accept": "application/vnd.github+json"}
        what = a["what"]
        if what == "notifications":
            r = await edwin.http.get("https://api.github.com/notifications", headers=h)
            return "\n".join(f"- [{n['repository']['full_name']}] {n['subject']['type']}: {n['subject']['title']}"
                             for n in r.json()[:30]) or "No notifications."
        if what in ("issues", "pulls"):
            q = a.get("query") or ("is:open assignee:@me" if what == "issues" else "is:open is:pr review-requested:@me")
            if what == "pulls" and "is:pr" not in q:
                q += " is:pr"
            r = await edwin.http.get("https://api.github.com/search/issues", headers=h, params={"q": q, "per_page": 20})
            return "\n".join(f"- {i['title']} ({i['html_url']})" for i in r.json().get("items", [])) or "None."
        if what == "repo":
            r = await edwin.http.get(f"https://api.github.com/repos/{a['query']}", headers=h)
            j = r.json()
            return f"{j.get('full_name')}: ★{j.get('stargazers_count')} · {j.get('open_issues_count')} open issues · {j.get('description')}"
        return ToolResult("what = notifications | issues | pulls | repo", is_error=True)

    preview = lambda a: f"{a.get('to', '')}\n{a.get('subject', '')}\n\n{a.get('text', a.get('body', ''))}"  # noqa
    return [
        Tool("telegram_send", "Send a Telegram message to the owner (or an allowed chat).",
             schema({"text": {"type": "string"}, "chat_id": {"type": "string"}}, ["text"]), telegram, group="telegram"),
        Tool("discord_post", "Post a message to the configured Discord channel.", schema({"text": {"type": "string"}}, ["text"]),
             discord, confirm="ask", confirm_text=preview, group="discord"),
        Tool("discord_bot_send", "Send a message as the Edwin Discord bot to a channel ID (asks first).",
             schema({"channel_id": {"type": "string"}, "text": {"type": "string"}}, ["channel_id", "text"]),
             discord_bot_send, confirm="ask", confirm_text=preview, group="discord_bot"),
        Tool("slack_post", "Post a message to the configured Slack channel.", schema({"text": {"type": "string"}}, ["text"]),
             slack, confirm="ask", confirm_text=preview, group="slack"),
        Tool("email_send", "Send an email via SMTP (shown for approval first).",
             schema({"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
                    ["to", "subject", "body"]), email, confirm="always", confirm_text=preview, group="email"),
        Tool("todo_list", "List Todoist tasks (filter like 'today | overdue', '#Work', 'p1').",
             schema({"filter": {"type": "string"}}), todo_list, group="todoist"),
        Tool("todo_add", "Add a Todoist task (natural due like 'tomorrow 5pm'; priority 4=urgent).",
             schema({"content": {"type": "string"}, "due": {"type": "string"}, "priority": {"type": "integer"}}, ["content"]),
             todo_add, group="todoist"),
        Tool("todo_complete", "Complete a Todoist task by id.", schema({"id": {"type": "string"}}, ["id"]), todo_done,
             group="todoist"),
        Tool("github", "GitHub: notifications, issues (search query), pulls, or repo info (query='owner/repo').",
             schema({"what": {"type": "string", "enum": ["notifications", "issues", "pulls", "repo"]},
                     "query": {"type": "string"}}, ["what"]), gh, group="github"),
    ]
