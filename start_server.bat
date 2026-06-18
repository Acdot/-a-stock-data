@echo off
cd /d "%~dp0"
echo Starting valuation platform at http://127.0.0.1:8000/
echo Keep this window open while using the app.
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
echo.
echo Server stopped. Press any key to close this window.
pause >nul
