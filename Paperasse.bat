@echo off
rem Double-click to start Paperasse in the browser.
title Paperasse
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Premiere installation...
    py -3 -m venv .venv || python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\python -m paperasse
