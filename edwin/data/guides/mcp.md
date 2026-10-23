## MCP servers (advanced) — setup guide

**What it does:** any **Model Context Protocol** server becomes part of Edwin's toolset — there are MCP servers for files, Notion, databases, Spotify, Jira, and many more.

**Setup**
1. Install the server's requirements (many use Node.js: install from nodejs.org).
2. Edwin → Settings → **Advanced** → **MCP servers** → enter a JSON list, for example:
   ```json
   [{"name": "files", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Users/you/Documents"], "confirm": "ask"}]
   ```
   Remote servers: `{"name": "x", "url": "https://example.com/mcp", "headers": {"Authorization": "Bearer …"}}`.
   `confirm`: `ask` (default — approve each use), `never`, or `always`.
3. **Save MCP servers**, then restart Edwin. The status shows next to the box ("connected · 11 tools").

**Test it:** "List the PDFs in my Documents folder" (with the filesystem server above).
