@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
 py -3 -m venv .venv || goto error
)
.venv\Scripts\python.exe -c "import requests, cryptography, tzdata" >nul 2>&1
if errorlevel 1 (
 .venv\Scripts\python.exe -m pip install -r requirements.txt || goto error
)
.venv\Scripts\python.exe launcher.py
if errorlevel 1 goto error
exit /b 0
:error
echo Startup failed. Install Python 3.11 or newer and check the messages above.
pause
