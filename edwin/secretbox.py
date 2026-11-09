"""Encrypts secrets at rest: API keys, tokens and PINs in settings.json, and Google/QuickBooks sign-in tokens in the
database. AES-256-GCM with a key in data/secrets.key; on Windows that key is sealed with DPAPI, so the files are
useless if copied to another computer or Windows account.

Values are stored as "enc1:<base64>". Anything not starting with that prefix is read as plain text (older installs),
and gets encrypted the next time it's saved (or straight away from Settings → Security → Encrypt now).
"""
from __future__ import annotations

import base64
import json
import logging
import os
import secrets
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger("edwin.secretbox")
PREFIX = "enc1:"
JPREFIX = "enc1j:"            # an encrypted JSON value (lists / dicts such as api_keys)
_key: bytes | None = None
_path: Path | None = None
_lock = threading.Lock()


def init(data_path: Path) -> None:
    global _path, _key
    p = Path(data_path) / "secrets.key"
    if p != _path:
        _path, _key = p, None


def _load_key() -> bytes:
    global _key
    if _key:
        return _key
    if _path is None:
        raise RuntimeError("secretbox not initialised")
    with _lock:
        if _key:
            return _key
        if _path.exists():
            raw = _path.read_bytes().strip()
            if raw.startswith(b"DPAPI:"):
                from .vault import _dpapi
                raw = _dpapi(base64.b64decode(raw[6:]), protect=False)
                _key = raw
            else:
                _key = base64.b64decode(raw)
        else:
            k = secrets.token_bytes(32)
            if os.name == "nt":
                try:
                    from .vault import _dpapi
                    _path.write_bytes(b"DPAPI:" + base64.b64encode(_dpapi(k, protect=True)))
                except OSError:
                    _path.write_bytes(base64.b64encode(k))
            else:
                fd = os.open(_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(base64.b64encode(k))
            _key = k
    return _key


def available() -> bool:
    try:
        import cryptography  # noqa: F401
        return _path is not None
    except Exception:
        return False


def is_sealed(v: Any) -> bool:
    return isinstance(v, str) and (v.startswith(PREFIX) or v.startswith(JPREFIX))


def seal(v: Any) -> Any:
    """Encrypt a value (str, or any JSON value). Empty values and already-sealed values are returned as they are."""
    if v in ("", None, {}, []) or is_sealed(v) or isinstance(v, bool):
        return v
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw, pre = (v.encode(), PREFIX) if isinstance(v, str) else (json.dumps(v).encode(), JPREFIX)
    n = secrets.token_bytes(12)
    return pre + base64.b64encode(n + AESGCM(_load_key()).encrypt(n, raw, b"edwin-secret")).decode()


def unseal(v: Any) -> Any:
    if not is_sealed(v):
        return v
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    js = v.startswith(JPREFIX)
    blob = base64.b64decode(v[len(JPREFIX if js else PREFIX):])
    try:
        out = AESGCM(_load_key()).decrypt(blob[:12], blob[12:], b"edwin-secret").decode()
    except Exception as ex:
        log.error("couldn't decrypt a saved secret (was data/ copied from another computer?): %s", ex)
        return "" if not js else None
    return json.loads(out) if js else out
