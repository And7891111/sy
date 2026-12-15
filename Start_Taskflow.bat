@echo off
setlocal
cd /d "%~dp0"
python -m p6 serve --port 3000 --allow-port-fallback --open
if errorlevel 1 pause
endlocal
