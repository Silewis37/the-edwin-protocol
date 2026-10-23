"""Telegram: talk to Edwin from anywhere. Long-polling, so no public URL or port forwarding is needed."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.telegram")


class TelegramBot:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self._task: asyncio.Task | None = None
        self.offset = 0
        self.status = "off"

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    @property
    def api(self) -> str:
        return f"https://api.telegram.org/bot{self.edwin.settings.telegram_bot_token}"

    def allowed(self) -> set[str]:
        return {c.strip() for c in self.edwin.settings.telegram_allowed_chats.split(",") if c.strip()}

    async def send(self, chat_id: str, text: str) -> None:
        for i in range(0, len(text), 4000):
            await self.edwin.http.post(f"{self.api}/sendMessage", json={"chat_id": chat_id, "text": text[i:i + 4000]})

    async def _loop(self) -> None:
        from .integrations import BY_ID
        while True:
            if not BY_ID["telegram"].enabled(self.edwin.settings):
                self.status = "off"
                await asyncio.sleep(15)
                continue
            try:
                r = await self.edwin.http.get(f"{self.api}/getUpdates",
                                              params={"timeout": 50, "offset": self.offset}, timeout=65)
                data = r.json()
                if not data.get("ok"):
                    self.status = f"error: {data.get('description')}"
                    await asyncio.sleep(30)
                    continue
                self.status = "connected"
                for upd in data.get("result", []):
                    self.offset = upd["update_id"] + 1
                    msg = upd.get("message") or upd.get("edited_message")
                    if msg:
                        asyncio.create_task(self._handle(msg))
            except asyncio.CancelledError:
                raise
            except Exception as ex:
                self.status = f"retrying ({type(ex).__name__})"
                await asyncio.sleep(10)

    async def _handle(self, msg: dict) -> None:
        e = self.edwin
        chat = str(msg["chat"]["id"])
        if chat not in self.allowed():
            e.db.log("telegram_unknown", {"chat_id": chat, "from": msg.get("from", {}).get("first_name")})
            await e.notify("Telegram", f"Message from unknown chat {chat} ({msg.get('from', {}).get('first_name', '')}). "
                           "Add this chat ID in Settings → Integrations → Telegram to allow it.", push=False)
            await self.send(chat, f"Hello. I'm a private assistant. Your chat ID is {chat} — ask my owner to add it.")
            return
        person = e.people.owner()
        text = msg.get("text") or msg.get("caption") or ""
        if msg.get("voice") or msg.get("audio"):
            try:
                fid = (msg.get("voice") or msg.get("audio"))["file_id"]
                f = (await e.http.get(f"{self.api}/getFile", params={"file_id": fid})).json()["result"]
                raw = (await e.http.get(f"https://api.telegram.org/file/bot{e.settings.telegram_bot_token}/{f['file_path']}")).content
                from .voice.audio import decode_any
                audio = await asyncio.to_thread(decode_any, raw)
                person, _ = await asyncio.to_thread(e.people.identify, audio, e.people.owner())
                if person.role == "guest":
                    person = e.people.owner()  # an allowed chat is trusted as the owner's
                text = await asyncio.to_thread(e.stt.transcribe, audio, [p["name"] for p in e.people.list()])
                await self.send(chat, f"🎙 “{text}”")
            except Exception as ex:
                await self.send(chat, f"I couldn't process that voice note ({ex}).")
                return
        if not text:
            return
        await e.http.post(f"{self.api}/sendChatAction", json={"chat_id": chat, "action": "typing"})
        reply = await e.agent.respond(f"tg-{chat}", text, person, source="telegram")
        reply = re.sub(r"\n-{3,}\n", "\n\n", reply or "(no reply)")
        await self.send(chat, reply)
