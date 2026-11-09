"""Every HUD script must parse: one syntax slip blanks the whole HUD. Needs Node (skipped without it)."""
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent / "edwin" / "web" / "js"
node = shutil.which("node")
if not node:
    print("web syntax: skipped (no node)")
    sys.exit(0)
bad = []
for f in sorted(root.glob("*.js")):
    r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
    if r.returncode:
        bad.append(f"{f.name}: {r.stderr.strip().splitlines()[-1] if r.stderr.strip() else 'error'}")
assert not bad, "\n".join(bad)
print(f"web syntax: {len(list(root.glob('*.js')))} scripts OK")
