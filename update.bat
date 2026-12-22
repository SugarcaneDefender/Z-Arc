@echo off
setlocal
cd /d "%~dp0"
title Z-Arc - Update

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Not installed yet. Run install.bat first.
    pause
    exit /b 1
)

if "%~1"=="" (
    echo.
    echo  Drag a new Z-Arc zip onto this .bat file to update.
    echo.
    echo  Replaced: the program itself.
    echo  Kept:     config\ ^(persona, lorebook, settings^) and data\ ^(your companion's log and memories^),
    echo            plus bin\, models\, venv\ and venv-voice\.
    echo.
    echo  The code being replaced is saved into data\backups\ first.
    echo.
    pause
    exit /b 0
)

"venv\Scripts\python.exe" update.py %1
pause
