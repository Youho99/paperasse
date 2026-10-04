@echo off
rem Double-click to start Paperasse (opens in the browser).
cd /d "%~dp0"
if not exist ".venv\Scripts\streamlit.exe" (
    echo Premiere installation...
    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\streamlit run app.py
