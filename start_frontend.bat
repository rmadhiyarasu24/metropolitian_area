@echo off
title NOVA – Frontend Dashboard
echo ╔═════════════════════════════════════════════════════════╗
echo ║     NOVA – Starting React Dashboard on :5173           ║
echo ╚═════════════════════════════════════════════════════════╝

cd /d "%~dp0frontend"

if not exist "node_modules" (
    echo [1/2] Installing npm packages...
    npm install
)

echo [2/2] Starting Vite dev server on http://localhost:5173 ...
npm run dev

pause
