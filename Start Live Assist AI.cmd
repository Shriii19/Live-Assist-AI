@echo off
setlocal
cd /d "%~dp0"
title Live Assist AI
if exist "%LocalAppData%\Programs\Python\Python314\python.exe" (
    "%LocalAppData%\Programs\Python\Python314\python.exe" -B backend\app\main.py
) else (
    python -B backend\app\main.py
)
if errorlevel 1 (
    echo.
    echo Live Assist AI could not start. Check the message above.
    echo This project uses 64-bit Python 3.10 or later on x86-64 Windows.
    pause
)
