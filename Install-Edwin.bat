@echo off
title Edwin installer
echo Starting the Edwin installer...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
echo.
pause
