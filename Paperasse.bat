@echo off
rem Double-click to start Paperasse in the browser.
title Paperasse
setlocal EnableDelayedExpansion
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Premiere installation...
    py -3 -m venv .venv || python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
)

rem Get the latest published version (new rates, fixes). Silent and harmless if offline or not on GitHub.
if exist ".git" (
    git remote get-url origin >nul 2>&1
    if !errorlevel! equ 0 (
        for /f %%i in ('git rev-parse HEAD 2^>nul') do set BEFORE=%%i
        echo Recherche de mises a jour...
        git pull --ff-only --quiet >nul 2>&1
        for /f %%i in ('git rev-parse HEAD 2^>nul') do set AFTER=%%i
        if not "!BEFORE!"=="!AFTER!" (
            echo Mise a jour installee.
            .venv\Scripts\python -m pip install -q -r requirements.txt
        )
    )
)

.venv\Scripts\python -m paperasse
