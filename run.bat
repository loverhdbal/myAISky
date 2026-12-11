@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 2 >nul & start http://localhost:8000"
python -m uvicorn app:app --host 0.0.0.0 --port 8000
