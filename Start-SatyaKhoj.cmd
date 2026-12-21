@echo off
setlocal
cd /d "%~dp0"
set PIP_DISABLE_PIP_VERSION_CHECK=1
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto fail
)
fc /b requirements.txt .venv\installed.txt >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto fail
    copy /y requirements.txt .venv\installed.txt >nul
)
".venv\Scripts\python.exe" prepare_assets.py
if errorlevel 1 goto fail
".venv\Scripts\python.exe" launch.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or launch failed. Check the error above and use 64-bit Python 3.13.
if /i not "%~1"=="--no-browser" pause
exit /b 1
