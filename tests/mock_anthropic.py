"""A tiny fake of the Anthropic Messages streaming API, for offline end-to-end tests.

Scenario: first call → thinking + text + server web search (with results) + client tool_use(get_time).
Second call (after the tool_result) → final text with a display-only section.
"""
from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()
CALLS: list[dict] = []


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def stream(blocks: list[dict], stop: str):
    yield sse("message_start", {"type": "message_start", "message": {
        "id": "msg_mock", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 120, "output_tokens": 1}}})
    for i, b in enumerate(blocks):
        t = b["type"]
        if t == "text":
            yield sse("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
            for k in range(0, len(b["text"]), 7):
                yield sse("content_block_delta", {"type": "content_block_delta", "index": i,
                                                  "delta": {"type": "text_delta", "text": b["text"][k:k + 7]}})
        elif t == "thinking":
            yield sse("content_block_start", {"type": "content_block_start", "index": i,
                                              "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
            yield sse("content_block_delta", {"type": "content_block_delta", "index": i,
                                              "delta": {"type": "thinking_delta", "thinking": b["thinking"]}})
            yield sse("content_block_delta", {"type": "content_block_delta", "index": i,
                                              "delta": {"type": "signature_delta", "signature": "sig123"}})
        elif t in ("tool_use", "server_tool_use"):
            yield sse("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                "type": t, "id": b["id"], "name": b["name"], "input": {}}})
            yield sse("content_block_delta", {"type": "content_block_delta", "index": i,
                                              "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}})
        else:  # result blocks arrive whole
            yield sse("content_block_start", {"type": "content_block_start", "index": i, "content_block": b})
        yield sse("content_block_stop", {"type": "content_block_stop", "index": i})
    yield sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                "usage": {"output_tokens": 42, "server_tool_use": {"web_search_requests": 1}}})
    yield sse("message_stop", {"type": "message_stop"})


@app.post("/v1/messages")
async def messages(req: Request):
    body = await req.json()
    CALLS.append(body)
    last = body["messages"][-1]
    has_result = isinstance(last["content"], list) and any(c.get("type") == "tool_result" for c in last["content"])
    if not body.get("stream"):
        return JSONResponse({"id": "msg_q", "type": "message", "role": "assistant", "model": body["model"],
                             "content": [{"type": "text", "text": '["What about tomorrow?", "Any alerts?", "Track it"]'}],
                             "stop_reason": "end_turn", "stop_sequence": None,
                             "usage": {"input_tokens": 10, "output_tokens": 10}})
    if not has_result:
        blocks = [
            {"type": "thinking", "thinking": "User wants the time; also search."},
            {"type": "text", "text": "Checking that for you, sir."},
            {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "time now"}},
            {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                {"type": "web_search_result", "url": "https://time.is", "title": "Time.is", "encrypted_content": "abc",
                 "page_age": None}]},
            {"type": "tool_use", "id": "toolu_1", "name": "get_time", "input": {}},
        ]
        return StreamingResponse(stream(blocks, "tool_use"), media_type="text/event-stream")
    blocks = [{"type": "text", "text": "It's a fine evening, sir. The time is on screen. Anything else?\n---\n"
                                       "| Source | Value |\n|---|---|\n| Clock | now |"}]
    return StreamingResponse(stream(blocks, "end_turn"), media_type="text/event-stream")


@app.get("/v1/models")
async def models():
    return {"data": [{"id": "claude-sonnet-5-5", "type": "model", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"}],
            "has_more": False, "first_id": None, "last_id": None}
