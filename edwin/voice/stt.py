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
        # Whisper hallucinations on silence/noise
        if text.lower().strip(" .!") in {"", "you", "thank you", "thanks for watching", "bye"}:
            return ""
        return text
