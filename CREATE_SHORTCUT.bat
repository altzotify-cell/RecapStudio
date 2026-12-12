@echo off
cd /d "%~dp0"
title Recap Studio - create desktop shortcut
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcut.ps1"
if errorlevel 1 (
    echo.
    echo The shortcut could not be created. Copy START_UI.bat to the Desktop by hand instead.
)
echo.
pause
