@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    if defined OPENPERSONA_PYTHON (
        "%OPENPERSONA_PYTHON%" -m venv .venv || goto failed
    ) else (
        py -3.12-64 -m venv .venv || goto failed
    )
)
if not exist ".venv\openpersona-installed" (
    ".venv\Scripts\python.exe" -m pip install -e . || goto failed
    type nul > ".venv\openpersona-installed"
)
if /i "%~1"=="--setup-only" exit /b 0
".venv\Scripts\python.exe" -m chat_local.app %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo OPENpersona.ia could not start. Check Python 3.12 x64 and the error above.
pause
exit /b 1
