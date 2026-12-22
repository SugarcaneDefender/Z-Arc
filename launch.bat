@echo off
setlocal
cd /d "%~dp0"
title Z-Arc

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Not installed yet. Run install.bat first.
    pause
    exit /b 1
)

"venv\Scripts\python.exe" main.py %*
rem 3: Z-Arc closed because her interface window was closed; this window goes too (exit, not exit /b,
rem so the window closes however it was opened).
if %errorlevel% equ 3 exit 0
pause
