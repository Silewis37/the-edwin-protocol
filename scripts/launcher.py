"""Tiny launcher compiled into Edwin.exe by scripts/build_exe.ps1.
It starts Edwin from the .venv next to it, in its own window, with no console."""
import os
import subprocess
import sys
from pathlib import Path

root = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
for cand in (root, root.parent):
    pyw = cand / ".venv" / "Scripts" / "pythonw.exe"
    if pyw.exists():
        subprocess.Popen([str(pyw), "-m", "edwin", "tray", "--open"], cwd=str(cand),
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        sys.exit(0)
import ctypes
ctypes.windll.user32.MessageBoxW(0, "Edwin isn't installed yet. Run Install-Edwin.bat first.", "Edwin", 0)
