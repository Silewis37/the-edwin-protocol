"""Speaker recognition ("who is talking?") using voiceprint embeddings.

Engine: sherpa-onnx with the WeSpeaker ResNet34 model (trained on VoxCeleb, ~26 MB, runs offline
on CPU in a few milliseconds). Each enrolled person gets a voiceprint = the normalised mean of
their sample embeddings; we also keep individual samples (up to 30) so recognition copes with
different moods, distances and microphones.

If sherpa-onnx isn't installed, a basic spectral fallback is used (far less accurate — the HUD
says so).
"""
from __future__ import annotations

import logging
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .audio import SR, trim_silence

log = logging.getLogger("edwin.speaker")

MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
             "wespeaker_en_voxceleb_resnet34_LM.onnx")
MODEL_NAME = "wespeaker_en_voxceleb_resnet34_LM.onnx"
MAX_SAMPLES = 30
MIN_SECONDS = 0.8


@dataclass
class Match:
    person_id: int | None
    name: str
    score: float
    runner_up: float
    accepted: bool
    scores: dict


class SpeakerEngine:
    def __init__(self, models_dir: Path):
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._extractor = None
        self._lock = threading.Lock()
        self.backend = "uninitialised"
        self.error = ""

    # ── model ───────────────────────────────────────────────────────
    def _ensure(self) -> None:
        if self._extractor is not None or self.backend == "basic":
            return
        with self._lock:
            if self._extractor is not None:
                return
            try:
                import sherpa_onnx  # type: ignore
            except Exception:
                self.backend = "basic"
                self.error = "sherpa-onnx not installed — using basic voice matching (less accurate)"
                log.warning(self.error)
                return
            path = self.models_dir / MODEL_NAME
            if not path.exists():
                log.info("downloading speaker model (26 MB)…")
                tmp = path.with_suffix(".part")
                urllib.request.urlretrieve(MODEL_URL, tmp)
                tmp.rename(path)
            cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(path), num_threads=2)
            if not cfg.validate():
                raise RuntimeError("invalid speaker model config")
            self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
            self.backend = "wespeaker-resnet34"

    def ready(self) -> bool:
        try:
            self._ensure()
            return True
        except Exception as ex:
            self.error = str(ex)
            return False

    # ── embeddings ──────────────────────────────────────────────────
    def embed(self, audio: np.ndarray) -> np.ndarray | None:
        """16 kHz mono float32 → unit-length voiceprint vector (None if too short)."""
        x = trim_silence(audio)
        if len(x) < MIN_SECONDS * SR:
            return None
        self._ensure()
        if self._extractor is not None:
            with self._lock:
                stream = self._extractor.create_stream()
                stream.accept_waveform(SR, x.astype(np.float32))
                stream.input_finished()
                v = np.array(self._extractor.compute(stream), dtype=np.float32)
        else:
            v = _basic_embedding(x)
        n = np.linalg.norm(v)
        return v / n if n > 0 else None

    # ── profiles ────────────────────────────────────────────────────
    @staticmethod
    def build_profile(samples: list[np.ndarray]) -> np.ndarray:
        m = np.mean(np.stack(samples), axis=0)
        return m / (np.linalg.norm(m) + 1e-9)

    def identify(self, emb: np.ndarray, people: list[dict], threshold: float) -> Match:
        """people: rows with id, name, embedding (bytes), samples (bytes)."""
        scores: dict[str, float] = {}
        best: tuple[float, dict | None] = (-1.0, None)
        for p in people:
            if not p.get("embedding"):
                continue
            prof = np.frombuffer(p["embedding"], dtype=np.float32)
            if prof.shape != emb.shape:
                continue  # enrolled with another backend
            s_mean = float(prof @ emb)
            s_best = s_mean
            if p.get("samples"):
                smp = np.frombuffer(p["samples"], dtype=np.float32).reshape(-1, emb.shape[0])
                top = np.sort(smp @ emb)[-3:]
                s_best = max(s_mean, float(top.mean()))
            score = 0.6 * s_mean + 0.4 * s_best
            scores[p["name"]] = round(score, 3)
            if score > best[0]:
                best = (score, p)
        ranked = sorted(scores.values(), reverse=True)
        runner = ranked[1] if len(ranked) > 1 else -1.0
        score, p = best
        accepted = p is not None and score >= threshold and (score - runner) >= 0.04
        return Match(person_id=p["id"] if p and accepted else None,
                     name=p["name"] if p and accepted else "Guest",
                     score=max(score, 0.0), runner_up=runner, accepted=accepted, scores=scores)


def pack(arr: np.ndarray) -> bytes:
    return np.ascontiguousarray(arr, dtype=np.float32).tobytes()


def unpack_samples(blob: bytes | None, dim: int) -> list[np.ndarray]:
    if not blob:
        return []
    a = np.frombuffer(blob, dtype=np.float32).reshape(-1, dim)
    return [row.copy() for row in a]


def _basic_embedding(x: np.ndarray) -> np.ndarray:
    """Fallback: log-mel statistics (mean+std of 40 bands + deltas). Rough, but better than nothing."""
    n_fft, hop = 512, 160
    if len(x) < n_fft:
        x = np.pad(x, (0, n_fft - len(x)))
    frames = np.lib.stride_tricks.sliding_window_view(x, n_fft)[::hop] * np.hanning(n_fft)
    spec = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    mel = _mel_fb(40, n_fft, SR) @ spec.T
    lm = np.log(mel + 1e-8)
    lm -= lm.mean(axis=1, keepdims=True).mean()
    d = np.diff(lm, axis=1)
    return np.concatenate([lm.mean(1), lm.std(1), d.std(1)]).astype(np.float32)


def _mel_fb(n_mels: int, n_fft: int, sr: int) -> np.ndarray:
    def hz2mel(h): return 2595 * np.log10(1 + h / 700)
    def mel2hz(m): return 700 * (10 ** (m / 2595) - 1)
    pts = mel2hz(np.linspace(hz2mel(60), hz2mel(sr / 2 - 200), n_mels + 2))
    bins = np.floor((n_fft + 1) * pts / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(1, n_mels + 1):
        a, b, c = bins[i - 1], bins[i], bins[i + 1]
        if b > a:
            fb[i - 1, a:b] = (np.arange(a, b) - a) / (b - a)
        if c > b:
            fb[i - 1, b:c] = (c - np.arange(b, c)) / (c - b)
    return fb


ENROLL_PHRASES = [
    "Edwin, this is my voice. Please remember how I sound.",
    "Good morning Edwin, what's on my calendar today?",
    "Remind me to call the office at three in the afternoon.",
    "What's the weather looking like this weekend?",
    "The quick brown fox jumps over the lazy dog near the riverbank.",
    "Edwin, run the end of day protocol and give me a summary.",
]
