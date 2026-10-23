"""MCP bridge: plug any Model Context Protocol server into Edwin (Gmail alternatives, Notion, GitHub,
filesystem, databases…). Configure in settings `mcp_servers`:

  [{"name": "fs", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Users/me/Documents"],
    "env": {}, "confirm": "ask"}]
  or a remote server: {"name": "x", "url": "https://example.com/mcp", "headers": {...}}
"""
from __future__ import annotations

import logging
import re
from contextlib import AsyncExitStack
from typing import TYPE_CHECKING

from .tools.base import Tool, ToolResult

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.mcp")


class MCPManager:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.stack = AsyncExitStack()
        self.sessions: dict[str, object] = {}
        self.status: dict[str, str] = {}

    async def start(self) -> None:
        servers = self.edwin.settings.mcp_servers or []
        if not servers:
            return
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:
            for s in servers:
                self.status[s.get("name", "?")] = "mcp package not installed (pip install mcp)"
            return
        for cfg in servers:
            name = re.sub(r"[^a-zA-Z0-9_]", "_", cfg.get("name", "server"))[:20]
            try:
                if cfg.get("url"):
                    from mcp.client.streamable_http import streamablehttp_client
                    read, write, *_ = await self.stack.enter_async_context(
                        streamablehttp_client(cfg["url"], headers=cfg.get("headers") or {}))
                else:
                    params = StdioServerParameters(command=cfg["command"], args=cfg.get("args", []),
                                                   env=cfg.get("env") or None)
                    read, write = await self.stack.enter_async_context(stdio_client(params))
                session = await self.stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                listed = await session.list_tools()
                self.sessions[name] = session
                for t in listed.tools:
                    self.edwin.tools.add(self._wrap(name, session, t, cfg.get("confirm", "ask")))
                self.status[name] = f"connected · {len(listed.tools)} tools"
                log.info("MCP %s connected (%d tools)", name, len(listed.tools))
            except Exception as ex:
                self.status[name] = f"failed: {ex}"
                log.warning("MCP %s failed: %s", name, ex)

    def _wrap(self, server: str, session, t, confirm: str) -> Tool:
        async def handler(args, ctx):
            res = await session.call_tool(t.name, args)
            blocks = []
            for c in res.content:
                if getattr(c, "type", "") == "text":
                    blocks.append({"type": "text", "text": c.text})
                elif getattr(c, "type", "") == "image":
                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": c.mimeType, "data": c.data}})
            return ToolResult(blocks or "(no output)", is_error=bool(getattr(res, "isError", False)))

        name = f"mcp_{server}_{t.name}"[:64]
        schema = t.inputSchema or {"type": "object", "properties": {}}
        return Tool(name, f"[{server}] {t.description or t.name}", schema, handler, confirm=confirm, group="mcp")

    async def close(self) -> None:
        try:
            await self.stack.aclose()
        except Exception:
            pass
