@echo off
setlocal
cd /d "%~dp0"
title Z-Arc - Check her log

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Not installed yet. Run install.bat first.
    pause
    exit /b 1
)

echo.
echo  A read-only look at her log: nothing is changed. Today by default; for another day, run
echo  check_log.bat 2026-11-27  (or drag nothing onto it and it checks today).
echo.
"venv\Scripts\python.exe" main.py --check-log %1
echo.
pause
