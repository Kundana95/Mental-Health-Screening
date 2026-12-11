@echo off
title Mindful - Project Launcher

cd /d "%~dp0"

echo Starting Mindful...

echo Starting Main Backend...
start "Mindful - Main Backend" cmd /k "cd /d "%~dp0" && .venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000"

echo Starting EEG Backend...
start "Mindful - EEG Backend" cmd /k "cd /d "%~dp0local_models\eeg_deploy_package" && .eegvenv\Scripts\python.exe -m uvicorn eeg_api:app --host 127.0.0.1 --port 8001"

echo Starting Frontend...
start "Mindful - Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

timeout /t 8 /nobreak >nul

start "" "http://localhost:5173"

exit