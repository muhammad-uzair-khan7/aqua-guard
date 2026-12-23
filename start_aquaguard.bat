@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\streamlit.exe" (
    echo Setting up AquaGuard for the first time...
    if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\python -m streamlit run app.py
pause
