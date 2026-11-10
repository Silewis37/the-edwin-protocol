"""Keep the Windows installer free of the patterns antivirus heuristics treat as malware: PowerShell with
-ExecutionPolicy Bypass, force-killing processes from PowerShell, schtasks persistence written into the .exe, and a
script that downloads an .exe and runs it silently."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
nsi = (ROOT / "packaging/windows/edwin.nsi").read_text()
ps1 = (ROOT / "scripts/install.ps1").read_text()
assert "Bypass" not in nsi and "schtasks" not in nsi.lower() and "Stop-Process" not in nsi
assert nsi.lower().count("powershell") == 1 and "-ExecutionPolicy RemoteSigned" in nsi
assert "-m edwin stop" in nsi and "-m edwin autostart on" in nsi
assert not re.search(r"Invoke-WebRequest[^\n]*\.exe", ps1) and "DownloadFile" not in ps1
assert "SHA256SUMS" in (ROOT / "packaging/build.sh").read_text()
print("packaging OK")
