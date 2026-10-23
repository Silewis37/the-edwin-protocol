# Builds Edwin.exe (a small launcher with Edwin's icon) on Windows. Run after Install-Edwin.bat:
#   powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$VPy = ".venv\Scripts\python.exe"
& $VPy -m pip install pyinstaller pillow --quiet
& $VPy -c "from PIL import Image, ImageDraw; im=Image.new('RGBA',(256,256),(3,8,15,255)); d=ImageDraw.Draw(im); [d.ellipse((128-r,128-r,128+r,128+r),outline=(143,227,255,255),width=w) for r,w in ((88,8),(52,8))]; d.ellipse((104,104,152,152),fill=(232,251,255,255)); im.save('scripts/edwin.ico')"
& $VPy -m PyInstaller --onefile --noconsole --name Edwin --icon scripts\edwin.ico --distpath . scripts\launcher.py
Remove-Item -Recurse -Force build, Edwin.spec -ErrorAction SilentlyContinue
Write-Host "Built Edwin.exe in $Root - double-click it to start Edwin (pin it to your taskbar)." -ForegroundColor Green
