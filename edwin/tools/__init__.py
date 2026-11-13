"""Tool registry: assembles every module's tools and filters them per person/integration."""
from __future__ import annotations

import importlib
import logging
from typing import TYPE_CHECKING

from .. import integrations
from .base import ROLE_RANK, Person, Tool

if TYPE_CHECKING:
    from ..app import Edwin

log = logging.getLogger("edwin.tools")

MODULES = [
    "core", "memory", "lists", "creative", "tracker", "scheduler", "files", "code", "browser", "presence_tools",
    "devices", "apps_tools", "phone_tools", "routines_tools", "agents_tools", "missions_tools", "github_tools", "access_tools", "contacts_tools", "vault_tools", "google", "quickbooks", "web_apis", "routes_tools", "addresses_tools", "messaging", "homeassistant", "maintenance", "mcp_bridge",
]


# Switched off while Settings → Security → Lockdown is on (sms_send/phone_call also refuse anyone but the owner).
LOCKDOWN_BLOCKED = {"browser", "http_request", "rapidapi_call", "open_url", "phone_call", "gmail_send", "email_send",
                    "telegram_send", "discord_post", "discord_bot_send", "slack_post", "python_run",
                    "shell_run", "plugin_create", "update_self", "website_monitor", "file_share",
                    "quickbooks_create_invoice", "quickbooks_create_estimate"}


class Registry:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.tools: dict[str, Tool] = {}
        for mod in MODULES:
            try:
                m = importlib.import_module(f".{mod}", __package__)
                for t in m.tools(edwin):
                    self.tools[t.name] = t
            except Exception as ex:  # one broken module never takes Edwin down
                log.warning("tool module %s failed to load: %s", mod, ex)

    def add(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        t = self.tools.get(name)
        return t if t and self._active(t) else None

    def _active(self, t: Tool) -> bool:
        s = self.edwin.settings
        integ = integrations.BY_ID.get(t.group)
        if integ is not None and not integ.enabled(s):
            return False
        try:
            return bool(t.enabled(s))
        except Exception:
            return False

    def allowed(self, t: Tool, person: Person) -> bool:
        if t.name in LOCKDOWN_BLOCKED and self.edwin.lockdown_on:
            return False
        acc = getattr(self.edwin, "access", None)
        decided = acc.allowed(t, person) if acc else None
        if decided is not None:
            return decided
        if person.role == "guest" and not self.edwin.settings.guests_can_use_tools:
            return t.min_role == "guest"
        return person.rank >= ROLE_RANK.get(t.min_role, 1)

    def specs_for(self, person: Person) -> list[dict]:
        return [t.spec() for t in self.tools.values() if self._active(t) and self.allowed(t, person)]

    def web_allowed(self, person: Person) -> bool:
        return not self.edwin.lockdown_on

    def active(self) -> list[Tool]:
        return [t for t in self.tools.values() if self._active(t)]
