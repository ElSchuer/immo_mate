@echo off
echo ========================================
echo ImmoMate Web Interface Launcher
echo ========================================
echo.
echo Activating virtual environment...
call .venv\Scripts\activate.bat

echo.
echo Starting ImmoMate Web Interface...
echo Access at: http://localhost:5000
echo.
echo Press Ctrl+C to stop the server
echo ========================================
echo.

python web_interface.py

echo.
echo Web interface stopped.
pause
