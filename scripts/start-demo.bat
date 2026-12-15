@echo off
setlocal
cd /d "%~dp0.."
python -m p6 serve --port 3000 --open
endlocal
