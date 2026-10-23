"""End-to-end: Edwin server + websocket + agent loop against the mock Anthropic API.

Run:  python -m pytest -q tests   (or python tests/test_e2e.py)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import socket as _s
_sock = _s.socket(); _sock.bind(("127.0.0.1", 0)); PORT = _sock.getsockname()[1]; _sock.close()


def _start_mock():
    import uvicorn
    from mock_anthropic import app
    t = threading.Thread(target=lambda: uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="error"), daemon=True)
    t.start()
    time.sleep(1.2)


def test_full_turn():
    data = tempfile.mkdtemp()
    os.environ.update({"EDWIN_DATA_DIR": data, "ANTHROPIC_API_KEY": "sk-test", "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{PORT}",
                       "EDWIN_STT_PROVIDER": "browser", "EDWIN_SPEAKER_ID": "false", "EDWIN_TTS_PROVIDER": "browser",
                       "EDWIN_PRESENCE_LAN_SCAN": "false", "EDWIN_FOLLOW_UP_SECONDS": "0"})
    _start_mock()
    from fastapi.testclient import TestClient
    from edwin.config import load_settings
    s = load_settings()
    from edwin.server import app
    import mock_anthropic
    with TestClient(app) as c:
        with c.websocket_connect(f"/ws?token={s.auth_token}") as ws:
            assert ws.receive_json()["type"] == "welcome"
            ws.send_json({"type": "hello", "session": "t1", "voice_out": True, "speak_typed": True})
            ws.send_json({"type": "chat", "text": "what time is it?"})
            events = []
            deadline = time.time() + 30
            while time.time() < deadline:
                m = ws.receive_json()
                events.append(m)
                if m["type"] == "turn_end":
                    break
            types = [e["type"] for e in events]
            print(types)
            assert "tool_start" in types and "tool_running" in types and "tool_result" in types
            end = events[-1]
            assert end["type"] == "turn_end" and "fine evening" in end["text"], end
            # speech: browser TTS fallback gets only the spoken part (before ---)
            spoken = " ".join(e["text"] for e in events if e["type"] == "speak_text")
            assert "fine evening" in spoken and "Source" not in spoken, spoken
            # the second API call must replay server-tool + thinking blocks verbatim and include our tool_result
            second = [x for x in mock_anthropic.CALLS if x.get("stream")][-1]
            asst = second["messages"][-2]
            kinds = [b["type"] for b in asst["content"]]
            assert kinds == ["thinking", "text", "server_tool_use", "web_search_tool_result", "tool_use"], kinds
            assert asst["content"][0]["signature"] == "sig123"
            assert second["messages"][-1]["content"][0]["type"] == "tool_result"
            assert second["output_config"] == {"effort": "medium"}
            assert any(t.get("type") == "web_search_20260318" for t in second["tools"])

            # ── voice: wake word required in wake mode ──
            import base64
            import numpy as np
            silence = base64.b64encode((np.zeros(16000, dtype="<i2")).tobytes()).decode()

            def collect(until, limit=15):
                out, end = [], time.time() + limit
                while time.time() < end:
                    m = ws.receive_json()
                    out.append(m)
                    if m["type"] in until:
                        return out
                return out
            time.sleep(2.5)  # let the follow-up window close
            ws.send_json({"type": "audio", "pcm16": silence, "mode": "wake", "text_hint": "just chatting about dinner"})
            ev = collect({"heard"})
            assert ev[-1]["type"] == "heard"
            ws.send_json({"type": "audio", "pcm16": silence, "mode": "wake", "text_hint": "Edwin, what time is it?"})
            ev = collect({"turn_end"}, 30)
            starts = [m for m in ev if m["type"] == "turn_start"]
            assert starts and starts[0]["source"] == "voice" and starts[0]["text"] == "what time is it", starts
            # ── meeting mode writes a transcript, then summarises ──
            ws.send_json({"type": "audio", "pcm16": silence, "mode": "meeting", "text_hint": "We agreed to ship Friday."})
            ev = collect({"meeting_line"})
            assert ev[-1]["type"] == "meeting_line"
            files = list(Path(data, "workspace", "meetings").glob("*.md"))
            assert files and "ship Friday" in files[0].read_text()
            ws.send_json({"type": "meeting_end"})
            ev = collect({"turn_end"}, 30)
            assert any(m["type"] == "turn_start" and "meeting summary" in m["text"] for m in ev)
            print("VOICE + MEETING OK")
        # history persisted & readable
        msgs = c.get("/api/sessions/t1/messages", headers={"Authorization": f"Bearer {s.auth_token}"}).json()["messages"]
        assert msgs[0]["role"] == "user" and msgs[-1]["role"] == "assistant"
        # usage recorded
        st = c.get("/api/state", headers={"Authorization": f"Bearer {s.auth_token}"}).json()
        assert st["usage"]["cost_today"] > 0
        print("E2E OK")


if __name__ == "__main__":
    test_full_turn()
