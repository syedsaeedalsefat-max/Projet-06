@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    set "PY_CMD=py"
) else (
    set "PY_CMD=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo [Setup] Creating Python virtual environment...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo.
        echo Could not start Python. Please install Python 3.10+ from python.org
        echo and check "Add Python to PATH" during installation.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import requests, bs4" >nul 2>nul
if errorlevel 1 (
    echo [Setup] Installing required packages...
    ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
    if errorlevel 1 (
        echo Failed to install dependencies. Please check your internet connection.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" main.py --interactive
if errorlevel 1 pause
