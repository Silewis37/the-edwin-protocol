"""Browser tool: navigate, read, click, type, scroll, screenshot — with guard rails."""
from __future__ import annotations

import asyncio

from ..browser import RISKY
from .base import Tool, ToolContext, ToolResult, schema


def tools(edwin) -> list[Tool]:
    async def browse(a, ctx: ToolContext):
        b = edwin.browser
        act = a["action"]
        async with b._lock:
            page = await b.ensure()
            if act == "goto":
                url = a["url"] if a["url"].startswith("http") else "https://" + a["url"]
                await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                await asyncio.sleep(1.2)
            elif act in ("click", "type", "select"):
                eid = int(a.get("element", 0))
                el = b.element(eid)
                if not el:
                    return ToolResult("Unknown element number — read the page again first.", is_error=True)
                loc = page.locator(f'[data-edwin-id="{eid}"]').first
                if act == "click":
                    if RISKY.search(el["label"] or "") or el["type"] == "submit":
                        ok = await ctx.confirm("Click in browser", f"Click “{el['label'] or el['tag']}” on {page.url}?")
                        if not ok:
                            return ToolResult("User declined the click.", is_error=True)
                    await loc.click(timeout=10000)
                    await asyncio.sleep(1.2)
                elif act == "type":
                    if el["sensitive"]:
                        return ToolResult("That's a password/payment field. I never fill those — ask the user to "
                                          "type it themselves (set browser_headless off to show the window).",
                                          is_error=True)
                    await loc.fill(a.get("text", ""), timeout=10000)
                    if a.get("submit"):
                        ok = await ctx.confirm("Submit form", f"Press Enter to submit on {page.url}?")
                        if not ok:
                            return ToolResult("User declined submitting.", is_error=True)
                        await loc.press("Enter")
                        await asyncio.sleep(1.5)
                else:
                    await loc.select_option(label=a.get("text", ""))
            elif act == "press":
                await page.keyboard.press(a.get("key", "Enter"))
                await asyncio.sleep(0.8)
            elif act == "scroll":
                await page.mouse.wheel(0, 800 if a.get("direction", "down") == "down" else -800)
                await asyncio.sleep(0.6)
            elif act == "back":
                await page.go_back()
            elif act == "screenshot":
                text = await b.snapshot(max_chars=2000)
                return ToolResult([await b.screenshot_block(), {"type": "text", "text": text[:4000]}])
            elif act == "find":
                q = a.get("text", "")
                txt = await page.evaluate("() => document.body.innerText")
                hits = [line for line in txt.splitlines() if q.lower() in line.lower()][:40]
                return "\n".join(hits) or "Not found on the page."
            elif act != "read":
                return ToolResult(f"Unknown action {act}", is_error=True)
            snap = await b.snapshot(max_chars=int(a.get("max_chars", 12000)))
            if a.get("include_screenshot"):
                return ToolResult([await b.screenshot_block(), {"type": "text", "text": snap}])
            return snap

    return [Tool(
        "browser", "Drive Edwin's own Chrome browser for pages that need JavaScript, clicking, searching inside "
        "sites, or forms. Actions: goto(url) · read · click(element) · type(element, text, submit) · "
        "select(element, text) · press(key) · scroll(direction) · back · find(text) · screenshot. Every action "
        "returns the page text and numbered interactive elements. Prefer web_fetch for simple static pages. "
        "Never enter passwords or payment details.",
        schema({"action": {"type": "string", "enum": ["goto", "read", "click", "type", "select", "press", "scroll",
                                                      "back", "find", "screenshot"]},
                "url": {"type": "string"}, "element": {"type": "integer"}, "text": {"type": "string"},
                "submit": {"type": "boolean"}, "key": {"type": "string"},
                "direction": {"type": "string", "enum": ["up", "down"]},
                "include_screenshot": {"type": "boolean"}, "max_chars": {"type": "integer"}}, ["action"]),
        browse, group="core", enabled=lambda s: s.enable_browser)]
