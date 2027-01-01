@echo off
cd /d "%~dp0"
echo Starting MedControl AI on http://127.0.0.1:8080 ...
start "" http://127.0.0.1:8080
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8080
pause
