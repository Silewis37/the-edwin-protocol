"""Edwin's own web browser (Playwright/Chromium), for sites that need real clicking and JavaScript.

Pages are summarised as readable text plus a numbered list of interactive elements, so the model can
say "click 12" or "type into 7". Screenshots stream to the HUD's browser panel.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.browser")

LABEL_JS = r"""
() => {
  document.querySelectorAll('[data-edwin-id]').forEach(e => e.removeAttribute('data-edwin-id'));
  const sel = 'a[href], button, input:not([type=hidden]), textarea, select, [role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [contenteditable=true], summary';
  const out = []; let i = 1;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    if (r.bottom < 0 || r.top > innerHeight * 3) continue;
    el.setAttribute('data-edwin-id', i);
    const tag = el.tagName.toLowerCase();
    const type = el.getAttribute('type') || '';
    let label = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
                 el.getAttribute('title') || el.getAttribute('name') || el.getAttribute('alt') || '').trim().replace(/\s+/g,' ');
    if (!label && el.id) { const l = document.querySelector(`label[for="${el.id}"]`); if (l) label = l.innerText.trim(); }
    out.push({id: i, tag, type, label: label.slice(0, 80), href: tag === 'a' ? el.getAttribute('href') : undefined,
              sensitive: type === 'password' || /cc-|card|cvv|cvc/i.test((el.getAttribute('autocomplete')||'') + ' ' + (el.getAttribute('name')||''))});
    i++; if (i > 250) break;
  }
  return out;
}
"""

TEXT_JS = r"""
() => (document.body.innerText || '').replace(/\n{3,}/g, '\n\n')
"""

RISKY = re.compile(r"\b(buy|purchase|pay|checkout|place order|order now|send|submit|delete|remove|confirm|"
                   r"transfer|subscribe|book now|post|publish|sign up|register)\b", re.I)


class Browser:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self._pw = None
        self._ctx = None
        self.page = None
        self._lock = asyncio.Lock()
        self.elements: list[dict] = []
        self.available = True
        self.error = ""

    async def ensure(self):
        if self.page is not None and not self.page.is_closed():
            return self.page
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            self.available = False
            self.error = "Playwright not installed (pip install playwright && python -m playwright install chromium)"
            raise RuntimeError(self.error)
        if self._pw is None:
            self._pw = await async_playwright().start()
        profile = self.edwin.settings.data_path / "browser-profile"
        try:
            self._ctx = await self._pw.chromium.launch_persistent_context(
                str(profile), headless=self.edwin.settings.browser_headless,
                viewport={"width": 1280, "height": 860},
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/130.0 Safari/537.36"))
        except Exception as ex:
            self.available = False
            self.error = f"Browser failed to start: {ex}. Run: python -m playwright install chromium"
            raise RuntimeError(self.error)
        self.page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
        return self.page

    async def close(self):
        try:
            if self._ctx:
                await self._ctx.close()
            if self._pw:
                await self._pw.stop()
        except Exception:
            pass
        self._ctx = self._pw = self.page = None

    async def snapshot(self, max_chars: int = 12000, with_text: bool = True) -> str:
        page = self.page
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        self.elements = await page.evaluate(LABEL_JS)
        text = (await page.evaluate(TEXT_JS)) if with_text else ""
        els = "\n".join(
            f"[{e['id']}] {e['tag']}{('/' + e['type']) if e['type'] else ''} {e['label']!r}"
            + (f" → {e['href'][:80]}" if e.get("href") else "") + (" (SENSITIVE — never fill)" if e["sensitive"] else "")
            for e in self.elements[:150])
        await self._push_screenshot()
        return (f"URL: {page.url}\nTITLE: {await page.title()}\n\n--- PAGE TEXT ---\n{text[:max_chars]}"
                f"\n\n--- INTERACTIVE ELEMENTS ---\n{els}")

    async def _push_screenshot(self):
        try:
            png = await self.page.screenshot(type="jpeg", quality=55)
            await self.edwin.hub.emit({"type": "browser_frame", "url": self.page.url,
                                       "image": "data:image/jpeg;base64," + base64.b64encode(png).decode()})
        except Exception:
            pass

    async def screenshot_block(self) -> dict:
        png = await self.page.screenshot(type="png")
        return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(png).decode()}}

    def element(self, eid: int) -> dict | None:
        return next((e for e in self.elements if e["id"] == eid), None)

    async def extract(self, url: str, selector: str) -> str:
        async with self._lock:
            page = await self.ensure()
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_selector(selector, timeout=15000)
            return await page.inner_text(selector)
