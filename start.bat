@echo off
setlocal
cd /d "%~dp0"
if not defined CCMS_PORT set "CCMS_PORT=8090"
echo Starting Campus Complaint ^& Maintenance Management System (PostgreSQL Backend)...
echo Open http://127.0.0.1:%CCMS_PORT% in your browser.
start "" "http://127.0.0.1:%CCMS_PORT%"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" server.py
) else (
    python server.py
)
pause
