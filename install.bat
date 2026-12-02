@echo off
title Installing DNet Meter...
cd /d "%~dp0"
echo ===================================================
echo             Installing DNet Meter...
echo ===================================================
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if %ERRORLEVEL% EQU 0 (
    echo.
    echo Installation finished successfully!
    echo You can now find DNet Meter in your Start Menu and Windows "Apps & features".
) else (
    echo.
    echo Installation encountered an error.
)
timeout /t 3 >nul
exit
