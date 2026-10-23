"""Files in Edwin's workspace folder (sandboxed: nothing outside it)."""
from __future__ import annotations

import base64
import mimetypes
import shutil
from pathlib import Path

from .base import Tool, ToolContext, ToolResult, schema

TEXT_EXT = {".txt", ".md", ".csv", ".json", ".py", ".js", ".html", ".css", ".xml", ".yaml", ".yml", ".log", ".ini",
            ".toml", ".sql", ".sh", ".ts", ".tsv"}


def safe_path(root: Path, rel: str) -> Path:
    p = (root / rel.lstrip("/\\")).resolve()
    if root.resolve() not in p.parents and p != root.resolve():
        raise ValueError("Path escapes the workspace.")
    return p


def tools(edwin) -> list[Tool]:
    root = lambda: edwin.settings.workspace_path  # noqa: E731

    async def list_(a, ctx):
        base = safe_path(root(), a.get("path", "."))
        if not base.exists():
            return "Folder doesn't exist."
        items = []
        for p in sorted(base.rglob("*") if a.get("recursive") else base.iterdir())[:500]:
            rel = p.relative_to(root())
            items.append(f"{rel}{'/' if p.is_dir() else ''}  {p.stat().st_size if p.is_file() else ''}")
        return "\n".join(items) or "(empty)"

    async def read(a, ctx):
        p = safe_path(root(), a["path"])
        if not p.exists():
            return ToolResult("No such file.", is_error=True)
        ext = p.suffix.lower()
        if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
            mt = mimetypes.guess_type(p.name)[0] or "image/png"
            return ToolResult([{"type": "image", "source": {"type": "base64", "media_type": mt,
                                                            "data": base64.b64encode(p.read_bytes()).decode()}}])
        if ext == ".pdf":
            try:
                from pypdf import PdfReader
                return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)[:100000]
            except ImportError:
                data = base64.b64encode(p.read_bytes()).decode()
                return ToolResult([{"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                                   "data": data}}])
        if ext == ".docx":
            import re
            import zipfile
            with zipfile.ZipFile(p) as z:
                xml = z.read("word/document.xml").decode("utf8", "ignore")
            return re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n"))[:100000]
        if ext in (".xlsx",):
            try:
                import openpyxl
                wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
                out = []
                for ws in wb.worksheets:
                    out.append(f"## {ws.title}")
                    for row in ws.iter_rows(values_only=True, max_row=500):
                        out.append(",".join("" if v is None else str(v) for v in row))
                return "\n".join(out)[:100000]
            except ImportError:
                return "Install openpyxl to read Excel files (or use python_run with pandas)."
        text = p.read_text(encoding="utf-8", errors="replace")
        start = int(a.get("offset", 0))
        return text[start:start + 100000]

    async def write(a, ctx: ToolContext):
        p = safe_path(root(), a["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        if a.get("append"):
            with p.open("a", encoding="utf-8") as f:
                f.write(a["content"])
        else:
            p.write_text(a["content"], encoding="utf-8")
        return f"Saved {p.relative_to(root())} ({p.stat().st_size} bytes)."

    async def delete(a, ctx):
        p = safe_path(root(), a["path"])
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
        else:
            return "Nothing there."
        return "Deleted."

    async def share(a, ctx: ToolContext):
        p = safe_path(root(), a["path"])
        if not p.is_file():
            return ToolResult("No such file.", is_error=True)
        rel = str(p.relative_to(root())).replace("\\", "/")
        await ctx.emit({"type": "file", "name": p.name, "path": rel, "size": p.stat().st_size})
        return f"Download link for {p.name} is on the HUD."

    return [
        Tool("file_list", "List files in Edwin's workspace folder.",
             schema({"path": {"type": "string"}, "recursive": {"type": "boolean"}}), list_, group="core"),
        Tool("file_read", "Read a workspace file (text, csv, json, pdf, docx, xlsx, images).",
             schema({"path": {"type": "string"}, "offset": {"type": "integer"}}, ["path"]), read, group="core"),
        Tool("file_write", "Create/overwrite (or append to) a text file in the workspace — reports, notes, CSVs, code.",
             schema({"path": {"type": "string"}, "content": {"type": "string"}, "append": {"type": "boolean"}},
                    ["path", "content"]), write, group="core"),
        Tool("file_delete", "Delete a workspace file or folder.", schema({"path": {"type": "string"}}, ["path"]),
             delete, confirm="ask", group="core"),
        Tool("file_share", "Give the user a download link for a workspace file on their HUD.",
             schema({"path": {"type": "string"}}, ["path"]), share, group="core"),
    ]
