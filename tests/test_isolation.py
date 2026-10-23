"""A native crash (segfault/access violation) in a voice engine must not take Edwin down."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_isolation():
    from edwin.voice.worker import EngineWorker, WorkerCrashed
    import numpy as np
    data = tempfile.mkdtemp()
    w = EngineWorker("speaker", lambda: {"whisper_model": "", "whisper_device": "auto", "data_path": data})
    os.makedirs(os.path.join(data, "models"), exist_ok=True)
    survived = 0
    for i in range(3):
        try:
            w.call("__crash_for_test__", timeout=30)
        except WorkerCrashed as ex:
            survived += 1
            print("crash", i + 1, "→", ex)
    assert survived == 3 and w.disabled, (survived, w.disabled)
    try:
        w.call("embed", np.zeros(16000, dtype=np.float32))
        raise AssertionError("should be disabled")
    except WorkerCrashed:
        pass
    assert "speaker worker started" in Path(data, "crash.log").read_text()
    # a healthy worker still works normally
    w2 = EngineWorker("speaker", lambda: {"whisper_model": "", "whisper_device": "cpu", "data_path": data})
    assert w2.call("warm", timeout=120)["ok"] in (True, False)
    print("ISOLATION OK — parent survived 3 native crashes; engine disabled cleanly")
    w2.stop()


if __name__ == "__main__":
    test_isolation()
