"""Tool framework: every power Edwin has is a Tool with a JSON schema and an async handler."""
from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Union

if TYPE_CHECKING:
    from ..app import Edwin

ROLE_RANK = {"guest": 0, "member": 1, "owner": 2}


@dataclass
class Person:
    id: int | None
    name: str
    role: str = "guest"
    honorific: str = ""
    confidence: float = 0.0

    @property
    def rank(self) -> int:
        return ROLE_RANK.get(self.role, 0)


@dataclass
class ToolContext:
    edwin: "Edwin"
    session_id: str
    person: Person
    client_id: str | None = None

    @property
    def settings(self):
        return self.edwin.settings

    @property
    def db(self):
        return self.edwin.db

    async def emit(self, event: dict) -> None:
        await self.edwin.hub.emit(event, session_id=self.session_id)

    async def confirm(self, title: str, detail: str) -> bool:
        return await self.edwin.hub.ask_confirm(self.session_id, title, detail)

    async def client_action(self, action: dict) -> None:
        """Ask the user's device (the HUD in their browser) to do something locally."""
        await self.edwin.hub.emit({"type": "client_action", **action}, session_id=self.session_id)


@dataclass
class ToolResult:
    content: Union[str, list]           # str, or a list of Claude content blocks (text/image)
    is_error: bool = False
    display: dict | None = None         # optional card for the HUD activity feed


Handler = Callable[[dict, ToolContext], Awaitable[Union[ToolResult, str, dict, list]]]


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Handler
    min_role: str = "member"
    # "never" | "always" | "ask" (confirm only when autonomy == "ask")
    # or a callable(args) returning one of those strings
    confirm: Union[str, Callable[[dict], str]] = "never"
    confirm_text: Callable[[dict], str] | None = None
    group: str = "general"
    enabled: Callable[[Any], bool] = field(default=lambda s: True)

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}

    def needs_confirmation(self, args: dict, autonomy: str) -> bool:
        level = self.confirm(args) if callable(self.confirm) else self.confirm
        if level == "always":
            return True
        if level == "ask":
            return autonomy != "auto"
        return False


def schema(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


async def call_handler(tool: Tool, args: dict, ctx: ToolContext) -> ToolResult:
    out = tool.handler(args, ctx)
    if inspect.isawaitable(out):
        out = await out
    if isinstance(out, ToolResult):
        return out
    if isinstance(out, (dict, list)) and not (isinstance(out, list) and out and isinstance(out[0], dict) and "type" in out[0]):
        import json
        return ToolResult(json.dumps(out, default=str, indent=1))
    return ToolResult(out if isinstance(out, (str, list)) else str(out))
