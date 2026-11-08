"""Local AI (Ollama): routing, local tool loop, protocols, hand-off to Claude, fallback, local-only — fake Ollama."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin.app import Edwin  # noqa: E402
from edwin.config import update_settings  # noqa: E402
from edwin.local_llm import is_heavy, recommend, select_tools  # noqa: E402

SCRIPT: list = []          # queued replies from the fake model: ("text", "...") | ("tool", name, args)
SEEN: list = []            # tool names offered per chat call
SYSTEMS: list = []         # system prompts sent to the local model


def ollama(request: httpx.Request) -> httpx.Response:
    p = request.url.path
    if p == "/api/version":
        return httpx.Response(200, json={"version": "0.40.5"})
    if p == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "qwen3:30b", "size": 19e9, "details": {"parameter_size": "30.5B"}}]})
    if p == "/api/ps":
        return httpx.Response(200, json={"models": [{"name": "qwen3:30b", "size": 20e9, "size_vram": 15e9,
                                                     "context_length": 16384, "expires_at": "2026-11-07T23:30:00-05:00",
                                                     "details": {"parameter_size": "30.5B", "quantization_level": "Q4_K_M"}}]})
    if p == "/api/show":
        return httpx.Response(200, json={"capabilities": ["completion", "tools", "thinking"]})
    if p == "/api/chat":
        body = json.loads(request.content)
        assert body.get("think") is False, "thinking should be off by default"
        SEEN.append([t["function"]["name"] for t in body.get("tools") or []])
        SYSTEMS.append(body["messages"][0]["content"] if body["messages"][0]["role"] == "system" else "")
        kind = SCRIPT.pop(0) if SCRIPT else ("text", "ok")
        if kind[0] == "text":
            words = kind[1].split(" ")
            lines = [{"message": {"role": "assistant", "content": w + (" " if i < len(words) - 1 else "")}, "done": False}
                     for i, w in enumerate(words)]
        else:
            lines = [{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": kind[1], "arguments": kind[2]}}]}, "done": False}]
        lines.append({"message": {"role": "assistant", "content": ""}, "done": True, "prompt_eval_count": 900, "eval_count": 40,
                      "eval_duration": 2_000_000_000, "prompt_eval_duration": 500_000_000, "load_duration": 100_000_000})
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())
    if p == "/html/":
        return httpx.Response(200, text='<a class="result__a" href="https://example.com/a">Result A</a> <a class="result__snippet">Snippet A</a>')
    return httpx.Response(404, json={"error": p})


class Hub:
    def __init__(self): self.events = []
    async def emit(self, ev, **kw): self.events.append(ev)
    def broadcast_nowait(self, ev): self.events.append(ev)
    pending_confirmations = {}


async def main():
    # pure functions
    assert is_heavy("research the best heat pumps for my climate") and is_heavy("write me an essay about rome")
    assert not is_heavy("what's the weather?") and not is_heavy("run the morning protocol") and not is_heavy("situation report")
    assert recommend(64, 24)["main"] == "qwen3:30b" and recommend(16, 0)["main"] == "qwen3.5:4b" and recommend(8, 0)["main"] == "granite4:3b"
    specs = [{"name": f"tool_{i}", "description": "misc"} for i in range(60)] + [{"name": "weather", "description": "forecast"},
             {"name": "stock_quote", "description": "share price for a ticker"}]
    picked = [t["name"] for t in select_tools(specs, "what's the stock price of apple", 8)]
    assert "stock_quote" in picked and "weather" in picked and len(picked) == 8

    update_settings({"local_mode": "smart", "local_model": "qwen3:30b", "ollama_url": "http://ollama.test:11434",
                     "anthropic_api_key": "sk-test", "follow_up_suggestions": False})
    e = Edwin()
    e.http = httpx.AsyncClient(transport=httpx.MockTransport(ollama))
    e.hub = Hub()
    owner = e.people.owner()
    L = e.local

    async def no_title(*a, **k): pass
    e.agent._auto_title = no_title          # background chores would consume the scripted replies

    # routing
    assert L.route("what's the weather", deep=False, images=None, focus=None) == "local"
    assert L.route("research solar panels", deep=False, images=None, focus=None) == "claude"
    assert L.route("hello", deep=True, images=None, focus=None) == "claude"
    st = await L.status(); assert st["ok"] and st["models"][0]["name"] == "qwen3:30b"

    claude_calls = []

    async def fake_claude(params, sid, turn_id, on_text):
        claude_calls.append(params["model"])
        blk = SimpleNamespace(model_dump=lambda **k: {"type": "text", "text": "Claude here."})
        return SimpleNamespace(content=[blk], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))
    e.agent._stream_once = fake_claude

    # 1) everyday request answered locally with a tool
    SCRIPT[:] = [("tool", "get_time", {}), ("text", "It's just after noon, sir.")]
    out = await e.agent.respond("s1", "what time is it?", owner)
    assert out == "It's just after noon, sir.", out
    hist = e.sessions.load("s1")
    assert any(b.get("type") == "tool_use" and b["name"] == "get_time" for m in hist if m["role"] == "assistant" for b in m["content"])
    assert any(b.get("type") == "tool_result" for m in hist if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"])
    assert not claude_calls
    row = e.db.query("SELECT model, cost FROM usage ORDER BY id DESC LIMIT 1")[0]
    assert row["model"] == "ollama:qwen3:30b" and row["cost"] == 0
    assert "hand_to_claude" in SEEN[0], "smart mode lets the local model escalate"

    # 2) a protocol (diagnostics) runs locally across several tool calls
    SEEN.clear()
    SCRIPT[:] = [("tool", "protocol_run", {"name": "diagnostics"}), ("tool", "system_status", {}),
                 ("text", "All systems nominal.")]
    out = await e.agent.respond("s2", "run diagnostics", owner)
    print("diag:", repr(out), [len(x) for x in SEEN], "system_status" in (SEEN[1] if len(SEEN) > 1 else []), claude_calls)
    assert out == "All systems nominal." and "system_status" in SEEN[1] and not claude_calls

    # 3) local model hands a request to Claude
    SCRIPT[:] = [("tool", "hand_to_claude", {"reason": "needs careful analysis"})]
    out = await e.agent.respond("s3", "should I refinance my truck loan", owner)
    assert out == "Claude here." and len(claude_calls) == 1

    # 4) heavy request goes straight to Claude
    out = await e.agent.respond("s4", "research the best heat pumps for my climate", owner)
    assert out == "Claude here." and len(claude_calls) == 2

    # 5) fallback mode: Claude unreachable → local answers
    update_settings({"local_mode": "fallback"})
    import anthropic

    async def broken(params, sid, turn_id, on_text):
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    e.agent._stream_once = broken
    SCRIPT[:] = [("text", "Answering from the server.")]
    out = await e.agent.respond("s5", "how are you", owner)
    assert out == "Answering from the server.", out
    assert any("answering with my local model" in str(ev.get("text", "")) for ev in e.hub.events)

    # 6) local only, no Anthropic key at all, with local web search
    update_settings({"local_mode": "local", "anthropic_api_key": ""})
    SCRIPT[:] = [("tool", "web_search", {"query": "news"}), ("text", "Top story: Result A.")]
    out = await e.agent.respond("s6", "any news?", owner)
    assert out == "Top story: Result A.", out
    assert "hand_to_claude" not in SEEN[-1]

    # 7) helper chores use the local model
    SCRIPT[:] = [("text", "Morning plans")]
    assert await e.agent.quick("title?") == "Morning plans"

    # 8) honest identity: the local model is told it's the local model, not Claude
    sysmsg = SYSTEMS[-2]
    assert "powered by Claude" not in sysmsg and "qwen3:30b" in sysmsg and "NOT Claude" in sysmsg \
        and "local only (Claude is never used)" in sysmsg, sysmsg[:400]
    # every reply is labelled with the engine that wrote it (stored, and sent live)
    msgs = e.db.query("SELECT engine FROM messages WHERE session_id='s6' AND role='assistant'")
    assert msgs and all(m["engine"] == "Local · qwen3:30b" for m in msgs), msgs
    assert any(ev.get("type") == "model" and ev.get("engine") == "local" for ev in e.hub.events)
    from edwin import server
    server.edwin = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, client=("127.0.0.1", 1)),
                                 base_url="http://127.0.0.1:8750") as cl:
        hist = (await cl.get("/api/sessions/s6/messages")).json()["messages"]
        assert hist[-1]["engine"] == "Local · qwen3:30b"
        mon = (await cl.get("/api/local/monitor")).json()
    assert mon["status"]["ok"] and mon["mode"] == "local" and mon["running"][0]["gpu_pct"] == 75
    r0 = mon["requests"][0]
    assert r0["status"] == "ok" and r0["purpose"] == "helper" and r0["tok_s"] == 20.0 and r0["prompt_tokens"] == 900
    assert any(r.get("tool_calls") == ["web_search"] for r in mon["requests"])
    assert any("ollama qwen3:30b" in ln for ln in mon["edwin_log"]), mon["edwin_log"][-3:]
    assert "server_log" in mon and mon["avg_tok_s"] == 20.0
    print("local AI: all checks passed")

asyncio.run(main())
