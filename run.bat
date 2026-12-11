@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 3 >nul & start http://localhost:8000"
python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
