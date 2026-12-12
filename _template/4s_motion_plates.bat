@echo off
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (echo [ERROR] Python not found. Run SETUP.bat first. & goto end)
%PY% motion_plates.py %*
:end
echo.
pause
