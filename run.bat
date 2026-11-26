@echo off
title StressFree BD Copilot v1.0
color 0B

echo ========================================================
echo    🚀 StressFree BD Copilot v1.0
echo    AI-Powered Business Development Operating System
echo ========================================================
echo.

cd /d "%~dp0"

echo [1/3] Checking Python environment...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not found in PATH. Please install Python 3.10+ from python.org
    pause
    exit /b 1
)

echo [2/3] Verifying and installing dependencies...
pip install -r requirements.txt --quiet --disable-pip-version-check

echo [3/3] Starting StressFree BD Copilot on http://localhost:8000 ...
echo.
python run.py

pause
