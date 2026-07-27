@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

if exist ".env" (
  for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
    set "key=%%A"
    set "val=%%B"
    if not "!key!"=="" if not "!key:~0,1!"=="#" set "!key!=!val!"
  )
)

echo Starting valuation platform at http://127.0.0.1:8000/
echo Keep this window open while using the app.
if not defined AI_API_KEY (
  echo.
  echo [Warning] AI_API_KEY is not configured. AI features will be disabled.
  echo Create a .env file from .env.example if you want AI scoring/explanations.
  echo.
)

powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if not errorlevel 1 (
  echo Valuation platform is already running. Opening the dashboard.
  start "" "http://127.0.0.1:8000/static/modern.html"
  exit /b 0
)

start "" powershell.exe -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:8000/static/modern.html'"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
echo.
echo Server stopped. Press any key to close this window.
pause >nul
