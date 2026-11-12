@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo First run 01_install_windows.bat.
  pause
  exit /b 1
)
.venv\Scripts\python.exe server.py --open
if errorlevel 1 pause
