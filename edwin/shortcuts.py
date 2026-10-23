"""Desktop / Start-menu shortcuts with Edwin's arc-reactor icon. Run by the installer and after every update."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICO = ROOT / "edwin" / "web" / "edwin.ico"
PNG = ROOT / "edwin" / "web" / "edwin.png"


def refresh(create: bool = False) -> str:
    if os.name == "nt":
        return _windows(create)
    if sys.platform.startswith("linux"):
        return _linux()
    return "nothing to do on this system"


def _windows(create: bool) -> str:
    pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    ps = f"""
$ErrorActionPreference = 'SilentlyContinue'
$sh = New-Object -ComObject WScript.Shell
$ico = '{ICO}'
$targets = @(
  [Environment]::GetFolderPath('Desktop') + '\\Edwin.lnk',
  [Environment]::GetFolderPath('StartMenu') + '\\Programs\\Edwin.lnk',
  [Environment]::GetFolderPath('CommonDesktopDirectory') + '\\Edwin.lnk'
)
$n = 0
foreach ($p in $targets) {{
  $exists = Test-Path $p
  if (-not $exists -and -not {'$true' if create else '$false'}) {{ continue }}
  if (-not $exists -and $p -like '*CommonDesktop*') {{ continue }}
  $l = $sh.CreateShortcut($p)
  if (-not $exists) {{ $l.TargetPath = '{pyw}'; $l.Arguments = '-m edwin tray --open'; $l.WorkingDirectory = '{ROOT}'; $l.Description = 'Edwin' }}
  $l.IconLocation = "$ico,0"
  $l.Save()
  $n++
}}
Start-Process ie4uinit.exe -ArgumentList '-show' -WindowStyle Hidden
Write-Output $n
"""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True, creationflags=0x08000000)
    n = (r.stdout or "0").strip().splitlines()[-1] if r.stdout else "0"
    return f"updated the icon on {n} Edwin shortcut(s)"


def _linux() -> str:
    f = Path.home() / ".local/share/applications/edwin.desktop"
    if not f.exists():
        return "no launcher to update"
    t = f.read_text()
    import re
    t = re.sub(r"^Icon=.*$", f"Icon={PNG}", t, flags=re.M)
    f.write_text(t)
    return "updated the launcher icon"
