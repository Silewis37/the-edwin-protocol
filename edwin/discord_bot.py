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

    async def handle(self, message) -> None:
        import discord
        client = self.client
        if client is None or message.author.bot or message.author.id == client.user.id:
            return
        s = self.edwin.settings
        is_dm = isinstance(message.channel, discord.DMChannel)
        content = message.content or ""
        text = None
        if is_dm:
            if not s.discord_dms:
                return
            text = match_trigger(content, s.discord_triggers) or content.strip()
        else:
            if s.discord_channels and str(message.channel.id) not in [str(c) for c in s.discord_channels]:
                return
            if client.user in message.mentions:
                text = re.sub(rf"<@!?{client.user.id}>", "", content).strip(" -~,:")
            else:
                text = match_trigger(content, s.discord_triggers)
        if text is None:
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
        sid = f"dc-{message.channel.id}" if not is_dm else f"dc-dm-{message.author.id}"
        async with message.channel.typing():
            reply = await self.edwin.agent.respond(sid, prompt, person, images=images or None, source="discord")
        reply = re.sub(r"\n-{3,}\n", "\n\n", reply or "").strip() or "(no reply)"
        prefix = s.discord_reply_prefix or ""
        chunks = split_message(prefix + reply)
        first = True
        for ch in chunks:
            if first:
                await message.reply(ch, mention_author=False)
                first = False
            else:
                await message.channel.send(ch)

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
        # View channels, send messages, send in threads, embed links, attach files, read history, add reactions
        perms = 1024 + 2048 + 274877906944 + 16384 + 32768 + 65536 + 64
        return f"https://discord.com/oauth2/authorize?client_id={self.client.user.id}&scope=bot&permissions={perms}"
