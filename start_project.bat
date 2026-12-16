@echo off
title Mindful - Project Launcher

cd /d "%~dp0"

rem Enable the configured Gemini provider for this launcher only. Consent and
rem self-reported adult eligibility are still checked for every submission.
if not defined LLM_PROVIDER if defined GEMINI_API_KEY set "LLM_PROVIDER=gemini"

echo Starting Mindful...

echo Starting Main Backend...
start "Mindful - Main Backend" powershell -NoExit -Command "Set-Location -LiteralPath '%~dp0'; if (-not $env:GEMINI_API_KEY) { $env:GEMINI_API_KEY = [Environment]::GetEnvironmentVariable('GEMINI_API_KEY','User') }; if (-not $env:LLM_PROVIDER -and $env:GEMINI_API_KEY) { $env:LLM_PROVIDER = 'gemini' }; .\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000"

echo Starting EEG Backend...
start "Mindful - EEG Backend" cmd /k "cd /d "%~dp0local_models\eeg_deploy_package" && .eegvenv\Scripts\python.exe -m uvicorn eeg_api:app --host 127.0.0.1 --port 8001"

echo Starting Frontend...
start "Mindful - Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

timeout /t 8 /nobreak >nul

start "" "http://localhost:5173"

exit
