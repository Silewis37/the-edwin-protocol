"""Double-clap detector (edwin/web/js/audio.js) against synthetic claps, speech, music, typing and slams."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not shutil.which("node"):
    print("node not installed — skipping clap tests"); sys.exit(0)
d = Path(tempfile.mkdtemp())
shutil.copy(ROOT / "edwin/web/js/audio.js", d / "audio.mjs")
shutil.copy(ROOT / "tests/clap_cases.mjs", d / "test.mjs")
out = subprocess.run(["node", str(d / "test.mjs")], capture_output=True, text=True, cwd=d)
print(out.stdout, out.stderr)
assert out.returncode == 0 and out.stdout.strip().endswith("bad: 0"), "clap detector regressions"
print("claps: all checks passed")
