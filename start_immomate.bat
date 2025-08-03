@echo off
echo.
echo    ███████████                           ██████   ██████           █████
echo   ░░███░░░░░███                         ░░██████ ██████           ░░███ 
echo    ░███    ░███  █████████████   █████████░███░█████░███   ██████   ░███ 
echo    ░██████████  ░░███░░███░░███ ░░███░░███░███░░███ ░███  ░░░░░███  ░███ 
echo    ░███░░░░░███  ░███ ░███ ░███  ░███ ░███░███ ░░░  ░███   ███████  ░███ 
echo    ░███    ░███  ░███ ░███ ░███  ░███ ░███░███      ░███  ███░░███  ░███ 
echo    ███████████   █████░███ █████ ░░████████░███      █████░░████████ █████
echo   ░░░░░░░░░░░   ░░░░░ ░░░ ░░░░░   ░░░░░░░░ ░░░      ░░░░░  ░░░░░░░░ ░░░░░ 
echo.
echo                     ImmoMate - Automated Application System
echo                           Choose your interface:
echo.
echo    1. Console Interface (Traditional)
echo    2. Web Interface (Modern Dashboard)
echo    3. Setup Web Dependencies
echo    4. Exit
echo.
set /p choice="Enter your choice (1-4): "

if "%choice%"=="1" goto console
if "%choice%"=="2" goto web
if "%choice%"=="3" goto setup
if "%choice%"=="4" goto exit
echo Invalid choice. Please enter 1, 2, 3, or 4.
pause
goto start

:console
echo.
echo Starting ImmoMate Console Interface...
python immo_mate.py
goto end

:web
echo.
echo Starting ImmoMate Web Interface...
echo.
echo Open your browser and go to: http://localhost:5000
echo Press Ctrl+C to stop the web server
echo.
python web_interface.py
goto end

:setup
echo.
echo Setting up web dependencies...
call setup_web.bat
pause
goto start

:exit
echo.
echo Goodbye!
exit /b 0

:end
echo.
echo ImmoMate has stopped.
pause
