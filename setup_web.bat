@echo off
echo Installing ImmoMate Web Interface Dependencies...
echo ================================================

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo Error: Python is not installed or not in PATH
    echo Please install Python 3.7+ and try again
    pause
    exit /b 1
)

echo Python found, installing web dependencies...

REM Install web dependencies
pip install -r requirements_web.txt

if errorlevel 1 (
    echo Error: Failed to install dependencies
    echo Please check your internet connection and try again
    pause
    exit /b 1
)

echo.
echo ================================================
echo Web dependencies installed successfully!
echo.
echo To start the web interface:
echo   python web_interface.py
echo.
echo Then open: http://localhost:5000
echo ================================================
pause
