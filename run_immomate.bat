@echo off
setlocal enabledelayedexpansion

echo ========================================
echo ImmoMate Setup and Launcher
echo ========================================
echo.

REM Check if virtual environment exists
if not exist ".venv" (
    echo Virtual environment not found. Creating one...
    python -m venv .venv
    if !errorlevel! neq 0 (
        echo Error: Failed to create virtual environment
        echo Please ensure Python is installed and accessible
        pause
        exit /b 1
    )
    echo Virtual environment created successfully.
    echo.
)

echo Activating virtual environment...
call .venv\Scripts\activate.bat
if !errorlevel! neq 0 (
    echo Error: Failed to activate virtual environment
    pause
    exit /b 1
)

echo.
echo Checking dependencies...
pip install -q -r requirements_web.txt 2>nul
if !errorlevel! neq 0 (
    echo Installing required packages...
    pip install flask flask-socketio selenium requests
)

echo.
echo ========================================
echo Choose what to run:
echo 1. Web Interface (Dashboard)
echo 2. Core ImmoMate Application  
echo 3. Both (Web Interface in background + Core)
echo ========================================
set /p choice="Enter your choice (1-3): "

if "%choice%"=="1" (
    echo.
    echo Starting Web Interface...
    echo Access at: http://localhost:5000
    echo Press Ctrl+C to stop
    echo.
    python web_interface.py
) else if "%choice%"=="2" (
    echo.
    echo Starting Core ImmoMate Application...
    echo.
    python immo_mate.py
) else if "%choice%"=="3" (
    echo.
    echo Starting Web Interface in background...
    start "ImmoMate Web Interface" python web_interface.py
    timeout /t 3 /nobreak >nul
    echo.
    echo Starting Core ImmoMate Application...
    echo.
    python immo_mate.py
) else (
    echo Invalid choice. Starting Web Interface by default...
    echo.
    python web_interface.py
)

echo.
echo ImmoMate stopped.
pause
