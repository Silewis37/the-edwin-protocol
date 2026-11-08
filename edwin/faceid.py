"""Face check for the password vault, using the webcam in the HUD.

OpenCV's YuNet (finds the face) + SFace (turns it into a 128-number face print) — small open models (~40 MB),
downloaded once from OpenCV's model zoo. Each person enrolls a few photos (webcam or uploaded pictures of them);
a check needs several webcam frames that all match and that aren't identical (a frozen image is refused).

Honest limit: a webcam (unlike Windows Hello's infrared camera) can be fooled by a good photo or video of the person.
Use Windows Hello where the computer has it; keep a vault PIN as the fallback.
"""
from __future__ import annotations

import base64
import logging
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.faceid")

MODELS = {
    "det": ("face_detection_yunet_2023mar.onnx",
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/"
            "face_detection_yunet_2023mar.onnx", 200_000),
    "rec": ("face_recognition_sface_2021dec.onnx",
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/"
            "face_recognition_sface_2021dec.onnx", 30_000_000),
}
MATCH = 0.42          # cosine similarity; OpenCV's suggested threshold is 0.363 — a bit stricter here


class FaceUnavailable(RuntimeError):
    pass


class FaceID:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self._det = self._rec = None
        self._lock = threading.Lock()

    @property
    def dir(self) -> Path:
        p = self.edwin.settings.data_path / "models" / "face"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def status(self) -> dict:
        try:
            import cv2  # noqa: F401
        except Exception:
            return {"ok": False, "reason": "opencv missing (pip install opencv-python-headless)"}
        have = all((self.dir / f).exists() and (self.dir / f).stat().st_size > mn for f, _, mn in MODELS.values())
        return {"ok": True, "models": have}

    async def ensure_models(self) -> None:
        for name, url, mn in MODELS.values():
            p = self.dir / name
            if p.exists() and p.stat().st_size > mn:
                continue
            log.info("downloading face model %s", name)
            r = await self.edwin.http.get(url, timeout=180, follow_redirects=True)
            if r.status_code != 200 or len(r.content) < mn:
                raise FaceUnavailable(f"Couldn't download the face model {name} (HTTP {r.status_code}).")
            p.write_bytes(r.content)

    def _load(self):
        if self._rec is not None:
            return
        try:
            import cv2
        except Exception as ex:
            raise FaceUnavailable("Face check needs OpenCV: pip install opencv-python-headless") from ex
        self._det = cv2.FaceDetectorYN.create(str(self.dir / MODELS["det"][0]), "", (320, 320), 0.8, 0.3, 5)
        self._rec = cv2.FaceRecognizerSF.create(str(self.dir / MODELS["rec"][0]), "")

    @staticmethod
    def decode(img: str | bytes) -> np.ndarray:
        import cv2
        if isinstance(img, str):
            img = base64.b64decode(img.split(",", 1)[-1])
        arr = cv2.imdecode(np.frombuffer(img, np.uint8), cv2.IMREAD_COLOR)
        if arr is None:
            raise ValueError("Not an image.")
        h, w = arr.shape[:2]
        if max(h, w) > 1280:                       # keep it quick
            s = 1280 / max(h, w)
            arr = cv2.resize(arr, (int(w * s), int(h * s)))
        return arr

    def embed(self, bgr: np.ndarray) -> tuple[np.ndarray | None, str]:
        """Face print of the largest face, or (None, why)."""
        with self._lock:
            self._load()
            h, w = bgr.shape[:2]
            self._det.setInputSize((w, h))
            _, faces = self._det.detect(bgr)
            if faces is None or len(faces) == 0:
                return None, "no face found"
            if len(faces) > 1:
                areas = faces[:, 2] * faces[:, 3]
                if sorted(areas)[-2] > 0.5 * areas.max():
                    return None, "more than one face in view"
            f = faces[int(np.argmax(faces[:, 2] * faces[:, 3]))]
            if f[2] < 60 or f[3] < 60:
                return None, "face too small — come closer to the camera"
            crop = self._rec.alignCrop(bgr, f)
            feat = self._rec.feature(crop).flatten().astype(np.float32)
            return feat / (np.linalg.norm(feat) + 1e-9), ""

    # ── enrolment (stored per person as face prints, never the photos) ──
    def prints(self, person_id: int) -> list[np.ndarray]:
        rows = self.edwin.db.query("SELECT emb FROM face_prints WHERE person_id=?", (person_id,))
        return [np.frombuffer(r["emb"], dtype=np.float32) for r in rows]

    def enroll(self, person_id: int, images: list) -> dict:
        self._schema()
        added, problems = 0, []
        for i, im in enumerate(images):
            try:
                emb, why = self.embed(self.decode(im))
            except ValueError as ex:
                problems.append(f"photo {i + 1}: {ex}")
                continue
            if emb is None:
                problems.append(f"photo {i + 1}: {why}")
                continue
            have = self.prints(person_id)
            if have and max(float(h @ emb) for h in have) < 0.25:
                problems.append(f"photo {i + 1}: doesn't look like the same person as the other photos")
                continue
            self.edwin.db.insert("INSERT INTO face_prints(person_id, emb) VALUES(?,?)", (person_id, emb.tobytes()))
            added += 1
        return {"added": added, "total": len(self.prints(person_id)), "problems": problems}

    def clear(self, person_id: int) -> None:
        self._schema()
        self.edwin.db.execute("DELETE FROM face_prints WHERE person_id=?", (person_id,))

    def _schema(self) -> None:
        self.edwin.db.execute("CREATE TABLE IF NOT EXISTS face_prints(id INTEGER PRIMARY KEY, person_id INTEGER, "
                              "emb BLOB)")

    def enrolled(self, person_id: int) -> int:
        self._schema()
        return len(self.prints(person_id))

    def verify(self, person_id: int, frames: list) -> dict:
        """Several webcam frames → match the person's prints. All usable frames must match, and they must differ."""
        self._schema()
        prints = self.prints(person_id)
        if not prints:
            return {"ok": False, "reason": "No face photos enrolled for this person yet."}
        scores, embs, why, raw = [], [], "", []
        for im in frames[:8]:
            try:
                bgr = self.decode(im)
            except ValueError:
                continue
            emb, w = self.embed(bgr)
            if emb is None:
                why = why or w
                continue
            raw.append(bgr)
            embs.append(emb)
            scores.append(max(float(p @ emb) for p in prints))
        if len(scores) < 2:
            return {"ok": False, "reason": why or "Couldn't see a face clearly — look at the camera."}
        # liveness (basic): identical frames means a frozen picture, not a live camera
        same = all(e is not None and float(embs[0] @ e) > 0.9995 for e in embs[1:]) and \
            all(np.abs(raw[0].astype(np.int16) - r.astype(np.int16)).mean() < 0.5 for r in raw[1:]
                if r.shape == raw[0].shape)
        if same:
            return {"ok": False, "reason": "The camera image isn't changing — is it a still picture?", "scores": scores}
        ok = min(scores) >= MATCH
        return {"ok": ok, "score": round(min(scores), 3), "scores": [round(s, 3) for s in scores],
                "reason": "" if ok else "That doesn't look like the enrolled person."}
