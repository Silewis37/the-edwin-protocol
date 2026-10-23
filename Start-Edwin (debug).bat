@echo off
title Edwin (debug)
cd /d "%~dp0"
echo Starting Edwin with a visible log. Leave this window open; close it to stop Edwin.
echo.
".venv\Scripts\python.exe" -m edwin serve --app
echo.
echo Edwin stopped. If you see an error above, copy it and send it over.
echo The log file is in the data folder: data\edwin.log
pause
