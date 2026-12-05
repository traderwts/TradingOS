@echo off
cd /d "%~dp0"
set PYTHONPATH=%~dp0

if not exist "config\apps.yaml" (
  copy /Y "config\apps.example.yaml" "config\apps.yaml" >nul
)
if not exist "config\settings.json" (
  copy /Y "config\settings.example.json" "config\settings.json" >nul
)

where python >nul 2>&1
if errorlevel 1 (
  echo Python not found in PATH. Install Python 3.11+ or edit this bat.
  pause
  exit /b 1
)

python -m trading_os
if errorlevel 1 pause
