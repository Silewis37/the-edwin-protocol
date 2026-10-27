"""Local AI through Ollama (https://ollama.com) — run Edwin on your own hardware, with Claude for the heavy lifting.

Modes (Settings → Local AI):
  off       Claude only.
  helpers   Local model does the background chores (chat titles, follow-up suggestions, summaries).
  smart     Everyday requests (weather, briefings, diagnostics, headlines, apps, lists, reminders…) run locally;
            heavy work (research, long writing, code, analysis, images) goes to Claude. The local model can also
            hand a request to Claude itself (hand_to_claude tool).
  fallback  Claude first; the local model answers when Claude can't (offline, out of credits, overloaded).
  local     Everything local — Claude is never called. Web search/fetch are provided locally.
"""
from __future__ import annotations

import html as _html
import json
import logging
import re
import time
import uuid
from typing import TYPE_CHECKING, Any, Awaitable, Callable

if TYPE_CHECKING:
    from .app import Edwin
    from .people import Person
    from .tools.base import ToolContext

log = logging.getLogger("edwin.local")

ESCALATE = object()          # the local model handed the turn to Claude

# ── recommended models (verified against ollama.com, Oct 2026) ─────────────────────────────────────────
# "active" = billions of parameters used per token: what decides speed. MoE models are big but fast.
RECOMMENDED = [
    {"tag": "qwen3.5:0.8b", "size_gb": 1.2, "active": 0.8, "tier": "helper",
     "why": "Tiny and instant. Best as the helper model (titles, suggestions, summaries). Too small for tool-heavy requests."},
    {"tag": "granite4:3b", "size_gb": 2.1, "active": 3, "tier": "cpu8",
     "why": "IBM model trained for tool calling. Good for CPU-only servers with 8 GB RAM."},
    {"tag": "qwen3.5:4b", "size_gb": 3.4, "active": 4, "tier": "cpu8",
     "why": "Best all-round small model: tools, vision, 256K context. CPU-only with 8–16 GB RAM, or any GPU."},
    {"tag": "qwen3.5:9b", "size_gb": 6.6, "active": 9, "tier": "gpu8",
     "why": "Noticeably smarter than 4b; fits an 8–12 GB GPU. Tools, vision."},
    {"tag": "gemma4:12b", "size_gb": 7.7, "active": 12, "tier": "gpu12",
     "why": "Google's multimodal model with native function calling; 12 GB GPU."},
    {"tag": "gpt-oss:20b", "size_gb": 14, "active": 3.6, "tier": "gpu16",
     "why": "OpenAI's open MoE model — only a few billion parameters active, so it's fast; 16 GB GPU or 24 GB RAM."},
    {"tag": "qwen3:30b", "size_gb": 19, "active": 3, "tier": "big",
     "why": "MoE with 3B active: big-model quality at small-model speed. Fast on a 24 GB GPU, usable on CPU with 32 GB RAM."},
    {"tag": "gemma4:26b", "size_gb": 17, "active": 3.8, "tier": "big",
     "why": "MoE with ~4B active, multimodal. Similar speed to qwen3:30b; 24 GB GPU or 32 GB RAM."},
    {"tag": "nemotron-3.5-lightning:30b", "size_gb": 19, "active": 3, "tier": "big",
     "why": "NVIDIA MoE (3B active) built for always-on personal assistants and agents; 1M context. 24 GB GPU or 32 GB RAM."},
]


def recommend(ram_gb: float, vram_gb: float) -> dict:
    """Pick models for this hardware. Returns {"main": tag, "helper": tag, "alternatives": [...], "why": str}."""
    if vram_gb >= 22 or (vram_gb == 0 and ram_gb >= 32):
        main, alts = "qwen3:30b", ["nemotron-3.5-lightning:30b", "gemma4:26b"]
    elif vram_gb >= 15 or (vram_gb == 0 and ram_gb >= 24):
        main, alts = "gpt-oss:20b", ["qwen3.5:9b"]
    elif vram_gb >= 11:
        main, alts = "gemma4:12b", ["qwen3.5:9b"]
    elif vram_gb >= 7:
        main, alts = "qwen3.5:9b", ["qwen3.5:4b"]
    elif ram_gb >= 12:
        main, alts = "qwen3.5:4b", ["granite4:3b"]
    else:
        main, alts = "granite4:3b", ["qwen3.5:2b"]
    where = f"{vram_gb:.0f} GB GPU" if vram_gb else f"CPU only, {ram_gb:.0f} GB RAM"
    return {"main": main, "helper": "qwen3.5:0.8b", "alternatives": alts, "hardware": where,
            "why": next((m["why"] for m in RECOMMENDED if m["tag"] == main), "")}


