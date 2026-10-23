@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Edwin isn't installed yet. Double-click Install-Edwin.bat first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m edwin tray --open
