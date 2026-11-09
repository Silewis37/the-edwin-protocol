"""Speech-to-text with faster-whisper (runs on your machine; no audio leaves it)."""
from __future__ import annotations

import logging
import threading

import numpy as np

log = logging.getLogger("edwin.stt")


class STT:
    def __init__(self, settings):
        self.settings = settings
        self._model = None
        self._loaded_name = ""
        self._lock = threading.Lock()
        self.available = True
        self.error = ""

    def _load(self):
        name = self.settings.whisper_model
        if self._model is not None and self._loaded_name == name:
            return self._model
        with self._lock:
            if self._model is not None and self._loaded_name == name:
                return self._model
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                self.available = False
                self.error = "faster-whisper not installed — the HUD will use your browser's speech recognition"
                raise
            dev = self.settings.whisper_device
            if dev == "auto":
                try:
                    import ctranslate2
                    dev = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
                except Exception:
                    dev = "cpu"
            compute = "float16" if dev == "cuda" else "int8"
            log.info("loading whisper %s on %s (%s)…", name, dev, compute)
            self._model = WhisperModel(name, device=dev, compute_type=compute,
                                       download_root=str(self.settings.data_path / "models" / "whisper"))
            self._loaded_name = name
            return self._model

    def warm(self) -> bool:
        try:
            self._load()
            return True
        except Exception as ex:
            self.available = False
            self.error = self.error or str(ex)
            return False

    def transcribe(self, audio: np.ndarray, hint_words: list[str] | None = None, language: str | None = None) -> str:
        model = self._load()
        prompt = ", ".join(hint_words or ["Edwin"]) + "."
        lang = "en" if self.settings.whisper_model.endswith(".en") else None
        if language and language != "en":
            if self.settings.whisper_model.endswith(".en"):
                log.warning("whisper model %s only understands English; use small or large-v3 for %s calls",
                            self.settings.whisper_model, language)
            else:
                lang = language
        segments, _info = model.transcribe(audio, language=lang, beam_size=1, best_of=1, temperature=0.0,
                                           initial_prompt=prompt, condition_on_previous_text=False,
                                           vad_filter=True, vad_parameters={"min_silence_duration_ms": 400})
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.8).strip()
        return clean_transcript(text)


HALLUCINATIONS = {"", "you", "thank you", "thanks for watching", "bye"}


def collapse_loops(text: str, keep: int = 2, at_least: int = 4) -> str:
    """Whisper sometimes gets stuck on noise and repeats a word or phrase dozens of times ("no no no no …").
    Any run of 1–8 words repeated `at_least` times in a row is cut back to `keep` copies."""
    words = text.split()
    if len(words) < at_least:
        return text
    out: list[str] = []
    i = 0
    norm = [w.lower().strip(".,!?;:\"'“”…") for w in words]
    while i < len(words):
        best = None
        for n in range(1, 9):
            if i + n * at_least > len(words):
                break
            unit = norm[i:i + n]
            k = 1
            while norm[i + k * n:i + (k + 1) * n] == unit:
                k += 1
            if k >= at_least and (best is None or k * n > best[0] * best[1]):
                best = (k, n)
        if best:
            k, n = best
            out.extend(words[i:i + n * keep])
            if out:
                out[-1] = out[-1].rstrip(",") + ("…" if not out[-1].endswith(("…", ".", "!", "?")) else "")
            i += k * n
        else:
            out.append(words[i])
            i += 1
    return " ".join(out)


def clean_transcript(text: str) -> str:
    text = collapse_loops((text or "").strip())
    once = collapse_loops(text, keep=1, at_least=2)             # "thank you thank you…" is still just noise
    if {text.lower().strip(" .!…"), once.lower().strip(" .!…")} & HALLUCINATIONS:   # Whisper on silence/noise
        return ""
    return text
