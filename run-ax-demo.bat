@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please prepare the local Python environment described in README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\ax_demo.py
pause
