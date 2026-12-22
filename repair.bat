@echo off
setlocal
cd /d "%~dp0"
title Z-Arc - Repair llama.cpp

echo.
echo  Re-installing llama.cpp (the server that runs the model).
echo  Your model files, persona, memories and conversation log are not touched.
echo.

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Not installed yet. Run install.bat first.
    pause
    exit /b 1
)

"venv\Scripts\python.exe" setup_assets.py --repair
pause
