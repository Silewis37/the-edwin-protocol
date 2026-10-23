# Builds Edwin.exe (a small launcher with Edwin's icon) on Windows. Run after Install-Edwin.bat:
#   powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$VPy = ".venv\Scripts\python.exe"
& $VPy -m pip install pyinstaller pillow --quiet
& $VPy -m PyInstaller --onefile --noconsole --name Edwin --icon edwin\web\edwin.ico --distpath . scripts\launcher.py
Remove-Item -Recurse -Force build, Edwin.spec -ErrorAction SilentlyContinue
Write-Host "Built Edwin.exe in $Root - double-click it to start Edwin (pin it to your taskbar)." -ForegroundColor Green