def detect_hardware() -> dict:
    """RAM and NVIDIA/AMD GPU memory of THIS machine (run it on the machine where Ollama runs)."""
    import shutil
    import subprocess
    ram = 0.0
    try:
        import psutil
        ram = psutil.virtual_memory().total / 1e9
    except Exception:
        pass
    vram, gpu = 0.0, ""
    try:
        if shutil.which("nvidia-smi"):
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
            if out:
                gpu = out[0].split(",")[0].strip()
                vram = sum(float(x.split(",")[1]) for x in out) / 1024
        elif shutil.which("rocm-smi"):
            out = subprocess.run(["rocm-smi", "--showmeminfo", "vram", "--json"], capture_output=True, text=True,
                                 timeout=10).stdout
            vram = sum(int(v.get("VRAM Total Memory (B)", 0)) for v in json.loads(out).values()) / 1e9
            gpu = "AMD GPU"
    except Exception:
        pass
    return {"ram_gb": round(ram, 1), "vram_gb": round(vram, 1), "gpu": gpu}


# ── routing: what counts as heavy lifting ──────────────────────────────────────────────────────────────
HEAVY = re.compile(
    r"\b(research|in[- ]depth|deep[- ]dive|thorough|dossier|reconstruct|"
    r"write (me )?(an? |the )?(essay|article|report|story|proposal|plan|letter|speech|blog|cover letter|contract)|"
    r"(draft|compose) (an? |the )?(long |formal )?(proposal|contract|report|letter)|business plan|"
    r"code|script|program|debug|regex|sql|spreadsheet formula|plugin|"
    r"analy[sz]e|analysis|compare|comparison|pros and cons|evaluate|"
    r"summari[sz]e (this|the|that) (document|pdf|file|article|page|thread|book)|translate|"
    r"step[- ]by[- ]step|explain (in detail|why|how)|"
    r"invoice|quote for|estimate for|legal|tax)\b", re.I)


def is_heavy(text: str) -> bool:
    return len(text) > 450 or bool(HEAVY.search(text))


# ── tools ──────────────────────────────────────────────────────────────────────────────────────────────
ALWAYS = {"get_time", "weather", "reminder_set", "list_show", "list_add", "memory_save", "memory_search",
          "protocol_run", "system_status", "notify", "app_launch", "standby", "news_headlines", "hud_display",
          "web_search", "web_fetch", "calendar_list", "gmail_search"}
STOP = set("a an the to of for and or in on at by with from is are be it this that you your my me i please can "
           "what whats what's how when where who which do does did will would should could get set show tell".split())

