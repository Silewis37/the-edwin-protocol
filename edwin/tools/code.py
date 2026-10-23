"""Run Python (data analysis, charts, file conversion) and — only if enabled — shell commands."""
from __future__ import annotations

import asyncio
import base64
import os
import sys
import time
from pathlib import Path

from .base import Tool, ToolContext, ToolResult, schema

PY_PRELUDE = """
import os, sys, json, math, statistics, datetime, re, csv
os.chdir(os.environ.get('EDWIN_WORKSPACE', '.'))
try:
    import matplotlib; matplotlib.use('Agg')
except Exception: pass
"""


async def _run(cmd: list[str], cwd: Path, timeout: int, stdin: str | None = None, env=None) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=str(cwd), stdin=asyncio.subprocess.PIPE if stdin else None,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin.encode() if stdin else None), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, f"Timed out after {timeout}s."
    return proc.returncode or 0, out.decode("utf-8", "replace")


def tools(edwin) -> list[Tool]:
    async def python_run(a, ctx: ToolContext):
        ws = edwin.settings.workspace_path
        before = {p: p.stat().st_mtime for p in ws.rglob("*.png")}
        env = {**os.environ, "EDWIN_WORKSPACE": str(ws), "MPLBACKEND": "Agg"}
        code, out = await _run([sys.executable, "-c", PY_PRELUDE + "\n" + a["code"]], ws,
                               int(a.get("timeout", 120)), env=env)
        blocks: list[dict] = [{"type": "text", "text": f"exit {code}\n{out[-20000:] or '(no output)'}"}]
        # Any new/updated charts get shown to the model and on the HUD.
        new_imgs = [p for p in ws.rglob("*.png") if before.get(p) != p.stat().st_mtime][:3]
        for p in new_imgs:
            data = base64.b64encode(p.read_bytes()).decode()
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}})
            rel = str(p.relative_to(ws)).replace("\\", "/")
            await ctx.emit({"type": "display", "card": {"id": str(time.time()), "title": p.name,
                                                        "image_url": f"/api/files/{rel}"}})
        return ToolResult(blocks, is_error=code != 0)

    async def shell_run(a, ctx):
        ws = edwin.settings.workspace_path
        shell = ["powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["/bin/bash", "-lc"]
        code, out = await _run(shell + [a["command"]], Path(a.get("cwd") or ws), int(a.get("timeout", 120)))
        return ToolResult(f"exit {code}\n{out[-30000:]}", is_error=code != 0)

    return [
        Tool("python_run", "Run Python 3 code in the workspace folder (pandas/numpy/matplotlib if installed). Print "
             "results. Save charts as .png in the workspace and they'll be shown. Use for math, data analysis, "
             "CSV/Excel processing, file conversion.",
             schema({"code": {"type": "string"}, "timeout": {"type": "integer"}}, ["code"]), python_run,
             confirm="ask", confirm_text=lambda a: a["code"][:3000], group="core",
             enabled=lambda s: s.enable_python),
        Tool("shell_run", "Run a shell command on the machine Edwin runs on (bash; PowerShell on Windows).",
             schema({"command": {"type": "string"}, "cwd": {"type": "string"}, "timeout": {"type": "integer"}},
                    ["command"]), shell_run, min_role="owner", confirm="always",
             confirm_text=lambda a: a["command"], group="core", enabled=lambda s: s.enable_shell),
    ]
