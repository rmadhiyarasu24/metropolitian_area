@echo off
title NOVA – Digital Twin Transportation System
echo ╔═════════════════════════════════════════════════════════╗
echo ║     NOVA – Digital Twin Transportation System           ║
echo ║     Starting Backend (FastAPI + RL Agent) ...           ║
echo ╚═════════════════════════════════════════════════════════╝

cd /d "%~dp0backend"

:: Check Python venv
if not exist ".venv\Scripts\activate.bat" (
    echo [1/3] Creating Python virtual environment...
    python -m venv .venv
)

echo [2/3] Activating environment and installing dependencies...
call .venv\Scripts\activate.bat
pip install -r requirements.txt --quiet

echo [3/3] Launching FastAPI server on http://localhost:8000 ...
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload

pause
