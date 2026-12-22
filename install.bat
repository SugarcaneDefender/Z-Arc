@echo off
setlocal
cd /d "%~dp0"
title Z-Arc - Install

echo.
echo  ==============================================
echo    Z-Arc Standard Edition - Installer
echo  ==============================================
echo.

REM ---- Find a Python 3.10+ (prefer the py launcher, then python) ----
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python 3.10 or newer was not found.
    echo         Install it from https://www.python.org/downloads/
    echo         and tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)
echo [OK] Using Python: %PY%

REM ---- Virtual environment ----
if not exist "venv\Scripts\python.exe" (
    echo [..] Creating virtual environment in venv\
    %PY% -m venv venv
    if errorlevel 1 (
        echo [ERROR] Could not create the virtual environment.
        pause
        exit /b 1
    )
)

echo [..] Installing Python packages...
"venv\Scripts\python.exe" -m pip install --upgrade pip >nul
"venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Package install failed. See the messages above.
    pause
    exit /b 1
)

echo [..] Installing the hearing packages (OpenVINO, Whisper, mic, hotkeys)...
"venv\Scripts\python.exe" -m pip install -r requirements-voice.txt
if errorlevel 1 (
    echo [!!] The hearing packages didn't install. Typing still works.
    echo      Run install.bat again later to add hearing.
)

echo [..] Installing the camera package (OpenCV)...
"venv\Scripts\python.exe" -m pip install -r requirements-camera.txt
if errorlevel 1 (
    echo [!!] The camera package didn't install. Everything else works; the camera stays off.
    echo      Run install.bat again later to add it.
)

echo [..] Installing the Discord package (for the Discord module; off until you switch it on)...
"venv\Scripts\python.exe" -m pip install -r requirements-discord.txt
if errorlevel 1 (
    echo [!!] The Discord package didn't install. Everything else works; the Discord module stays off.
)

REM ---- Her voice: its own environment, because Kokoro needs Python 3.10-3.12 ----
call :voice_env

REM ---- llama.cpp builds + model files + hearing models + her voice ----
"venv\Scripts\python.exe" setup_assets.py %*
if errorlevel 1 (
    echo [ERROR] Setup did not finish. See the messages above.
    pause
    exit /b 1
)

echo.
echo [OK] Install complete. Launching...
echo.
"venv\Scripts\python.exe" main.py
pause
exit /b 0

:voice_env
set "VPY="
py -3.12 -c "import sys" >nul 2>nul && set "VPY=py -3.12"
if not defined VPY py -3.11 -c "import sys" >nul 2>nul && set "VPY=py -3.11"
if not defined VPY py -3.10 -c "import sys" >nul 2>nul && set "VPY=py -3.10"
if not defined VPY python -c "import sys; sys.exit(0 if sys.version_info[:2] in [(3,10),(3,11),(3,12)] else 1)" >nul 2>nul && set "VPY=python"
if not defined VPY goto voice_no_python
if not exist "venv-voice\Scripts\python.exe" (
    echo [..] Creating the voice environment in venv-voice\ with %VPY%
    %VPY% -m venv venv-voice
)
if not exist "venv-voice\Scripts\python.exe" goto voice_failed
echo [..] Installing the voice: PyTorch for your graphics card (or the CPU), Kokoro, the voice designer...
"venv-voice\Scripts\python.exe" -m pip install --upgrade pip >nul
"venv\Scripts\python.exe" -m zarc.voice.torch_setup "venv-voice\Scripts\python.exe"
if errorlevel 1 goto voice_failed
"venv-voice\Scripts\python.exe" -m pip install -r requirements-speech.txt
if errorlevel 1 goto voice_failed
echo [OK] The voice environment is installed.
exit /b 0

:voice_no_python
echo [!!] The voice needs Python 3.10, 3.11 or 3.12 - Kokoro doesn't run on 3.13 yet.
echo      Install Python 3.12 from https://www.python.org/downloads/ - it sits alongside your
echo      current one - then run install.bat again. Everything else works without it.
exit /b 0

:voice_failed
echo [!!] The voice didn't install. Everything else still works; run install.bat again later.
exit /b 0