LOCAL_WEB = [
    {"name": "web_search", "description": "Search the web (DuckDuckGo). Returns titles, links and snippets. Use for "
     "anything current: news, prices, scores, facts you aren't sure of.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "web_fetch", "description": "Read a web page as plain text (first ~8000 characters).",
     "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
]
HAND_TO_CLAUDE = {
    "name": "hand_to_claude",
    "description": "Hand this request to Claude, the large cloud model, when it needs heavy lifting you can't do "
                   "well: deep research, long or careful writing, coding, detailed analysis or comparison, complex "
                   "multi-step reasoning, or reading long documents. Don't use it for everyday requests.",
    "input_schema": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9]+", s.lower().replace("_", " ")) if w not in STOP and len(w) > 2}


def select_tools(specs: list[dict], query: str, limit: int) -> list[dict]:
    """The tools most relevant to this step (small models choose badly from 100 tools). limit 0 = all."""
    if not limit or len(specs) <= limit:
        return specs
    q = _words(query)
    scored = []
    for t in specs:
        name_w = _words(t["name"])
        desc_w = _words(t.get("description", "")[:400])
        score = 3 * len(q & name_w) + len(q & desc_w) + (100 if t["name"] in ALWAYS else 0)
        scored.append((score, t["name"], t))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [t for _, _, t in scored[:limit]]


def to_ollama_tools(specs: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", "")[:1024],
                                              "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}
            for t in specs]


# ── history conversion (Edwin stores Claude-format messages; both models share one conversation) ──────
def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            out.append(b.get("text", ""))
        elif b.get("type") == "web_search_tool_result":
            res = b.get("content") or []
            if isinstance(res, list):
                out.append("Web results: " + "; ".join(f"{r.get('title', '')} ({r.get('url', '')})" for r in res[:5]
                                                       if isinstance(r, dict)))
    return "\n".join(x for x in out if x)


def _recent_text(msgs: list[dict]) -> str:
    out = []
    for m in msgs:
        c = m.get("content")
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    rc = b.get("content")
                    out.append((rc if isinstance(rc, str) else _text_of(rc))[:600])
                elif isinstance(b, dict) and b.get("type") == "tool_use":
                    out.append(b.get("name", ""))
        out.append(_text_of(c)[:600])
    return " ".join(out)


def to_ollama_messages(history: list[dict], vision: bool) -> list[dict]:
    msgs: list[dict] = []
    names: dict[str, str] = {}
    for m in history:
        c = m.get("content")
        if m["role"] == "assistant":
            calls = []
            for b in c if isinstance(c, list) else []:
                if b.get("type") == "tool_use":
                    names[b["id"]] = b["name"]
                    calls.append({"function": {"name": b["name"], "arguments": b.get("input") or {}}})
            msg = {"role": "assistant", "content": _text_of(c)}
            if calls:
                msg["tool_calls"] = calls
            if msg["content"] or calls:
                msgs.append(msg)
            continue
        if isinstance(c, str):
            msgs.append({"role": "user", "content": c})
            continue
        images, texts = [], []
        for b in c or []:
            t = b.get("type")
            if t == "tool_result":
                rc = b.get("content")
                body = rc if isinstance(rc, str) else _text_of(rc)
                msgs.append({"role": "tool", "content": ("ERROR: " if b.get("is_error") else "") + (body or "(no output)")[:12000],
                             "tool_name": names.get(b.get("tool_use_id"), "")})
            elif t == "text":
                texts.append(b.get("text", ""))
            elif t == "image":
                src = b.get("source") or {}
                if vision and src.get("type") == "base64":
                    images.append(src.get("data"))
                else:
                    texts.append("[image attached — this local model can't see images]")
        if texts or images:
            msg = {"role": "user", "content": "\n".join(texts)}
            if images:
                msg["images"] = images
            msgs.append(msg)
    return msgs


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════
class LocalAI:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self._caps: dict[str, list[str]] = {}
        self.last_error = ""

    # ── settings ──
    @property
    def s(self):
        return self.edwin.settings

    @property
    def mode(self) -> str:
        return (self.s.local_mode or "off").lower()

    @property
    def base(self) -> str:
        u = (self.s.ollama_url or "http://localhost:11434").strip().rstrip("/")
        return u if u.startswith("http") else "http://" + u

    def configured(self) -> bool:
        return self.mode != "off" and bool(self.s.local_model)

    def handles_everything(self) -> bool:
        """Edwin can work with no Anthropic key at all."""
        return self.configured() and self.mode in ("local", "smart", "fallback")

    def route(self, text: str, *, deep: bool, images: list | None, focus: str | None) -> str:
        """'local' or 'claude' for one user turn."""
        if not self.configured() or self.mode == "helpers":
            return "claude"
        if self.mode == "local" or not self.s.anthropic_api_key:
            return "local"
        if self.mode == "fallback":
            return "claude"
        # smart
        if deep or focus or is_heavy(text):
            return "claude"
        if images and not self.vision(self.s.local_model):
            return "claude"
        return "local"

    def can_fallback(self) -> bool:
        return self.configured() and self.mode in ("smart", "fallback", "local")

    def vision(self, model: str) -> bool:
        return "vision" in self._caps.get(model, [])

    # ── Ollama HTTP API ──
    async def _get(self, path: str, timeout: float = 10) -> dict:
        r = await self.edwin.http.get(self.base + path, timeout=timeout)
        r.raise_for_status()
        return r.json()

    async def _post(self, path: str, body: dict, timeout: float = 30) -> dict:
        r = await self.edwin.http.post(self.base + path, json=body, timeout=timeout)
        if r.status_code >= 400:
            raise RuntimeError(f"Ollama {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else {}

    async def status(self) -> dict:
        try:
            v = await self._get("/api/version", 5)
        except Exception as ex:
            self.last_error = str(ex)
            return {"ok": False, "url": self.base, "error": f"Can't reach Ollama at {self.base} ({type(ex).__name__}). "
                    "Is it installed and running, and listening on the network (OLLAMA_HOST=0.0.0.0)?"}
        tags = await self._get("/api/tags")
        try:
            ps = await self._get("/api/ps")
        except Exception:
            ps = {"models": []}
        models = [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1),
                   "params": (m.get("details") or {}).get("parameter_size", ""),
                   "quant": (m.get("details") or {}).get("quantization_level", "")} for m in tags.get("models", [])]
        return {"ok": True, "url": self.base, "version": v.get("version"), "models": models,
                "loaded": [m.get("name") for m in ps.get("models", [])]}

    async def capabilities(self, model: str) -> list[str]:
        if model in self._caps:
            return self._caps[model]
        try:
            d = await self._post("/api/show", {"model": model})
            caps = d.get("capabilities") or []
        except Exception:
            caps = []
        self._caps[model] = caps
        return caps

    async def pull(self, model: str, on_progress: Callable[[dict], Awaitable[None]] | None = None) -> None:
        async with self.edwin.http.stream("POST", self.base + "/api/pull", json={"model": model, "stream": True},
                                          timeout=None) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Ollama {r.status_code}: {(await r.aread())[:300]!r}")
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                ev = json.loads(line)
                if ev.get("error"):
                    raise RuntimeError(ev["error"])
                if on_progress:
                    await on_progress(ev)

    async def delete(self, model: str) -> None:
        r = await self.edwin.http.request("DELETE", self.base + "/api/delete", json={"model": model}, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Ollama {r.status_code}: {r.text[:200]}")

    async def chat(self, model: str, messages: list[dict], tools: list[dict] | None = None,
                   on_delta: Callable[[str], Awaitable[None]] | None = None, max_tokens: int = 0) -> dict:
        """Streamed chat. Returns {"content", "tool_calls", "prompt_tokens", "output_tokens"}."""
        body: dict[str, Any] = {"model": model, "messages": messages, "stream": True,
                                "keep_alive": self.s.local_keep_alive or "30m",
                                "options": {"num_ctx": int(self.s.local_num_ctx or 16384), "temperature": 0.5}}
        if max_tokens:
            body["options"]["num_predict"] = max_tokens
        if tools:
            body["tools"] = tools
        caps = await self.capabilities(model)
        if "thinking" in caps:
            body["think"] = bool(self.s.local_think)          # off = much faster replies
        content, calls, usage = [], [], {"prompt_tokens": 0, "output_tokens": 0}
        async with self.edwin.http.stream("POST", self.base + "/api/chat", json=body, timeout=None) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Ollama {r.status_code}: {(await r.aread())[:400]!r}")
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                ev = json.loads(line)
                if ev.get("error"):
                    raise RuntimeError(f"Ollama: {ev['error']}")
                m = ev.get("message") or {}
                if m.get("content"):
                    content.append(m["content"])
                    if on_delta:
                        await on_delta(m["content"])
                for tc in m.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = {}
                    calls.append({"name": fn.get("name", ""), "input": args})
                if ev.get("done"):
                    usage = {"prompt_tokens": ev.get("prompt_eval_count", 0), "output_tokens": ev.get("eval_count", 0)}
        return {"content": "".join(content), "tool_calls": calls, **usage}

    async def quick(self, prompt: str, system: str = "", max_tokens: int = 1500) -> str:
        model = self.s.local_helper_model or self.s.local_model
        out = await self.chat(model, [{"role": "system", "content": system or "You are a precise assistant. Reply with only what is asked."},
                                      {"role": "user", "content": prompt}], max_tokens=max_tokens)
        self._record(model, out)
        return re.sub(r"(?s)<think>.*?</think>", "", out["content"]).strip()

    def _record(self, model: str, out: dict) -> None:
        self.edwin.db.insert(
            "INSERT INTO usage(ts,model,input,output,cache_read,cache_write,web_searches,cost) VALUES(?,?,?,?,?,?,?,?)",
            (time.time(), f"ollama:{model}", out.get("prompt_tokens", 0), out.get("output_tokens", 0), 0, 0, 0, 0.0))

    # ── local web tools ──
    async def web_search(self, query: str) -> str:
        r = await self.edwin.http.post("https://html.duckduckgo.com/html/", data={"q": query}, timeout=20,
                                       headers={"User-Agent": "Mozilla/5.0 (Edwin assistant)"})
        page = r.text
        out = []
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                             page, re.S):
            url = _html.unescape(m.group(1))
            if "uddg=" in url:
                import urllib.parse
                url = urllib.parse.unquote(url.split("uddg=", 1)[1].split("&", 1)[0])
            title = re.sub(r"<[^>]+>", "", _html.unescape(m.group(2))).strip()
            snip = re.sub(r"<[^>]+>", "", _html.unescape(m.group(3))).strip()
            out.append(f"- {title} — {url}\n  {snip}")
            if len(out) >= 6:
                break
        if not out:   # second chance: DuckDuckGo's lite page has simpler markup
            r = await self.edwin.http.post("https://lite.duckduckgo.com/lite/", data={"q": query}, timeout=20,
                                           headers={"User-Agent": "Mozilla/5.0 (Edwin assistant)"})
            links = re.findall(r"<a[^>]+href=\"([^\"]+)\"[^>]*class=['\"]result-link['\"][^>]*>(.*?)</a>", r.text, re.S)
            snips = re.findall(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", r.text, re.S)
            for i, (url, title) in enumerate(links[:6]):
                snip = re.sub(r"<[^>]+>", "", _html.unescape(snips[i])).strip() if i < len(snips) else ""
                out.append(f"- {re.sub(r'<[^>]+>', '', _html.unescape(title)).strip()} — {_html.unescape(url)}\n  {snip}")
        return "\n".join(out) or "No results (try web_fetch on a specific site, or the news/weather tools)."

    async def web_fetch(self, url: str) -> str:
        r = await self.edwin.http.get(url, timeout=25, follow_redirects=True,
                                      headers={"User-Agent": "Mozilla/5.0 (Edwin assistant)"})
        t = r.text
        if "html" in r.headers.get("content-type", "") or t.lstrip().startswith("<"):
            t = re.sub(r"(?is)<(script|style|nav|footer|header|noscript).*?</\1>", " ", t)
            t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
        return re.sub(r"\s+", " ", t).strip()[:8000] or "(empty page)"

    # ── the local agent loop ──
    async def run_turn(self, *, sid: str, history: list[dict], person: "Person", ctx: "ToolContext", turn_id: str,
                       on_text, internal: bool, allow_escalate: bool, note: str = "") -> Any:
        """Run one turn on the local model. Returns the final text, or ESCALATE to hand the turn to Claude."""
        from . import prompts
        e, s, hub = self.edwin, self.s, self.edwin.hub
        model = s.local_model
        caps = await self.capabilities(model)
        tool_ok = not caps or "tools" in caps
        all_specs = [t for t in e.tools.specs_for(person)] + LOCAL_WEB
        if sid.startswith("tmp-"):
            all_specs = [t for t in all_specs if t["name"] != "memory_save"]
        system = (prompts.build_static_system(s) + "\n\n" + e.dynamic_context(person, sid) +
                  "\n\n# Running locally\nYou are running on the user's own server. Answer directly and briefly; call "
                  "tools whenever they help (weather, calendar, news, system status, protocols…). After a protocol_run "
                  "result, carry out every step with your tools before answering. Never invent tool results."
                  + ("\nIf a request needs heavy lifting (deep research, long writing, coding, careful analysis), call "
                     "hand_to_claude instead of attempting it." if allow_escalate else ""))
        final: list[str] = []
        if note:
            await hub.emit({"type": "delta", "turn": turn_id, "text": note + "\n\n"}, session_id=sid)
        await hub.emit({"type": "model", "turn": turn_id, "name": f"Local · {model}"}, session_id=sid)
        turn_text = _text_of(history[-1]["content"]) if history else ""
        limit = int(s.local_max_tools or 0)
        for step in range(10):
            # choose tools from the request plus anything this turn has produced (protocol steps, results)
            recent = _recent_text(history[-6:])
            specs = select_tools(all_specs, turn_text + " " + recent, limit) if tool_ok else []
            if allow_escalate and tool_ok:
                specs = specs + [HAND_TO_CLAUDE]
            msgs = [{"role": "system", "content": system}] + to_ollama_messages(history, "vision" in caps)
            buf: list[str] = []

            async def delta(t: str):
                buf.append(t)
                joined = "".join(buf)
                if "<think>" in joined and "</think>" not in joined:
                    return            # hide inline reasoning from models that think out loud
                await hub.emit({"type": "delta", "turn": turn_id, "text": t}, session_id=sid)
                if on_text:
                    await on_text(t)
            out = await self.chat(model, msgs, to_ollama_tools(specs) if specs else None, on_delta=delta)
            self._record(model, out)
            text = re.sub(r"(?s)<think>.*?</think>", "", out["content"]).strip()
            calls = [c for c in out["tool_calls"] if c["name"]]
            if any(c["name"] == "hand_to_claude" for c in calls):
                log.info("local model handed the turn to Claude: %s", next(c for c in calls if c["name"] == "hand_to_claude")["input"])
                return ESCALATE
            content: list[dict] = []
            if text:
                content.append({"type": "text", "text": text})
                final.append(text)
            uses = [{"type": "tool_use", "id": "toolu_loc_" + uuid.uuid4().hex[:16], "name": c["name"], "input": c["input"]}
                    for c in calls]
            content += uses
            if not content:
                content = [{"type": "text", "text": "(no reply)"}]
            history.append({"role": "assistant", "content": content})
            e.sessions.append(sid, "assistant", content, speaker=s.assistant_name)
            if not uses:
                break
            results = []
            normal = [u for u in uses if u["name"] not in ("web_search", "web_fetch")]
            if normal:
                results += await e.agent._run_tools(normal, ctx, turn_id)
            for u in uses:
                if u["name"] in ("web_search", "web_fetch"):
                    await hub.emit({"type": "tool_running", "turn": turn_id, "id": u["id"], "name": u["name"],
                                    "input": u["input"]}, session_id=sid)
                    try:
                        res = await (self.web_search(u["input"].get("query", "")) if u["name"] == "web_search"
                                     else self.web_fetch(u["input"].get("url", "")))
                        err = False
                    except Exception as ex:
                        res, err = f"{u['name']} failed: {ex}", True
                    await hub.emit({"type": "tool_result", "turn": turn_id, "id": u["id"], "name": u["name"],
                                    "is_error": err, "preview": res[:600]}, session_id=sid)
                    results.append({"type": "tool_result", "tool_use_id": u["id"], "content": res, **({"is_error": True} if err else {})})
            history.append({"role": "user", "content": results})
            e.sessions.append(sid, "user", results, speaker="tools")
            await hub.emit({"type": "delta", "turn": turn_id, "text": "\n\n"}, session_id=sid)
        else:
            final.append("\n(I stopped after many steps; tell me to carry on if needed.)")
        return "\n".join(final).strip()
