@echo off
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (echo [ERROR] Python not found. Run SETUP.bat first. & goto end)
rem Usage: RUN_R7_TEST_REPORT.bat            (project demo1)
rem        RUN_R7_TEST_REPORT.bat --project myproject --seconds 10
%PY% r7_report.py %*
:end
echo.
pause
