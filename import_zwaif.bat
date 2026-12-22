@echo off
setlocal
cd /d "%~dp0"
title Z-Arc - Import from Z-Waif

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Not installed yet. Run install.bat first.
    pause
    exit /b 1
)

if "%~1"=="" (
    echo.
    echo  Drag and drop onto this .bat file:
    echo    your whole Z-Waif folder  ^(easiest: finds Logs\ChatLog*.json, LiveLog.json
    echo                               and LiveSummaryLog.json, in the right order^)
    echo  or individual files:
    echo    Logs\ChatLog*.json, LiveLog.json   ^(chat history^)
    echo    LiveSummaryLog.json                ^(summaries^)
    echo  Re-importing is safe: entries already imported are skipped.
    echo.
    pause
    exit /b 0
)

"venv\Scripts\python.exe" main.py --import %*
pause
