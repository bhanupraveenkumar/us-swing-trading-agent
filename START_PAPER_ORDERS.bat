@echo off
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File "%~dp0START_HERE_WINDOWS.ps1" -ExecutePaper
echo.
pause
