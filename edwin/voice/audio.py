"""Small audio helpers (pure numpy)."""
from __future__ import annotations

import base64
import io
import wave

import numpy as np

SR = 16000


def pcm16_b64_to_float(b64: str) -> np.ndarray:
    raw = base64.b64decode(b64)
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def wav_bytes_to_float(data: bytes) -> np.ndarray:
    """Decode a WAV (any rate, mono/stereo, 16-bit) to 16 kHz mono float32."""
    with wave.open(io.BytesIO(data)) as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        frames = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError("only 16-bit WAV supported")
    x = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return resample(x, sr, SR)


def decode_any(data: bytes) -> np.ndarray:
    """WAV via stdlib; other formats (ogg/opus voice notes, mp3) via soundfile or ffmpeg if available."""
    if data[:4] == b"RIFF":
        return wav_bytes_to_float(data)
    try:
        import soundfile as sf
        x, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        return resample(x.mean(axis=1), sr, SR)
    except Exception:
        pass
    import shutil
    import subprocess
    if shutil.which("ffmpeg"):
        p = subprocess.run(["ffmpeg", "-loglevel", "quiet", "-i", "pipe:0", "-f", "s16le", "-ac", "1",
                            "-ar", str(SR), "pipe:1"], input=data, capture_output=True, timeout=60)
        return np.frombuffer(p.stdout, dtype="<i2").astype(np.float32) / 32768.0
    raise ValueError("Unsupported audio format (install ffmpeg for voice notes)")


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32)
    n_out = int(round(len(x) * sr_out / sr_in))
    t_in = np.linspace(0, 1, len(x), endpoint=False)
    t_out = np.linspace(0, 1, n_out, endpoint=False)
    return np.interp(t_out, t_in, x).astype(np.float32)


def float_to_wav_bytes(x: np.ndarray, sr: int = SR) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def trim_silence(x: np.ndarray, sr: int = SR, thresh_db: float = -45.0) -> np.ndarray:
    """Remove leading/trailing silence using 20 ms frame energy."""
    if len(x) < sr // 10:
        return x
    hop = sr // 50
    n = len(x) // hop
    frames = x[: n * hop].reshape(n, hop)
    db = 10 * np.log10(np.mean(frames ** 2, axis=1) + 1e-10)
    loud = np.where(db > max(thresh_db, db.max() - 40))[0]
    if len(loud) == 0:
        return x[:0]
    a = max(0, (loud[0] - 3) * hop)
    b = min(len(x), (loud[-1] + 4) * hop)
    return x[a:b]


def rms_db(x: np.ndarray) -> float:
    return float(10 * np.log10(np.mean(x ** 2) + 1e-10)) if len(x) else -100.0
