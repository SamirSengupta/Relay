@echo off
title Relay
cd /d "%~dp0"

set "PY=py"
where py >nul 2>nul || set "PY=python"

if exist ".venv\Scripts\python.exe" goto havevenv
echo [setup] Creating virtual environment...
%PY% -m venv .venv
if errorlevel 1 goto failpy
:havevenv

set "VPY=.venv\Scripts\python.exe"

"%VPY%" -c "import uvicorn, fastapi" >nul 2>nul
if not errorlevel 1 goto haspkgs
echo [setup] Installing dependencies (first run only)...
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto faildeps
:haspkgs

echo [setup] Making sure port 8077 is free...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8077" ^| findstr LISTENING') do taskkill /f /pid %%p >nul 2>nul

start "" /b cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:8077"

echo.
echo   ===============================================
echo     Relay
echo     Dashboard:  http://127.0.0.1:8077
echo     Press Ctrl+C to stop the server.
echo   ===============================================
echo.

set "PYTHONUTF8=1"
"%VPY%" -m uvicorn app.api:app --host 127.0.0.1 --port 8077
echo.
echo Server stopped.
goto end

:failpy
echo [error] Could not create the virtual environment. Is Python installed and on PATH?
goto end

:faildeps
echo [error] Dependency install failed. Check your internet connection and try again.
goto end

:end
echo.
pause
