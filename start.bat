@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [Orchestra] Creating a virtual environment...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  .venv\Scripts\python.exe manage.py migrate
)

echo [Orchestra] Starting the local server at http://127.0.0.1:8000/
start "Orchestra server" /min cmd /k ".venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000"
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8000/"
