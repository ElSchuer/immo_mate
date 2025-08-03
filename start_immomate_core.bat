@echo off
echo ========================================
echo ImmoMate Core Application Launcher  
echo ========================================
echo.
echo Activating virtual environment...
call .venv\Scripts\activate.bat

echo.
echo Starting ImmoMate Core Application...
echo.

python immo_mate.py %*

echo.
echo ImmoMate stopped.
pause
