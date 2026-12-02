@echo off
cd /d "%~dp0"
if exist "dist\DNetMeter.exe" (
    start "" "dist\DNetMeter.exe"
) else (
    start "" pythonw.exe main.py
)
exit
