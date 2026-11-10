"""One way to check HTTPS certificates for every download Edwin makes.

Python's built-in check on Windows reads the Windows certificate store, but Windows only adds many root
certificates the first time something like Edge needs them — so a perfectly good site can fail with
"CERTIFICATE_VERIFY_FAILED: unable to get issuer certificate". `truststore` asks Windows (or macOS / Linux) to do
the check itself, the way a browser does, which also works behind antivirus HTTPS scanning and company proxies.
Without truststore, Mozilla's certificate list (certifi) is used."""
from __future__ import annotations

import functools
import shutil
import ssl
import urllib.request
from pathlib import Path


@functools.lru_cache(maxsize=1)
def context() -> ssl.SSLContext:
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def urlopen(req, timeout: float = 30):
    """urllib.request.urlopen with Edwin's certificate check (plain http:// is unaffected)."""
    return urllib.request.urlopen(req, timeout=timeout, context=context())


def download(url: str, dest: Path, timeout: float = 120) -> Path:
    """Download to `dest` (via a .part file, so a cut-off download never looks finished)."""
    dest = Path(dest)
    tmp = dest.with_name(dest.name + ".part")
    with urlopen(url, timeout) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(dest)
    return dest
