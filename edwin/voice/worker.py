"""Crash isolation for native voice engines.

Whisper (CTranslate2) and the voiceprint engine (sherpa-onnx / ONNX Runtime) are native code. If one of them
hits an access violation (Windows exit code 3221225477 / 0xC0000005), it would take the whole Edwin process
down. So each engine runs in its own small worker process: if it crashes, Edwin keeps running, restarts the
worker (falling back to CPU for Whisper), and after repeated crashes disables that engine and uses the
browser's speech recognition / single-user voice mode instead.
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

log = logging.getLogger("edwin.voice.worker")
CTX = mp.get_context("spawn")


# ── child side ──────────────────────────────────────────────────────
def _serve(kind: str, cfg: dict, conn) -> None:
    import faulthandler
    crash_log = Path(cfg["data_path"]) / "crash.log"
    fh = open(crash_log, "a", buffering=1)
    fh.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {kind} worker started ===\n")
    faulthandler.enable(file=fh, all_threads=True)
    engine = None
    try:
        if kind == "stt":
            from .stt import STT
            engine = STT(SimpleNamespace(whisper_model=cfg["whisper_model"], whisper_device=cfg["whisper_device"],
                                         data_path=Path(cfg["data_path"])))
        else:
            from .speaker import SpeakerEngine
            engine = SpeakerEngine(Path(cfg["data_path"]) / "models")
    except Exception as ex:
        conn.send(("error", f"{type(ex).__name__}: {ex}"))
        return
    while True:
        try:
            op, args = conn.recv()
        except (EOFError, OSError):
            return
        try:
            if op == "warm":
                ok = engine.warm() if kind == "stt" else engine.ready()
                conn.send(("ok", {"ok": ok, "error": engine.error,
                                  "backend": getattr(engine, "backend", ""), "available": getattr(engine, "available", ok)}))
            elif op == "transcribe":
                conn.send(("ok", engine.transcribe(*args)))
            elif op == "embed":
                conn.send(("ok", (engine.embed(*args), engine.backend)))
            elif op == "quit":
                return
            elif op == "__crash_for_test__":
                import ctypes
                ctypes.string_at(0)  # genuine access violation, to prove isolation works
            else:
                conn.send(("error", f"unknown op {op}"))
        except Exception as ex:
            conn.send(("error", f"{type(ex).__name__}: {ex}\n{traceback.format_exc()[-1500:]}"))


# ── parent side ─────────────────────────────────────────────────────
class WorkerCrashed(RuntimeError):
    pass


class EngineWorker:
    MAX_CRASHES = 3

    def __init__(self, kind: str, cfg_fn):
        self.kind = kind
        self.cfg_fn = cfg_fn            # returns dict(whisper_model, whisper_device, data_path)
        self.proc = None
        self.conn = None
        self.lock = threading.Lock()
        self.crashes: list[float] = []
        self.disabled = False
        self.force_cpu = False
        self.last_error = ""

    def _start(self) -> None:
        cfg = dict(self.cfg_fn())
        if self.force_cpu:
            cfg["whisper_device"] = "cpu"
        parent, child = CTX.Pipe()
        self.proc = CTX.Process(target=_serve, args=(self.kind, cfg, child), daemon=True, name=f"edwin-{self.kind}")
        self.proc.start()
        child.close()
        self.conn = parent

    def _crashed(self, where: str) -> None:
        code = self.proc.exitcode if self.proc else None
        now = time.time()
        self.crashes = [t for t in self.crashes if now - t < 900] + [now]
        hexcode = f" (0x{code & 0xFFFFFFFF:08X})" if isinstance(code, int) and code not in (None, 0) else ""
        self.last_error = f"{self.kind} engine crashed during {where}, exit code {code}{hexcode}"
        log.error("%s — see data/crash.log", self.last_error)
        if self.kind == "stt" and not self.force_cpu:
            self.force_cpu = True          # most native crashes here are GPU/driver related
        if len(self.crashes) >= self.MAX_CRASHES:
            self.disabled = True
            log.error("%s engine disabled after %d crashes", self.kind, len(self.crashes))
        self.proc = None
        self.conn = None

    def call(self, op: str, *args, timeout: float = 180):
        if self.disabled:
            raise WorkerCrashed(self.last_error or f"{self.kind} engine disabled")
        with self.lock:
            for attempt in range(2):
                if self.proc is None or not self.proc.is_alive():
                    if self.proc is not None:
                        self._crashed("idle")
                        if self.disabled:
                            break
                    self._start()
                try:
                    self.conn.send((op, args))
                    if not self.conn.poll(timeout):
                        self.proc.kill()
                        self.proc.join(5)
                        self._crashed(f"{op} (timed out)")
                        continue
                    status, val = self.conn.recv()
                except (EOFError, OSError, BrokenPipeError):
                    self.proc.join(5)
                    self._crashed(op)
                    if self.disabled:
                        break
                    continue
                if status == "error":
                    raise RuntimeError(val)
                return val
        raise WorkerCrashed(self.last_error or f"{self.kind} engine unavailable")

    def stop(self) -> None:
        try:
            if self.conn:
                self.conn.send(("quit", ()))
            if self.proc:
                self.proc.join(3)
                if self.proc.is_alive():
                    self.proc.kill()
        except Exception:
            pass


class IsolatedSTT:
    """Drop-in for voice.stt.STT that runs Whisper in a worker process."""

    def __init__(self, settings):
        self.settings = settings
        self.available = True
        self.error = ""
        self.worker = EngineWorker("stt", lambda: {"whisper_model": self.settings.whisper_model,
                                                   "whisper_device": self.settings.whisper_device,
                                                   "data_path": str(self.settings.data_path)})

    def warm(self) -> bool:
        try:
            r = self.worker.call("warm", timeout=900)   # first run downloads the model
            self.available = bool(r.get("available", r.get("ok")))
            self.error = r.get("error", "")
            return self.available
        except Exception as ex:
            self.available = False
            self.error = f"{ex} — using your browser's speech recognition instead"
            return False

    def transcribe(self, audio, hint_words=None, language: str | None = None) -> str:
        try:
            if language:
                return self.worker.call("transcribe", audio, hint_words or [], language, timeout=120)
            return self.worker.call("transcribe", audio, hint_words or [], timeout=120)
        except WorkerCrashed as ex:
            if self.worker.disabled:
                self.available = False
                self.error = f"{ex} — using your browser's speech recognition instead"
            raise


class IsolatedSpeaker:
    """Wraps voice.speaker.SpeakerEngine so embedding runs in a worker process; matching stays here."""

    def __init__(self, engine, settings):
        self.engine = engine
        self.worker = EngineWorker("speaker", lambda: {"whisper_model": "", "whisper_device": "cpu",
                                                       "data_path": str(settings.data_path)})

    def ready(self) -> bool:
        try:
            r = self.worker.call("warm", timeout=300)
            self.engine.backend = r.get("backend") or self.engine.backend
            self.engine.error = r.get("error", "")
            return bool(r.get("ok"))
        except Exception as ex:
            self.engine.backend = "disabled"
            self.engine.error = str(ex)
            return False

    def embed(self, audio):
        try:
            emb, backend = self.worker.call("embed", audio, timeout=60)
            self.engine.backend = backend
            return emb
        except WorkerCrashed as ex:
            self.engine.error = str(ex)
            if self.worker.disabled:
                self.engine.backend = "disabled"
            return None
