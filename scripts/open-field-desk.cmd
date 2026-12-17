@echo off
setlocal
cd /d "%~dp0.."
set "PYTHON=%CD%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=%CD%\..\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Project virtual environment not found. Install requirements.txt first.
  pause
  exit /b 1
)
echo Keep this window open while using Reachy.
"%PYTHON%" -m greeter.field_desk --open-browser
if errorlevel 1 (
  echo Field Desk stopped with an error. If port 8766 is already in use, open the existing Field Desk at http://127.0.0.1:8766 instead.
  pause
  exit /b 1
)
