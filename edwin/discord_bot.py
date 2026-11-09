"""Discord: Edwin as his own bot account in your servers.

Anyone in an allowed channel can start a message with "Edwin -", "Edwin ~" (or @mention him, or DM him)
and Edwin replies there. People you map to Edwin profiles get their own role and memories; everyone
else is a guest (conversation and public info only) with an hourly limit to protect your API budget.

Why a bot account and not your personal account: automating a normal user account ("self-bot") breaks
Discord's Terms of Service and gets accounts banned. A bot account is free and allowed.
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import time
from collections import defaultdict, deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.discord")
MAX_LEN = 1990


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    """Split on paragraph/line boundaries, never inside a code block if avoidable."""
    out, cur = [], ""
    for para in re.split(r"(\n\n)", text):
        if len(cur) + len(para) <= limit:
            cur += para
            continue
        if cur.strip():
            out.append(cur)
        cur = ""
        while len(para) > limit:
            cut = para.rfind("\n", 0, limit)
            cut = cut if cut > limit // 2 else limit
            out.append(para[:cut])
            para = para[cut:]
        cur = para
    if cur.strip():
        out.append(cur)
    # balance ``` fences across chunks
    fixed, open_fence = [], False
    for chunk in out:
        if open_fence:
            chunk = "```\n" + chunk
        if chunk.count("```") % 2 == 1:
            chunk += "\n```"
            open_fence = True
        else:
            open_fence = False
        fixed.append(chunk)
    return fixed or ["(no reply)"]


def match_trigger(content: str, triggers: list[str]) -> str | None:
    """Return the request text if the message starts with a trigger, else None."""
    low = content.lower().lstrip()
    for t in sorted(triggers, key=len, reverse=True):
        t = t.lower().strip()
        if not t:
            continue
        if low.startswith(t) and not (t[-1].isalpha() and low[len(t):len(t) + 1].isalpha()):
            return content.lstrip()[len(t):].strip(" -~,:")
        # tolerate spacing variants: "Edwin  -", "Edwin-", "edwin —"
        pat = "".join(r"\s*" if ch == " " else "[-–—~]" if ch in "-–—" else re.escape(ch) for ch in t)
        m = re.match(pat + r"(?![a-z])", low) if t[-1].isalpha() else re.match(pat, low)
        if m:
            return content.lstrip()[m.end():].strip(" -~,:")
    return None


class DiscordBot:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.client = None
        self.status = "off"
        self._task: asyncio.Task | None = None
        self._token_in_use = ""
        self.hits: dict[str, deque] = defaultdict(deque)

    def start(self) -> None:
        self._task = asyncio.create_task(self._supervise())

    async def _supervise(self) -> None:
        from .integrations import BY_ID
        while True:
            s = self.edwin.settings
            want = BY_ID["discord_bot"].enabled(s)
            if want and (self.client is None or self._token_in_use != s.discord_bot_token):
                await self._stop_client()
                try:
                    await self._start_client(s.discord_bot_token)
                except ImportError:
                    self.status = "discord.py not installed (pip install discord.py)"
                except Exception as ex:
                    self.status = f"error: {ex}"
                    log.warning("discord start failed: %s", ex)
            elif not want and self.client is not None:
                await self._stop_client()
                self.status = "off"
            await asyncio.sleep(15)

    async def _stop_client(self) -> None:
        if self.client is not None:
            try:
                await self.client.close()
            except Exception:
                pass
        self.client = None

    async def _start_client(self, token: str) -> None:
        import discord
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = False
        client = discord.Client(intents=intents, allowed_mentions=discord.AllowedMentions(everyone=False, roles=False))
        self.client = client
        self._token_in_use = token
        bot = self

        @client.event
        async def on_ready():
            bot.status = f"connected as {client.user} in {len(client.guilds)} server(s)"
            log.info("Discord %s", bot.status)

        @client.event
        async def on_message(message):
            try:
                await bot.handle(message)
            except Exception:
                log.exception("discord message")

        self.status = "connecting…"
        asyncio.create_task(self._run(client, token))

    async def _run(self, client, token: str) -> None:
        import discord
        try:
            await client.start(token)
        except discord.errors.PrivilegedIntentsRequired:
            self.status = ("error: turn on MESSAGE CONTENT INTENT (Discord Developer Portal → your app → Bot → "
                           "Privileged Gateway Intents)")
        except discord.errors.LoginFailure:
            self.status = "error: the bot token was rejected — copy it again from the Developer Portal"
        except Exception as ex:
            self.status = f"error: {ex}"
        finally:
            if self.client is client:
                self.client = None

    # ── message handling ────────────────────────────────────────────
    def _person_for(self, author):
        s = self.edwin.settings
        name = (s.discord_users or {}).get(str(author.id))
        if name:
            p = self.edwin.people.resolve_typed(name)
            if p.name.lower() == name.lower():
                return p
        from .tools.base import Person
        return Person(None, author.display_name or author.name, "guest")

    def _rate_ok(self, uid: str) -> bool:
        limit = int(self.edwin.settings.discord_guest_hourly_limit or 0)
        if limit <= 0:
            return True
        q = self.hits[uid]
        now = time.time()
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True

    # ── which agent a message is for ──
    def agent_triggers(self) -> list[tuple[str, dict]]:
        """'forge -', 'forge ~', 'forge,', 'forge:' … for every agent (and its mode name), longest first."""
        M = getattr(self.edwin, "modes", None)
        if M is None or not self.edwin.settings.discord_agents:
            return []
        out = []
        for m in M.all():
            for w in {M.label(m), m["name"] + " agent"}:
                for sep in (" -", " ~", "-", "~", ",", ":", " —"):
                    out.append((w.lower() + sep, m))
        return sorted(out, key=lambda x: -len(x[0]))

    def route(self, content: str, channel_id: str, mentioned: bool, is_dm: bool) -> tuple[bool, dict | None, str | None]:
        """→ (found, agent mode or None for the assistant, request text or None to ignore)."""
        s = self.edwin.settings
        M = getattr(self.edwin, "modes", None)
        for trig, m in self.agent_triggers():           # "Forge - fix the build"
            text = match_trigger(content, [trig])
            if text is not None:
                return True, m, text
        bound = None
        if M is not None and s.discord_agents:
            name = (s.discord_channel_agents or {}).get(str(channel_id))
            if name:
                ok, m = M.find(name)
                if ok:
                    bound = (m,)
        text = match_trigger(content, s.discord_triggers)          # "Edwin - …" is always Edwin
        if text is not None:
            return True, None, text
        if mentioned:
            return True, (bound[0] if bound else None), content
        if bound:                                                   # an agent's own channel: everything is for it
            return True, bound[0], content.strip()
        if is_dm:
            return True, None, content.strip()
        return False, None, None

    def session_for(self, channel_key: str, m: dict | None) -> str:
        """One conversation per channel per agent (Edwin keeps the original id), bound to that agent so it never
        follows the HUD's active agent and never changes it."""
        sid = f"dc-{channel_key}" + (f"-{self.edwin.modes.slug(m)}" if m else "")
        if getattr(self.edwin, "modes", None) is not None and self.edwin.modes.channel_agent(sid) is None:
            self.edwin.modes.set_channel_agent(sid, m)
        return sid

    async def handle(self, message) -> None:
        import discord
        client = self.client
        if client is None or message.author.bot or message.author.id == client.user.id or message.webhook_id:
            return
        s = self.edwin.settings
        is_dm = isinstance(message.channel, discord.DMChannel)
        content = message.content or ""
        if is_dm and not s.discord_dms:
            return
        mentioned = False
        if not is_dm:
            bound_here = str(message.channel.id) in {str(k) for k in (s.discord_channel_agents or {})}
            if s.discord_channels and str(message.channel.id) not in [str(c) for c in s.discord_channels] \
                    and not bound_here:
                return
            if client.user in message.mentions:
                mentioned = True
                content = re.sub(rf"<@!?{client.user.id}>", "", content).strip(" -~,:")
        found, agent, text = self.route(content, str(message.channel.id), mentioned, is_dm)
        if not found or text is None:
            return
        person = self._person_for(message.author)
        if person.role == "guest" and not self._rate_ok(str(message.author.id)):
            await message.reply("I've reached the hourly limit for guests. Try again a little later.",
                                mention_author=False)
            return
        if self.edwin.db.kv_get("privacy_mode", False) and person.role != "owner":
            await message.reply("I'm in privacy lockdown at the moment.", mention_author=False)
            return

        images = []
        for att in message.attachments[:4]:
            if (att.content_type or "").startswith("image/") and att.size < 5_000_000:
                import base64
                data = await att.read()
                images.append({"type": "image", "source": {"type": "base64", "media_type": att.content_type,
                                                            "data": base64.b64encode(data).decode()}})
        if not text and not images:
            text = "Hello!"
        where = "a direct message" if is_dm else f"#{getattr(message.channel, 'name', 'channel')} in {message.guild.name}"
        prompt = (f"(Discord message from {message.author.display_name} in {where}. Reply in Discord style: concise, "
                  f"markdown allowed, no '---' spoken/detail split.)\n{text or 'Look at this.'}")
        key = f"dm-{message.author.id}" if is_dm else str(message.channel.id)
        sid = self.session_for(key, agent)
        self.edwin.sessions.set_meta(sid, discord_channel=str(message.channel.id))
        async with message.channel.typing():
            reply = await self.edwin.agent.respond(sid, prompt, person, images=images or None, source="discord")
        reply = re.sub(r"\n-{3,}\n", "\n\n", reply or "").strip() or "(no reply)"
        if agent is not None:
            await self.post_as(message.channel, agent, reply, reply_to=message)
            return
        prefix = s.discord_reply_prefix or ""
        first = True
        for ch in split_message(prefix + reply):
            if first:
                await message.reply(ch, mention_author=False)
                first = False
            else:
                await message.channel.send(ch)

    # ── posting as an agent ──
    async def _channel(self, channel_id: str):
        cid = int(channel_id)
        return self.client.get_channel(cid) or await self.client.fetch_channel(cid)

    async def _webhook(self, channel, m: dict):
        """This agent's webhook in a channel (made once, with its avatar), or None if that isn't allowed."""
        import discord
        target = channel.parent if isinstance(channel, discord.Thread) else channel
        if not isinstance(target, discord.TextChannel):
            return None
        label = self.edwin.modes.label(m)
        cache = self.__dict__.setdefault("_hooks", {})
        key = (target.id, label)
        if key in cache:
            return cache[key]
        try:
            hooks = await target.webhooks()
            hook = next((w for w in hooks if w.name == label and w.user and w.user.id == self.client.user.id), None)
            if hook is None:
                from .agent_avatar import png
                pub = self.edwin.modes.public(m)
                hook = await target.create_webhook(name=label, avatar=png(pub["reactor"], pub["color"], pub["core"]),
                                                   reason=f"{self.edwin.settings.assistant_name}'s {m['name']} agent")
        except (discord.Forbidden, discord.HTTPException) as ex:
            log.info("no webhook for %s in #%s (%s) — posting with a name tag instead", label, target, ex)
            hook = None
        cache[key] = hook
        return hook

    async def post_as(self, channel_id, m: dict | None, text: str, reply_to=None) -> None:
        """Post text in a channel under the agent's own name and icon (a webhook per agent). Without the 'Manage
        Webhooks' permission, or in DMs, the bot posts it itself with the agent's name in bold."""
        import discord
        channel = channel_id if hasattr(channel_id, "send") else await self._channel(channel_id)   # a channel or its id
        label = self.edwin.modes.label(m)
        hook = await self._webhook(channel, m) if m is not None else None
        if hook is not None:
            kw = {"thread": channel} if isinstance(channel, discord.Thread) else {}
            pre = f"-# ↪ {reply_to.author.display_name}\n" if reply_to is not None else ""
            for i, ch in enumerate(split_message(pre + text)):
                await hook.send(ch, username=label, allowed_mentions=discord.AllowedMentions.none(), **kw)
            return
        tag = f"**{label}** · " if m is not None else ""
        first = True
        for ch in split_message(tag + text):
            if first and reply_to is not None:
                await reply_to.reply(ch, mention_author=False)
            else:
                await channel.send(ch)
            first = False

    async def send(self, channel_id: str, text: str) -> bool:
        if self.client is None:
            return False
        ch = self.client.get_channel(int(channel_id)) or await self.client.fetch_channel(int(channel_id))
        for chunk in split_message((self.edwin.settings.discord_reply_prefix or "") + text):
            await ch.send(chunk)
        return True

    def invite_url(self) -> str:
        if self.client is None or self.client.user is None:
            return ""
        # View channels, send messages, send in threads, embed links, attach files, read history, add reactions,
        # manage webhooks (so each agent can post under its own name and icon)
        perms = 1024 + 2048 + 274877906944 + 16384 + 32768 + 65536 + 64 + 536870912   # + manage webhooks (agents)
        return f"https://discord.com/oauth2/authorize?client_id={self.client.user.id}&scope=bot&permissions={perms}"
