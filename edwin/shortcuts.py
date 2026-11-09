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
        try:
            rename("Edwin", _name())          # older installs: "Edwin.lnk" → "The E.D.W.I.N. Protocol.lnk"
        except Exception:
            pass
        return _windows(create)
    if sys.platform.startswith("linux"):
        return _linux()
    return "nothing to do on this system"


def _name() -> str:
    try:
        from .config import load_settings
        from .names import app_name, safe_filename
        return safe_filename(app_name(load_settings()))
    except Exception:
        return "Edwin"


def rename(old: str, new: str) -> str:
    """The assistant/software was renamed: rename the shortcuts (Windows) or the launcher (Linux)."""
    from .names import safe_filename
    old, new = safe_filename(old), safe_filename(new)
    if os.name == "nt":
        ps = f"""
$ErrorActionPreference = 'SilentlyContinue'
$dirs = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('StartMenu') + '\\Programs',
          [Environment]::GetFolderPath('CommonDesktopDirectory'))
$n = 0
foreach ($d in $dirs) {{
  foreach ($o in @('{old.replace("'", "''")}', 'Edwin')) {{
    $p = Join-Path $d ($o + '.lnk'); $q = Join-Path $d ('{new.replace("'", "''")}' + '.lnk')
    if ((Test-Path $p) -and ($p -ne $q) -and -not (Test-Path $q)) {{ Rename-Item $p $q; $n++ }}
  }}
  $q = Join-Path $d ('{new.replace("'", "''")}' + '.lnk')
  if (Test-Path $q) {{ $l = (New-Object -ComObject WScript.Shell).CreateShortcut($q); $l.Description = '{new.replace("'", "''")}'; $l.Save() }}
}}
Write-Output $n
"""
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, creationflags=0x08000000)
        return f"renamed {(r.stdout or '0').strip() or 0} shortcut(s)"
    f = Path.home() / ".local/share/applications/edwin.desktop"
    if f.exists():
        import re
        f.write_text(re.sub(r"^Name=.*$", f"Name={new}", f.read_text(), flags=re.M))
        return "renamed the launcher"
    return "nothing to rename"


def _windows(create: bool) -> str:
    pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    nm = _name().replace("'", "''")
    ps = f"""
$ErrorActionPreference = 'SilentlyContinue'
$sh = New-Object -ComObject WScript.Shell
$ico = '{ICO}'
$targets = @(
  [Environment]::GetFolderPath('Desktop') + '\\{nm}.lnk',
  [Environment]::GetFolderPath('StartMenu') + '\\Programs\\{nm}.lnk',
  [Environment]::GetFolderPath('CommonDesktopDirectory') + '\\{nm}.lnk'
)
$n = 0
foreach ($p in $targets) {{
  $exists = Test-Path $p
  if (-not $exists -and -not {'$true' if create else '$false'}) {{ continue }}
  if (-not $exists -and $p -like '*CommonDesktop*') {{ continue }}
  $l = $sh.CreateShortcut($p)
  if (-not $exists) {{ $l.TargetPath = '{pyw}'; $l.Arguments = '-m edwin tray --open'; $l.WorkingDirectory = '{ROOT}'; $l.Description = '{nm}' }}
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
    return f"updated the icon on {n} {_name()} shortcut(s)"


def _linux() -> str:
    f = Path.home() / ".local/share/applications/edwin.desktop"
    if not f.exists():
        return "no launcher to update"
    t = f.read_text()
    import re
    t = re.sub(r"^Icon=.*$", f"Icon={PNG}", t, flags=re.M)
    f.write_text(t)
    return "updated the launcher icon"
