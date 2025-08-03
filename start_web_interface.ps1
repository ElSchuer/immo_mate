# ImmoMate Web Interface Launcher (PowerShell)
Write-Host "========================================" -ForegroundColor Green
Write-Host "ImmoMate Web Interface Launcher" -ForegroundColor Green  
Write-Host "========================================" -ForegroundColor Green
Write-Host ""

Write-Host "Activating virtual environment..." -ForegroundColor Yellow
& .\.venv\Scripts\Activate.ps1

Write-Host ""
Write-Host "Starting ImmoMate Web Interface..." -ForegroundColor Green
Write-Host "Access at: http://localhost:5000" -ForegroundColor Cyan
Write-Host ""
Write-Host "Press Ctrl+C to stop the server" -ForegroundColor Yellow
Write-Host "========================================" -ForegroundColor Green
Write-Host ""

try {
    python web_interface.py
}
catch {
    Write-Host "Error starting web interface: $_" -ForegroundColor Red
}
finally {
    Write-Host ""
    Write-Host "Web interface stopped." -ForegroundColor Yellow
    Read-Host "Press Enter to exit"
}
